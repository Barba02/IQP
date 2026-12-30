"""AST (checked by semantic.analyzer) -> IR.

Mapping (documented in docs/semantics.md, "Intermediate representation"):
    x := t; rest                -> Let(x', [[t]], rest)           fresh SSA names (q, q.1, q.2, ...)
    x := { stmts; return v }    -> stmts inlined, then Let(x', Return v', rest)
    if b then B1 else B0; rest  -> Let(join', Case(b, z.B0', z.B1'), rest)  join rule (docs/semantics.md)
    for[N] x := t0 { B }        -> Let(x0, [[t0]], Let(r, For(N, x, x0, [[B]]), ...))
    while x := t0 {..}          -> While node carrying the four maps (entry, guard, exit, body)
    discard(v)                  -> Let((), Discard v, rest)
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from frontend import ast_nodes as A
from semantic import types as T
from semantic.analyzer import SemanticInfo
from . import nodes as N


class Builder:
    def __init__(self, info: SemanticInfo):
        self.info = info
        self.counter: Dict[str, int] = {}
        self.scopes: List[Dict[str, str]] = [{}]
        self.seq: List[Tuple[N.Pat, N.Term]] = []
        self.loop_counter = 0

    # -- names ---------------------------------------------------------------
    def fresh(self, base: str) -> str:
        n = self.counter.get(base, 0)
        self.counter[base] = n + 1
        return base if n == 0 else f"{base}.{n}"

    def lookup(self, name: str) -> str:
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        raise KeyError(name)  # excluded by semantic analysis

    def bind(self, name: str) -> str:
        v = self.fresh(name)
        self.scopes[-1][name] = v
        return v

    # -- program -------------------------------------------------------------
    def program(self, prog: A.Program) -> N.IRProgram:
        procs = []
        for p in prog.procs:
            self.counter.clear()
            self.scopes = [{}]
            ptys, rty = self.info.proc_sigs[p.name]
            params = [(self.bind(prm.name), ty) for prm, ty in zip(p.params, ptys)]
            self.scopes.append({})
            body = self.value_block(p.body)
            procs.append(N.IRProc(p.name, params, rty, body))
        return N.IRProgram(procs, self.info.entry)

    # -- sequences ------------------------------------------------------------
    def wrap(self, seq, final: N.Term) -> N.Term:
        out = final
        for pat, rhs in reversed(seq):
            out = N.Let(pat, rhs, out)
        return out

    def nested(self, fn) -> N.Term:
        """Run fn() with a fresh statement sequence and a fresh scope; return the term built."""
        saved = self.seq
        self.seq = []
        self.scopes.append({})
        final = fn()
        term = self.wrap(self.seq, final)
        self.scopes.pop()
        self.seq = saved
        return term

    def value_block(self, block: A.Block) -> N.Term:
        """Statements of `block` (already in a fresh scope/seq context) + final return."""
        for s in block.stmts[:-1]:
            self.stmt(s)
        ret = block.stmts[-1]
        assert isinstance(ret, A.ReturnStmt)
        return self.wrap_current(N.Return(self.value(ret.value)))

    def wrap_current(self, final):
        term = self.wrap(self.seq, final)
        self.seq = []
        return term

    def block_term(self, block: A.Block) -> N.Term:
        saved = self.seq
        self.seq = []
        self.scopes.append({})
        t = self.value_block(block)
        self.scopes.pop()
        self.seq = saved
        return t

    def term_as_term(self, t: A.Term) -> N.Term:
        """A source term as a self-contained IR term (let-chain ending in Return/Bottom)."""
        saved = self.seq
        self.seq = []
        self.scopes.append({})
        rhs = self.term(t)
        if isinstance(rhs, N.Return):
            out = self.wrap_current(rhs)
        else:
            tmp = self.fresh("t")
            self.seq.append((N.PVar(tmp), rhs))
            out = self.wrap_current(N.Return(N.IVar(tmp)))
        self.scopes.pop()
        self.seq = saved
        return out

    # -- statements -----------------------------------------------------------
    def stmt(self, s):
        if isinstance(s, A.LetStmt):
            rhs = self.term(s.term)
            pat = self.pattern(s.pattern)
            self.seq.append((pat, rhs))
        elif isinstance(s, A.IfStmt):
            self.if_stmt(s)
        elif isinstance(s, A.DiscardStmt):
            self.seq.append((N.PUnit(), N.Discard(self.value(s.arg))))
        elif isinstance(s, A.SkipStmt):
            pass
        else:
            raise AssertionError(s)

    def if_stmt(self, s: A.IfStmt):
        cond = self.value(s.cond)
        joins = self.info.joins[id(s)]
        outer = [self.lookup_or_none(j.name) for j in joins]

        def branch(block: A.Block) -> N.Term:
            def run():
                for st in block.stmts:
                    self.stmt(st)
                return N.Return(N.tuple_value([N.IVar(self.lookup(j.name)) for j in joins]))

            return self.nested(run)

        then_t = branch(s.then_block)
        else_t = branch(s.else_block)
        pats = [N.PVar(self.bind(j.name)) for j in joins]
        z0, z1 = self.fresh("_c"), self.fresh("_c")
        self.seq.append((N.tuple_pat(pats), N.Case(cond, z0, else_t, z1, then_t)))

    def lookup_or_none(self, name):
        try:
            return self.lookup(name)
        except KeyError:
            return None

    # -- patterns / values -----------------------------------------------------
    def pattern(self, p) -> N.Pat:
        if isinstance(p, A.PVar):
            return N.PVar(self.bind(p.name))
        if isinstance(p, A.PUnit):
            return N.PUnit()
        return N.PPair(self.pattern(p.left), self.pattern(p.right))

    def value(self, v) -> N.IValue:
        if isinstance(v, A.Var):
            return N.IVar(self.lookup(v.name))
        if isinstance(v, A.UnitV):
            return N.IUnit()
        if isinstance(v, A.BitLit):
            return N.IBit(v.value)
        if isinstance(v, A.PairV):
            return N.IPair(self.value(v.left), self.value(v.right))
        raise AssertionError(v)

    # -- terms ------------------------------------------------------------------
    def term(self, t) -> N.Term:
        """Returns the right-hand side term; may append prefix bindings to self.seq."""
        if isinstance(t, A.ValueTerm):
            return N.Return(self.value(t.value))
        if isinstance(t, A.BlockTerm):
            self.scopes.append({})
            for s in t.block.stmts[:-1]:
                self.stmt(s)
            r = N.Return(self.value(t.block.stmts[-1].value))
            self.scopes.pop()
            return r
        if isinstance(t, A.NewTerm):
            return N.New()
        if isinstance(t, A.ApplyTerm):
            reg = self.info.regions[id(t)]
            return N.Unitary(reg.term, reg.level, reg.label, self.value(t.arg))
        if isinstance(t, A.MeasureTerm):
            return N.Measure(self.value(t.arg))
        if isinstance(t, A.ForTerm):
            init = self.bind_init(t.init)
            var = self.fresh(t.var)
            saved = self.scopes
            body = self.nested_with(t.var, var, lambda: self.value_block_in_place(t.body))
            return N.For(t.count, var, init, body)
        if isinstance(t, A.WhileTerm):
            init = self.bind_init(t.init)
            self.loop_counter += 1
            lid = self.loop_counter
            roles = self.info.while_roles[id(t)]
            xv = self.fresh(t.var)
            pred = self.nested_with(t.var, xv, lambda: self.term_final(t.predicate))
            yc = self.fresh(t.cont_var)
            cont = self.nested_with(t.cont_var, yc, lambda: self.value_block_in_place(t.cont_body))
            ye = self.fresh(t.exit_var)
            exit_ = self.nested_with(t.exit_var, ye, lambda: self.value_block_in_place(t.exit_body))
            return N.While(xv, init, pred, yc, cont, ye, exit_, (roles.carried, roles.residual, roles.output), lid)
        raise AssertionError(t)

    def bind_init(self, t: A.Term) -> N.IValue:
        """Entry map theta: evaluate the init term into a let-bound variable (or reuse a value)."""
        rhs = self.term(t)
        if isinstance(rhs, N.Return):
            return rhs.value
        tmp = self.fresh("init")
        self.seq.append((N.PVar(tmp), rhs))
        return N.IVar(tmp)

    def nested_with(self, src_name: str, ssa: str, fn) -> N.Term:
        saved_seq = self.seq
        self.seq = []
        self.scopes.append({src_name: ssa})
        t = fn()
        self.scopes.pop()
        self.seq = saved_seq
        return t

    def value_block_in_place(self, block: A.Block) -> N.Term:
        self.scopes.append({})
        t = self.value_block(block)
        self.scopes.pop()
        return t

    def term_final(self, t: A.Term) -> N.Term:
        """Like term_as_term but inside an existing scope/seq (used for guard predicates)."""
        self.scopes.append({})
        rhs = self.term(t)
        if isinstance(rhs, N.Return):
            out = self.wrap_current(rhs)
        else:
            tmp = self.fresh("t")
            self.seq.append((N.PVar(tmp), rhs))
            out = self.wrap_current(N.Return(N.IVar(tmp)))
        self.scopes.pop()
        return out


def build_ir(program: A.Program, info: SemanticInfo) -> N.IRProgram:
    return Builder(info).program(program)
