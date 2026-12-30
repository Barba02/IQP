"""IR -> IR passes.

unroll_for(term)          exact (paper §14.3): for[N] x = v { t }  ==  N sequential copies of t.
unroll_while(term, m)     the m-th approximant L_m = sum_{j<m} E T^j (paper §17): m guard
                          evaluations; the continue-branch of the m-th evaluation becomes Bottom
                          (the zero map), whose reaching mass is the tail mass s_m.
                          NOT semantics-preserving for L, only for L_m -- by design and by the paper.
fold_constants(term)      a Case on a literal bit selects its branch at compile time.
lower_ir(program, m)      the three passes above, in that order.

while_stage / while_continue define one iteration of a measured loop.  unroll_while applies them m times;
the reversible translation (reversible/translate.py) applies them one iteration at a time.
"""
from __future__ import annotations

import functools
import itertools
import sys
import threading
from typing import Dict, List, Optional

from . import nodes as N

_gensym = itertools.count(1)


def _base(name: str) -> str:
    return name.split("#")[0]


def _fresh(name: str) -> str:
    return f"{_base(name)}#{next(_gensym)}"


# ----------------------------------------------------------------- renaming
def rename_value(v: N.IValue, env: Dict[str, str]) -> N.IValue:
    if isinstance(v, N.IVar):
        return N.IVar(env.get(v.name, v.name))
    if isinstance(v, N.IPair):
        return N.IPair(rename_value(v.left, env), rename_value(v.right, env))
    return v


def _rename_pat(p: N.Pat, env: Dict[str, str]) -> N.Pat:
    if isinstance(p, N.PVar):
        n = _fresh(p.name)
        env[p.name] = n
        return N.PVar(n)
    if isinstance(p, N.PPair):
        return N.PPair(_rename_pat(p.left, env), _rename_pat(p.right, env))
    return p


def rename(t: N.Term, env: Optional[Dict[str, str]] = None) -> N.Term:
    """Alpha-rename every binder in t to a globally fresh name (keeps SSA after copying)."""
    env = dict(env or {})
    if isinstance(t, N.Return):
        return N.Return(rename_value(t.value, env))
    if isinstance(t, N.Let):
        rhs = rename(t.rhs, env)
        pat = _rename_pat(t.pat, env)
        return N.Let(pat, rhs, rename(t.body, env))
    if isinstance(t, (N.New, N.Bottom)):
        return t
    if isinstance(t, N.Unitary):
        return N.Unitary(t.fqc, t.level, t.label, rename_value(t.arg, env))
    if isinstance(t, N.Measure):
        return N.Measure(rename_value(t.arg, env))
    if isinstance(t, N.Discard):
        return N.Discard(rename_value(t.arg, env))
    if isinstance(t, N.Case):
        e0, e1 = dict(env), dict(env)
        z0, z1 = _fresh(t.zero_var), _fresh(t.one_var)
        e0[t.zero_var], e1[t.one_var] = z0, z1
        return N.Case(rename_value(t.scrut, env), z0, rename(t.zero, e0), z1, rename(t.one, e1))
    if isinstance(t, N.For):
        e = dict(env)
        v = _fresh(t.var)
        e[t.var] = v
        return N.For(t.count, v, rename_value(t.init, env), rename(t.body, e))
    if isinstance(t, N.While):
        ex, ec, ee = dict(env), dict(env), dict(env)
        x, yc, ye = _fresh(t.var), _fresh(t.cont_var), _fresh(t.exit_var)
        ex[t.var], ec[t.cont_var], ee[t.exit_var] = x, yc, ye
        return N.While(x, rename_value(t.init, env), rename(t.predicate, ex), yc, rename(t.cont, ec), ye, rename(t.exit, ee), t.roles, t.loop_id)
    raise TypeError(t)


# ----------------------------------------------------------------- splicing
def splice(chain: N.Term, pat: N.Pat, rest: N.Term) -> N.Term:
    """chain = Let* ... final.  Return chain with its final `Return v` replaced by Let(pat, Return v, rest).
    A chain ending in Bottom stays Bottom (the rest is unreachable: zero map)."""
    if isinstance(chain, N.Let):
        return N.Let(chain.pat, chain.rhs, splice(chain.body, pat, rest))
    if isinstance(chain, N.Return):
        return N.Let(pat, chain, rest)
    if isinstance(chain, N.Bottom):
        return chain
    # a compound final term (Case/For/While): bind its result
    return N.Let(pat, chain, rest)


