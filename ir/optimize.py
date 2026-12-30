"""Opt-in equational simplification of the hybrid IR (`isa.py --simplify`).

A `Unitary[u]` node denotes the channel rho -> R(u) rho R(u)^dag, so two FQC terms whose matrices differ by
a global phase denote the SAME IR morphism (for k = 2 this is provable equality in Pi_2, FQC Theorem 2; for
k >= 3 it is the relation FQC Theorem 20 / Theorem 35 axiomatise).  Matrices are compared exactly.

Rules, applied to runs of unitary nodes in which each node consumes exactly the wires the previous one
produced (bindings in between act on other wires and therefore commute with the run):

    (scalar)  u_n o ... o u_1 = lambda id    ==>  the wires are passed through unchanged     e.g. H; H
    (fuse)    u_n o ... o u_1 = lambda G     ==>  one node apply[G], G a named FQC term      e.g. V; V -> X

Longest runs are tried first.  Every rewrite removes a unitary node, so rewriting terminates.  It is a
peephole procedure: it is NOT complete for the equational theory and does not look across measure, discard,
case or loop boundaries.  It never changes the denotation of the program.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from fqc import exact as E
from fqc import terms as F
from fqc.prelude import PRELUDE
from fqc.ring import m_mul
from ir import nodes as N

MAX_WIRES = 3  # exact matrices are only composed on small regions


def _names(x) -> Optional[List[str]]:
    """Variables of a pattern or value in wire order; None if it contains anything else."""
    if isinstance(x, (N.PVar, N.IVar)):
        return [x.name]
    if isinstance(x, (N.PPair, N.IPair)):
        left, right = _names(x.left), _names(x.right)
        return None if left is None or right is None else left + right
    return None


def _uses(t: N.Term, names) -> bool:
    return bool(N.free_vars(t) & set(names))


def _subst_value(v: N.IValue, s: Dict[str, str]) -> N.IValue:
    if isinstance(v, N.IVar):
        return N.IVar(s.get(v.name, v.name))
    if isinstance(v, N.IPair):
        return N.IPair(_subst_value(v.left, s), _subst_value(v.right, s))
    return v


def _subst(t: N.Term, s: Dict[str, str]) -> N.Term:
    """Rename free variables (IR names are unique, so no capture is possible)."""
    if isinstance(t, N.Return):
        return N.Return(_subst_value(t.value, s))
    if isinstance(t, N.Let):
        return N.Let(t.pat, _subst(t.rhs, s), _subst(t.body, s))
    if isinstance(t, N.Unitary):
        return N.Unitary(t.fqc, t.level, t.label, _subst_value(t.arg, s))
    if isinstance(t, N.Measure):
        return N.Measure(_subst_value(t.arg, s))
    if isinstance(t, N.Discard):
        return N.Discard(_subst_value(t.arg, s))
    if isinstance(t, N.Case):
        return N.Case(_subst_value(t.scrut, s), t.zero_var, _subst(t.zero, s), t.one_var, _subst(t.one, s))
    if isinstance(t, N.For):
        return N.For(t.count, t.var, _subst_value(t.init, s), _subst(t.body, s))
    if isinstance(t, N.While):
        return N.While(t.var, _subst_value(t.init, s), _subst(t.predicate, s), t.cont_var, _subst(t.cont, s),
                       t.exit_var, _subst(t.exit, s), t.roles, t.loop_id)
    return t


Binding = Tuple[N.Pat, N.Term]


def _run_from(binds: List[Binding], i: int) -> List[int]:
    """Indices of the unitaries that follow binding i on exactly the same wires."""
    run = [i]
    while True:
        pat, rhs = binds[run[-1]]
        names = _names(pat)
        if names is None:
            return run
        nxt = next((j for j in range(run[-1] + 1, len(binds)) if _uses(binds[j][1], names)), None)
        if nxt is None:
            return run
        u = binds[nxt][1]
        if not (isinstance(u, N.Unitary) and _names(u.arg) == names and u.fqc.src == rhs.fqc.tgt):
            return run
        run.append(nxt)


def _rewrite_run(binds: List[Binding], run: List[int]):
    """(length, None) for a scalar prefix, (length, (name, term, level)) for a gate prefix, or None."""
    first = binds[run[0]][1]
    if len(F.qubit_shape(first.fqc.src)) > MAX_WIRES:
        return None
    level = max(3, max(binds[i][1].level for i in run))
    product = None
    prefixes = []
    for i in run:
        u = binds[i][1]
        m = E.lift(u.fqc.matrix(u.level), level)
        product = m if product is None else m_mul(m, product, level)
        prefixes.append((u.fqc.tgt, product))
    for length in range(len(run), 1, -1):
        tgt, m = prefixes[length - 1]
        if tgt != first.fqc.src:
            continue
        if E.is_scalar(m):
            return length, None
        for name, make in PRELUDE.items():
            g = make()
            if g.src == first.fqc.src and g.tgt == tgt and E.equal_up_to_phase(m, E.lift(g.matrix(3), level)):
                return length, (name, g, level)
    return None


def _simplify_chain(binds: List[Binding], tail: N.Term, log: List[str]):
    changed = True
    while changed:
        changed = False
        for i, (pat, rhs) in enumerate(binds):
            if not isinstance(rhs, N.Unitary) or _names(rhs.arg) is None:
                continue
            run = _run_from(binds, i)
            if len(run) < 2:
                continue
            found = _rewrite_run(binds, run)
            if found is None:
                continue
            length, gate = found
            used = run[:length]
            last = used[-1]
            last_pat = binds[last][0]
            labels = "; ".join(binds[j][1].label for j in used)
            if gate is None:
                log.append(f"removed [{labels}]: identity up to a global phase")
                ren = dict(zip(_names(last_pat), _names(rhs.arg)))
                after = [(p, _subst(r, ren)) for p, r in binds[last + 1:]]
                tail = _subst(tail, ren)
                binds = [b for j, b in enumerate(binds[:last]) if j not in used] + after
            else:
                name, term, level = gate
                log.append(f"fused [{labels}] -> {name}")
                new = (last_pat, N.Unitary(term, level, name, rhs.arg))
                binds = [new if j == last else b for j, b in enumerate(binds) if j == last or j not in used]
            changed = True
            break
    return binds, tail


def _simplify_term(t: N.Term, log: List[str]) -> N.Term:
    binds: List[Binding] = []
    while isinstance(t, N.Let):
        binds.append((t.pat, _simplify_term(t.rhs, log)))
        t = t.body
    if isinstance(t, N.Case):
        t = N.Case(t.scrut, t.zero_var, _simplify_term(t.zero, log), t.one_var, _simplify_term(t.one, log))
    elif isinstance(t, N.For):
        t = N.For(t.count, t.var, t.init, _simplify_term(t.body, log))
    elif isinstance(t, N.While):
        t = N.While(t.var, t.init, _simplify_term(t.predicate, log), t.cont_var, _simplify_term(t.cont, log),
                    t.exit_var, _simplify_term(t.exit, log), t.roles, t.loop_id)
    binds, t = _simplify_chain(binds, t, log)
    for pat, rhs in reversed(binds):
        t = N.Let(pat, rhs, t)
    return t


def simplify(program: N.IRProgram) -> Tuple[N.IRProgram, List[str]]:
    """Return the simplified program and one line per rewrite."""
    from ir.passes import deep_recursion

    log: List[str] = []

    def work():
        return [N.IRProc(p.name, p.params, p.ret, _simplify_term(p.body, log)) for p in program.procs]

    return N.IRProgram(deep_recursion(work)(), program.entry), log
