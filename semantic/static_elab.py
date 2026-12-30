"""Compile-time expansion of size-parameterised procedures (AST -> AST).

    proc qft[n](q: qubit[n]) -> qubit[n] { for i in 0..n { q[i] := apply[H](q[i]); } return q; }

The paper has no unbounded natural-number type; it treats a compile-time N as a metalevel schema
that elaboration unrolls (§14.2).  Accordingly `n` is fixed before the program runs, and this pass
removes every construct that mentions it:

    q : qubit[n]          -> n qubit parameters  q[0] .. q[n-1]   (q[0] = most significant)
    q  (whole register)   -> (q[0], (q[1], ...))
    q[e]                  -> the variable named q[<value of e>]
    for i in a..b { s }   -> the statements s, once for each i = a, ..., b-1
    phase(e1, e2)         -> phase with the two integers

The result is ordinary ISA, so type and linearity checking, the IR, the interpreter and the
backend are unchanged.  The concrete syntax is specific to this implementation; it is not in the paper.
"""
from __future__ import annotations

import dataclasses
from typing import Dict, List

from frontend import ast_nodes as A
from frontend import static_nodes as S
from semantic.analyzer import Diagnostic, SemanticError

MAX_STATEMENTS = 200_000  # guard against a mistyped size filling the memory


def _error(msg, span) -> SemanticError:
    return SemanticError([Diagnostic("error", msg, span, "static")])


def expand(prog: A.Program, sizes: Dict[str, int]) -> A.Program:
    return dataclasses.replace(prog, procs=[_Expander(p, sizes).proc() for p in prog.procs])


def _tuple(items, make, span):
    """Right-nested: [a, b, c] -> make(a, make(b, c))."""
    out = items[-1]
    for x in reversed(items[:-1]):
        out = make(x, out, span=span)
    return out


def _has_bit_register(t) -> bool:
    if isinstance(t, (A.ProdT, A.SumT)):
        return _has_bit_register(t.left) or _has_bit_register(t.right)
    return isinstance(t, S.BitRegT)