def _chain_end_value(chain: N.Term) -> Optional[N.IValue]:
    while isinstance(chain, N.Let):
        chain = chain.body
    return chain.value if isinstance(chain, N.Return) else None


# ------------------------------------------------------------------ for
def unroll_for(t: N.Term) -> N.Term:
    if isinstance(t, N.Let):
        rhs, body = t.rhs, unroll_for(t.body)
        if isinstance(rhs, N.For):
            return splice(expand_for(rhs), t.pat, body)
        return N.Let(t.pat, unroll_for(rhs), body)
    if isinstance(t, N.Case):
        return N.Case(t.scrut, t.zero_var, unroll_for(t.zero), t.one_var, unroll_for(t.one))
    if isinstance(t, N.For):
        return expand_for(t)
    if isinstance(t, N.While):
        return N.While(t.var, t.init, unroll_for(t.predicate), t.cont_var, unroll_for(t.cont), t.exit_var, unroll_for(t.exit), t.roles, t.loop_id)
    return t


def expand_for(f: N.For) -> N.Term:
    """f^N o theta, written as N sequential copies of the body, exactly (§14.3).
    The result is a let-chain ending in Return(value of the last copy)."""
    pieces = []
    cur: N.IValue = f.init
    for _ in range(f.count):
        xi = _fresh(f.var)
        body = rename(f.body, {f.var: xi})
        pieces.append((xi, cur, body))
        cur = _chain_end_value(body)
        if cur is None:
            raise ValueError("for-body must end in return")
    term: N.Term = N.Return(cur)
    for xi, prev, body in reversed(pieces):
        term = N.Let(N.PVar(xi), N.Return(prev), _strip_return(body, term))
    return term


def _strip_return(chain: N.Term, tail: N.Term) -> N.Term:
    if isinstance(chain, N.Let):
        return N.Let(chain.pat, chain.rhs, _strip_return(chain.body, tail))
    if isinstance(chain, N.Return):
        return tail
    raise ValueError("for-body must be a let-chain ending in return")


# ------------------------------------------------------------------ while
def unroll_while(t: N.Term, depth: int) -> N.Term:
    """Replace every While by its depth-m approximant L_m (m = depth guard evaluations)."""
    if isinstance(t, N.Let):
        rhs, body = t.rhs, unroll_while(t.body, depth)
        if isinstance(rhs, N.While):
            return splice(_expand_while(_unroll_inside(rhs, depth), depth), t.pat, body)
        return N.Let(t.pat, unroll_while(rhs, depth), body)
    if isinstance(t, N.Case):
        return N.Case(t.scrut, t.zero_var, unroll_while(t.zero, depth), t.one_var, unroll_while(t.one, depth))
    if isinstance(t, N.For):
        return N.For(t.count, t.var, t.init, unroll_while(t.body, depth))
    if isinstance(t, N.While):
        return _expand_while(_unroll_inside(t, depth), depth)
    return t


def _unroll_inside(w: N.While, depth: int) -> N.While:
    return N.While(w.var, w.init, unroll_while(w.predicate, depth), w.cont_var, unroll_while(w.cont, depth), w.exit_var, unroll_while(w.exit, depth), w.roles, w.loop_id)


def _expand_while(w: N.While, depth: int) -> N.Term:
    if depth <= 0:
        return N.Bottom("while-cutoff", w.loop_id)
    return _stage(w, w.init, 0, depth)


def _stage(w: N.While, carried: N.IValue, j: int, depth: int) -> N.Term:
    """Guard evaluation number j+1 (0-based j) of L_depth."""
    def after_guard(y: str) -> N.Term:
        if j + 1 == depth:
            return N.Bottom("while-cutoff", w.loop_id)
        return while_continue(w, y, lambda nxt: _stage(w, nxt, j + 1, depth))

    return while_stage(w, carried, after_guard)