class _Expander:
    def __init__(self, proc: A.Proc, sizes: Dict[str, int]):
        self.p = proc
        self.consts: Dict[str, int] = {}  # the size parameter and the live loop indices
        self.regs: Dict[str, int] = {}  # register name -> length
        self.count = 0
        n = getattr(proc, "static", None)
        if n:
            if n not in sizes:
                raise _error(
                    f"procedure '{proc.name}' needs a value for its size parameter '{n}': pass --arg {n}=<integer>",
                    proc.span,
                )
            if sizes[n] < 0:
                raise _error(f"the size parameter '{n}' must not be negative", proc.span)
            self.consts[n] = sizes[n]

    # -- names and numbers ------------------------------------------------
    def number(self, e, span) -> int:
        if isinstance(e, int):
            return e
        if isinstance(e, S.CName):
            if e.name not in self.consts:
                raise _error(
                    f"'{e.name}' is not known at compile time (only the size parameter and loop indices are)", e.span
                )
            return self.consts[e.name]
        a, b = self.number(e.left, span), self.number(e.right, span)
        if e.op == "/":
            if b == 0:
                raise _error("division by zero", e.span)
            return a // b
        return a + b if e.op == "+" else a - b if e.op == "-" else a * b

    def element(self, name: str, index, span) -> str:
        if name not in self.regs:
            raise _error(f"'{name}' is not a register, so it cannot be indexed", span)
        i = self.number(index, span)
        if not 0 <= i < self.regs[name]:
            raise _error(f"index {i} is outside the register {name}[0..{self.regs[name] - 1}]", span)
        return f"{name}[{i}]"  # not a legal ID, so it cannot clash with a user variable

    def plain(self, name: str, span) -> str:
        """An ordinary variable name: it must not clash with compile-time names."""
        if name in self.consts:
            raise _error(f"'{name}' is a compile-time number; it cannot be used as a variable", span)
        return name

    def binder(self, name: str, span) -> str:
        if name in self.regs:
            raise _error(f"'{name}' is already the name of a register", span)
        return self.plain(name, span)

    # -- procedure and types ------------------------------------------------
    def proc(self) -> A.Proc:
        p = self.p
        if not getattr(p, "static", None):  # registers stay unsupported (and are reported) outside proc f[n]
            if any(_has_bit_register(t) for t in [p.ret_type] + [prm.type for prm in p.params]):
                raise _error(f"'bit[n]' needs a size parameter: declare the procedure as 'proc {p.name}[n](...)'", p.span)
            return A.Proc(p.name, p.params, p.ret_type, self.block(p.body), span=p.span)
        params: List[A.Param] = []
        for prm in p.params:
            if isinstance(prm.type, A.RegT):
                size = self.length(prm.type)
                self.binder(prm.name, prm.span)
                self.regs[prm.name] = size
                params += [A.Param(f"{prm.name}[{i}]", A.QubitT(span=prm.span), span=prm.span) for i in range(size)]
            elif _has_bit_register(prm.type):
                raise _error("'bit[n]' can only be used in the return type", prm.span)
            else:
                self.binder(prm.name, prm.span)
                params.append(A.Param(prm.name, self.type(prm.type), span=prm.span))
        return A.Proc(p.name, params, self.type(p.ret_type), self.block(p.body), span=p.span)

    def length(self, t: A.RegT) -> int:
        size = self.number(t.n, t.span)
        if size < 1:
            raise _error(f"a register needs at least one qubit, not {size}", t.span)
        return size

    def type(self, t):
        if isinstance(t, A.RegT):
            return _tuple([A.QubitT(span=t.span) for _ in range(self.length(t))], A.ProdT, t.span)
        if isinstance(t, S.BitRegT):
            size = self.number(t.n, t.span)
            if size < 1:
                raise _error(f"'bit[n]' needs at least one bit, not {size}", t.span)
            return _tuple([A.BitT(span=t.span) for _ in range(size)], A.ProdT, t.span)
        if isinstance(t, (A.ProdT, A.SumT)):
            return type(t)(self.type(t.left), self.type(t.right), span=t.span)
        return t

    # -- statements (every node is rebuilt: the analyser keys its results on node identity) --
    def block(self, b: A.Block) -> A.Block:
        return A.Block(self.stmts(b.stmts), span=b.span)

    def stmts(self, stmts) -> list:
        out = []
        for s in stmts:
            sp = s.span
            self.count += 1
            if self.count > MAX_STATEMENTS:
                raise _error(f"expansion exceeds {MAX_STATEMENTS} statements", sp)
            if isinstance(s, A.LetStmt):
                term = self.term(s.term)
                out.append(A.LetStmt(self.pattern(s.pattern), term, span=sp))
            elif isinstance(s, A.IfStmt):
                out.append(A.IfStmt(self.value(s.cond), self.block(s.then_block), self.block(s.else_block), span=sp))
            elif isinstance(s, A.DiscardStmt):
                out.append(A.DiscardStmt(self.value(s.arg), span=sp))
            elif isinstance(s, A.SkipStmt):
                out.append(A.SkipStmt(span=sp))
            elif isinstance(s, A.ReturnStmt):
                out.append(A.ReturnStmt(self.value(s.value), span=sp))
            elif isinstance(s, S.RangeStmt):
                out += self.range_loop(s)
            else:
                raise AssertionError(s)
        return out

    def range_loop(self, s: S.RangeStmt) -> list:
        """The body is spliced into the surrounding block once per index value."""
        lo, hi = self.number(s.lo, s.span), self.number(s.hi, s.span)
        self.binder(s.var, s.span)
        if any(isinstance(x, A.ReturnStmt) for x in s.body.stmts):
            raise _error("'return' is not allowed inside 'for ... in'", s.span)
        if hi - lo > MAX_STATEMENTS:
            raise _error(f"expansion exceeds {MAX_STATEMENTS} statements", s.span)
        out = []
        for i in range(lo, hi):
            self.consts[s.var] = i
            out += self.stmts(s.body.stmts)
        self.consts.pop(s.var, None)
        return out

    # -- terms --------------------------------------------------------------
    def term(self, t):
        sp = t.span
        if isinstance(t, A.ValueTerm):
            return A.ValueTerm(self.value(t.value), span=sp)
        if isinstance(t, A.BlockTerm):
            return A.BlockTerm(self.block(t.block), span=sp)
        if isinstance(t, A.NewTerm):
            return A.NewTerm(span=sp)
        if isinstance(t, A.ApplyTerm):
            return A.ApplyTerm(self.fqc(t.gate), self.value(t.arg), span=sp)
        if isinstance(t, A.MeasureTerm):
            return A.MeasureTerm(self.value(t.arg), span=sp)
        if isinstance(t, A.ForTerm):
            return A.ForTerm(t.count, self.binder(t.var, sp), self.term(t.init), self.block(t.body), span=sp)
        if isinstance(t, A.WhileTerm):
            return A.WhileTerm(
                self.binder(t.var, sp), self.term(t.init), self.term(t.predicate),
                self.binder(t.cont_var, sp), self.block(t.cont_body),
                self.binder(t.exit_var, sp), self.block(t.exit_body), span=sp,
            )
        if isinstance(t, A.CallTerm):
            return A.CallTerm(t.name, [self.value(v) for v in t.args], span=sp)
        raise AssertionError(t)

    # -- values, patterns, FQC terms ------------------------------------------
    def value(self, v):
        sp = v.span
        if isinstance(v, S.IndexV):
            return A.Var(self.element(v.name, v.index, sp), span=sp)
        if isinstance(v, A.Var):
            if v.name in self.regs:
                return _tuple([A.Var(f"{v.name}[{i}]", span=sp) for i in range(self.regs[v.name])], A.PairV, sp)
            return A.Var(self.plain(v.name, sp), span=sp)
        if isinstance(v, A.PairV):
            return A.PairV(self.value(v.left), self.value(v.right), span=sp)
        if isinstance(v, (A.InlV, A.InrV)):
            return type(v)(self.value(v.value), span=sp)
        return dataclasses.replace(v)

    def pattern(self, p):
        sp = p.span
        if isinstance(p, S.PIndex):
            return A.PVar(self.element(p.name, p.index, sp), span=sp)
        if isinstance(p, A.PVar):
            if p.name in self.regs:
                return _tuple([A.PVar(f"{p.name}[{i}]", span=sp) for i in range(self.regs[p.name])], A.PPair, sp)
            return A.PVar(self.plain(p.name, sp), span=sp)
        if isinstance(p, A.PPair):
            return A.PPair(self.pattern(p.left), self.pattern(p.right), span=sp)
        return A.PUnit(span=sp)

    def fqc(self, e):
        if isinstance(e, A.FApp):
            args = [self.number(a, e.span) if isinstance(a, (int, S.CName, S.CBin)) else self.fqc(a) for a in e.args]
            return A.FApp(e.name, args, span=e.span)
        if isinstance(e, (A.FComp, A.FPlus, A.FTimes)):
            return type(e)(self.fqc(e.left), self.fqc(e.right), span=e.span)
        return e