def while_stage(w: N.While, carried: N.IValue, after_guard) -> N.Term:
    """One guard evaluation of the loop w on the state `carried`: run the predicate, measure the guard qubit,
    leave through `exit` on outcome 0.  `after_guard(y)` is the term of the outcome-1 branch, where y names
    the residual of the predicate.  This is the single definition of a loop iteration: the unrolling pass
    and the reversible translation both build on it."""
    x = _fresh(w.var)
    pred = rename(w.predicate, {w.var: x})
    q, y = _fresh("g_q"), _fresh("g_y")
    bit = _fresh("g_b")
    ye = _fresh(w.exit_var)
    exit_t = rename(w.exit, {w.exit_var: ye})
    exit_branch = N.Let(N.PVar(ye), N.Return(N.IVar(y)), exit_t)
    cont_branch = after_guard(y)
    r = _fresh("w_out")
    z0, z1 = _fresh("_c"), _fresh("_c")
    case = N.Case(N.IVar(bit), z0, exit_branch, z1, cont_branch)
    tail = N.Let(N.PVar(r), case, N.Return(N.IVar(r)))
    tail = N.Let(N.PVar(bit), N.Measure(N.IVar(q)), tail)
    chain = splice(pred, N.PPair(N.PVar(q), N.PVar(y)), tail)
    return N.Let(N.PVar(x), N.Return(carried), chain)


def while_continue(w: N.While, y: str, rest) -> N.Term:
    """The outcome-1 branch of a guard evaluation: the loop body on the residual y, followed by
    `rest(next carried state)`."""
    yc = _fresh(w.cont_var)
    cont_t = rename(w.cont, {w.cont_var: yc})
    nxt = _chain_end_value(cont_t)
    return N.Let(N.PVar(yc), N.Return(N.IVar(y)), _strip_return(cont_t, rest(nxt)))


def with_init(w: N.While, init: N.IValue) -> N.While:
    """The same loop entered with another carried state."""
    return N.While(w.var, init, w.predicate, w.cont_var, w.cont, w.exit_var, w.exit, w.roles, w.loop_id)


# --------------------------------------------------------- constant folding
def fold_constants(t: N.Term) -> N.Term:
    if isinstance(t, N.Let):
        rhs = fold_constants(t.rhs)
        body = fold_constants(t.body)
        if isinstance(rhs, N.Case) and isinstance(rhs.scrut, N.IBit):
            branch = rhs.one if rhs.scrut.value == 1 else rhs.zero
            var = rhs.one_var if rhs.scrut.value == 1 else rhs.zero_var
            return splice(branch, t.pat, body)
        return N.Let(t.pat, rhs, body)
    if isinstance(t, N.Case):
        return N.Case(t.scrut, t.zero_var, fold_constants(t.zero), t.one_var, fold_constants(t.one))
    if isinstance(t, N.For):
        return N.For(t.count, t.var, t.init, fold_constants(t.body))
    if isinstance(t, N.While):
        return N.While(t.var, t.init, fold_constants(t.predicate), t.cont_var, fold_constants(t.cont), t.exit_var, fold_constants(t.exit), t.roles, t.loop_id)
    return t


# ------------------------------------------------------------- pass pipeline
def deep_recursion(fn):
    """The passes and the code generator recurse once per nested `let`; unrolled programs on many
    qubits nest far deeper than Python's default limit, so run them in a thread with a big stack."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if threading.current_thread().name == "deep":
            return fn(*args, **kwargs)
        box = {}

        def work():
            try:
                box["value"] = fn(*args, **kwargs)
            except BaseException as e:  # re-raised in the caller
                box["error"] = e

        old_limit, old_stack = sys.getrecursionlimit(), threading.stack_size()
        sys.setrecursionlimit(200_000)
        threading.stack_size(255 * 1024 * 1024)  # Windows rejects 256 MiB and above
        try:
            t = threading.Thread(target=work, name="deep")
            t.start()
            t.join()
        finally:
            threading.stack_size(old_stack)
            sys.setrecursionlimit(old_limit)
        if "error" in box:
            raise box["error"]
        return box["value"]

    return wrapper


@deep_recursion
def lower_ir(ir: N.IRProgram, depth: int) -> N.IRProgram:
    """The depth-m approximant of a program as IR: `for` unrolled exactly, every `while` replaced by L_m,
    constant cases folded.  Only let / new / unitary / measure / discard / case / bottom remain."""
    if depth < 1:
        raise ValueError("while-unrolling depth must be >= 1")
    procs = [N.IRProc(p.name, p.params, p.ret, fold_constants(unroll_while(unroll_for(p.body), depth))) for p in ir.procs]
    return N.IRProgram(procs, ir.entry)
