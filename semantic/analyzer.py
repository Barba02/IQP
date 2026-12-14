"""Semantic analysis.

Implements the typing and resource rules the paper gives (§4, §7.2, §14.1, §15.3),
plus the elaboration choices approved as decision D1 (documented in docs/semantics.md):

  * linear qubits: each qubit-bearing variable is used exactly once between
    rebindings; `measure`, `discard`, `apply` and `return` consume it; every
    path must consume or return every qubit it owns (§4.3);
  * bits/units are classical: they can be copied and dropped;
  * `if` is the sugar `case b of inl _ => else | inr _ => then` (§1.3, §7.1);
    variables rebound in the branches are joined (rule D1, see `_check_if`);
  * `for[N]`: N a literal, no counter, body type = carried type (§14.1);
  * `while`: only the measured form (guard = measure of a qubit), R1-R6 (§15.3).

Every diagnostic carries a source position.  Errors do not stop the analysis, so one
run reports as many independent problems as possible.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from frontend import ast_nodes as A
from fqc import terms as F
from . import types as T
from .fqc_elab import ElabError, elab, to_source_type


# ---------------------------------------------------------------- diagnostics
@dataclass
class Diagnostic:
    severity: str  # "error" | "warning"
    message: str
    span: Optional[A.Span]
    code: str

    def __str__(self):
        loc = f"{self.span}: " if self.span else ""
        return f"{loc}{self.severity}[{self.code}]: {self.message}"


class SemanticError(Exception):
    def __init__(self, diagnostics: List[Diagnostic]):
        self.diagnostics = diagnostics
        super().__init__("\n".join(str(d) for d in diagnostics if d.severity == "error"))


# ---------------------------------------------------------------- results
@dataclass
class Region:
    """An embedded FQC unitary region (paper §8, §25.1 item 3)."""

    term: F.Term
    level: int
    src_type: T.Ty
    tgt_type: T.Ty
    nqubits: int
    label: str


@dataclass
class JoinVar:
    name: str
    ty: T.Ty


@dataclass
class WhileRoles:
    carried: T.Ty  # U
    residual: T.Ty  # W
    output: T.Ty  # B


@dataclass
class SemanticInfo:
    entry: str
    proc_sigs: Dict[str, Tuple[List[T.Ty], T.Ty]]
    regions: Dict[int, Region] = field(default_factory=dict)
    joins: Dict[int, List[JoinVar]] = field(default_factory=dict)
    while_roles: Dict[int, WhileRoles] = field(default_factory=dict)
    diagnostics: List[Diagnostic] = field(default_factory=list)

    @property
    def warnings(self):
        return [d for d in self.diagnostics if d.severity == "warning"]


# ---------------------------------------------------------------- environment
class Binding:
    __slots__ = ("name", "ty", "consumed", "frozen", "forbidden", "span")

    def __init__(self, name, ty, span=None, frozen=False, forbidden=None):
        self.name, self.ty, self.span = name, ty, span
        self.consumed = False
        self.frozen = frozen  # R4: immutable classical context of an enclosing loop
        self.forbidden = forbidden  # R3: linear resource that a loop body may not capture

    def copy(self):
        b = Binding(self.name, self.ty, self.span, self.frozen, self.forbidden)
        b.consumed = self.consumed
        return b

    @property
    def live_linear(self):
        return T.is_linear(self.ty) and not self.consumed


class Env:
    """Lexically scoped; bindings are shared objects so consumption inside an inner
    block is visible outside, while names bound inside a block do not escape."""

    def __init__(self, scopes=None):
        self.scopes: List[Dict[str, Binding]] = scopes if scopes is not None else [{}]

    def lookup(self, name) -> Optional[Binding]:
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        return None

    def push(self):
        self.scopes.append({})

    def pop(self) -> Dict[str, Binding]:
        return self.scopes.pop()

    def bind(self, b: Binding):
        self.scopes[-1][b.name] = b

    def clone(self) -> "Env":
        """Deep copy (used for the two branches of `if`)."""
        return Env([{n: b.copy() for n, b in s.items()} for s in self.scopes])

    def visible(self) -> Dict[str, Binding]:
        out: Dict[str, Binding] = {}
        for s in self.scopes:
            out.update(s)
        return out


# ---------------------------------------------------------------- analyzer
class Analyzer:
    def __init__(self):
        self.diags: List[Diagnostic] = []
        self.info: Optional[SemanticInfo] = None

    # -- diagnostics ----------------------------------------------------------
    def err(self, msg, span, code="E"):
        self.diags.append(Diagnostic("error", msg, span, code))

    def warn(self, msg, span, code="W"):
        self.diags.append(Diagnostic("warning", msg, span, code))

    def unsupported(self, what, span):
        self.err(f"{what} is not supported in this prototype (scope decision D6); it is parsed but not compiled", span, "unsupported")

    # -- types ----------------------------------------------------------------
    def conv_type(self, t) -> T.Ty:
        if isinstance(t, A.UnitT):
            return T.UNIT
        if isinstance(t, A.QubitT):
            return T.QUBIT
        if isinstance(t, A.BitT):
            return T.BIT
        if isinstance(t, A.ProdT):
            return T.ProdTy(self.conv_type(t.left), self.conv_type(t.right))
        if isinstance(t, A.SumT):
            self.unsupported("sum types A + B", t.span)
        elif isinstance(t, A.FinT):
            self.unsupported("the type fin[n]", t.span)
        elif isinstance(t, A.RegT):
            self.unsupported("quantum registers qubit[n] (use tuples of qubits)", t.span)
        return T.ERR

    # -- program --------------------------------------------------------------
    def analyze(self, prog: A.Program, entry: Optional[str] = None) -> SemanticInfo:
        sigs: Dict[str, Tuple[List[T.Ty], T.Ty]] = {}
        names = set()
        for p in prog.procs:
            if p.name in names:
                self.err(f"procedure '{p.name}' is defined twice", p.span, "duplicate")
            names.add(p.name)
        if entry is None:
            entry = "main" if "main" in names else (prog.procs[0].name if len(prog.procs) == 1 else None)
        if entry is None:
            self.err("several procedures and none called 'main': choose the entry procedure explicitly", prog.span, "entry")
            entry = prog.procs[0].name
        elif entry not in names:
            self.err(f"entry procedure '{entry}' does not exist", prog.span, "entry")
        self.info = SemanticInfo(entry=entry, proc_sigs=sigs)
        for p in prog.procs:
            self.check_proc(p)
        self.info.diagnostics = self.diags
        if any(d.severity == "error" for d in self.diags):
            raise SemanticError(self.diags)
        return self.info

    def check_proc(self, p: A.Proc):
        env = Env()
        ptys = []
        seen = set()
        for prm in p.params:
            ty = self.conv_type(prm.type)
            ptys.append(ty)
            if prm.name in seen:
                self.err(f"duplicate parameter '{prm.name}'", prm.span, "duplicate")
            seen.add(prm.name)
            env.bind(Binding(prm.name, ty, prm.span))
        ret = self.conv_type(p.ret_type)
        self.info.proc_sigs[p.name] = (ptys, ret)
        env.push()
        got = self.check_value_block(p.body, env, "procedure body")
        if not T.compatible(got, ret):
            self.err(f"procedure '{p.name}' returns {got} but is declared to return {ret}", p.body.span, "type")
        self.leak_check(env.pop(), p.body.span, f"procedure '{p.name}'")
        self.leak_check(env.scopes[0], p.body.span, f"procedure '{p.name}' (parameters)")

    def leak_check(self, scope: Dict[str, Binding], span, where):
        for b in scope.values():
            if b.live_linear and b.forbidden is None:
                self.err(
                    f"qubit variable '{b.name}' (type {b.ty}) is never consumed in {where}: "
                    "qubits cannot be dropped implicitly; use discard(...), measure(...) or return it (§4.3)",
                    b.span or span,
                    "linearity",
                )

    # -- blocks ---------------------------------------------------------------
    def check_value_block(self, block: A.Block, env: Env, what) -> T.Ty:
        """Statements followed by a mandatory final `return v;`.  Returns the type of v."""
        stmts = block.stmts
        if not stmts or not isinstance(stmts[-1], A.ReturnStmt):
            self.err(f"{what} must end with 'return <value>;'", block.span, "return")
            for s in stmts:
                if not isinstance(s, A.ReturnStmt):
                    self.check_stmt(s, env)
            return T.ERR
        for s in stmts[:-1]:
            if isinstance(s, A.ReturnStmt):
                self.err("'return' is only allowed as the last statement of a block", s.span, "return")
            else:
                self.check_stmt(s, env)
        return self.use_value(stmts[-1].value, env)

    def check_effect_block(self, block: A.Block, env: Env):
        """Branch of an `if`: statements only (no return)."""
        for s in block.stmts:
            if isinstance(s, A.ReturnStmt):
                self.err("'return' is not allowed inside an if-branch (a branch only rebinds variables; §7.1, D1)", s.span, "return")
            else:
                self.check_stmt(s, env)

    # -- statements -----------------------------------------------------------
    def check_stmt(self, s, env: Env):
        if isinstance(s, A.LetStmt):
            ty = self.check_term(s.term, env)
            if (
                isinstance(s.term, A.MeasureTerm)
                and isinstance(s.term.arg, A.Var)
                and isinstance(s.pattern, A.PVar)
                and s.pattern.name == s.term.arg.name
            ):
                self.warn(f"'{s.pattern.name} := measure({s.pattern.name})' rebinds the name of the consumed qubit to a classical bit", s.span, "shadow")
            self.bind_pattern(s.pattern, ty, env, set())
        elif isinstance(s, A.IfStmt):
            self.check_if(s, env)
        elif isinstance(s, A.DiscardStmt):
            self.use_value(s.arg, env)
        elif isinstance(s, A.SkipStmt):
            pass
        else:
            raise AssertionError(s)

    def bind_pattern(self, pat, ty: T.Ty, env: Env, seen: set):
        if isinstance(pat, A.PVar):
            if pat.name in seen:
                self.err(f"variable '{pat.name}' appears twice in the same pattern", pat.span, "duplicate")
            seen.add(pat.name)
            old = env.lookup(pat.name)
            if old is not None:
                if old.frozen:
                    self.err(
                        f"cannot assign to '{pat.name}' inside a loop: the classical context of a loop is immutable (rule R4, §15.3, §14.1)",
                        pat.span,
                        "R4",
                    )
                elif old.live_linear and old.forbidden is None:
                    self.err(
                        f"assigning to '{pat.name}' would overwrite a live qubit (type {old.ty}); consume it first with measure/discard/apply (§4.3)",
                        pat.span,
                        "linearity",
                    )
            env.bind(Binding(pat.name, ty, pat.span))
        elif isinstance(pat, A.PUnit):
            if not T.compatible(ty, T.UNIT):
                self.err(f"pattern () expects type unit but the right-hand side has type {ty}", pat.span, "type")
        elif isinstance(pat, A.PPair):
            if isinstance(ty, T.ProdTy):
                self.bind_pattern(pat.left, ty.left, env, seen)
                self.bind_pattern(pat.right, ty.right, env, seen)
            else:
                if not isinstance(ty, T.ErrorTy):
                    self.err(f"pair pattern used on a value of type {ty}, which is not a pair", pat.span, "type")
                self.bind_pattern(pat.left, T.ERR, env, seen)
                self.bind_pattern(pat.right, T.ERR, env, seen)

    # -- if / join rule (D1) ---------------------------------------------------
    def check_if(self, s: A.IfStmt, env: Env):
        """Join rule (decision D1, inferred from the dephase example of §10 and the sugar
        `if b then c1 else c0 = case b of inl _ => c0 | inr _ => c1` of §7.1):

        a variable ASSIGNED in at least one branch is returned from both branches as a
        tuple and rebound after the `if`.  Qubits must be consumed/returned identically
        by both branches; a classical variable assigned in only one branch must have a
        value in the other (it keeps its previous value); names first introduced in only
        one branch are local to it (a local qubit must be consumed there).
        """
        cty = self.use_value(s.cond, env)
        if not T.compatible(cty, T.BIT):
            self.err(f"the condition of 'if' must have type bit, found {cty} (classical case analysis, §6.3)", s.cond.span, "type")
        before = env.visible()
        e_then, e_else = env.clone(), env.clone()
        e_then.push()
        e_else.push()
        self.check_effect_block(s.then_block, e_then)
        self.check_effect_block(s.else_block, e_else)
        vt, ve = e_then.visible(), e_else.visible()
        assigned = set(e_then.scopes[-1]) | set(e_else.scopes[-1])
        joins: List[JoinVar] = []
        consumed_both = []
        for n in sorted(set(vt) | set(ve)):
            bt, be = vt.get(n), ve.get(n)
            lin_t = bt is not None and T.is_linear(bt.ty)
            lin_e = be is not None and T.is_linear(be.ty)
            alive_t = bt is not None and not (lin_t and bt.consumed)
            alive_e = be is not None and not (lin_e and be.consumed)
            linear = lin_t or lin_e
            existed = n in before
            if linear:
                if alive_t != alive_e:
                    side = "then" if alive_t else "else"
                    self.err(
                        f"qubit variable '{n}' is still live after the {side}-branch but was consumed in the other branch: "
                        "both branches must consume or return the same qubits (§7.2, §4.3)",
                        s.span,
                        "branch-linearity",
                    )
                    continue
                if not alive_t:
                    if existed:
                        consumed_both.append(n)
                    continue
                if n not in assigned:
                    continue  # untouched in both branches: unchanged
                if not T.compatible(bt.ty, be.ty):
                    self.err(f"variable '{n}' has type {bt.ty} in the then-branch and {be.ty} in the else-branch", s.span, "branch-type")
                    continue
                joins.append(JoinVar(n, bt.ty))
            else:
                if n not in assigned or bt is None or be is None:
                    continue
                if not T.compatible(bt.ty, be.ty):
                    if existed:
                        self.err(f"variable '{n}' has type {bt.ty} in the then-branch and {be.ty} in the else-branch", s.span, "branch-type")
                    continue
                joins.append(JoinVar(n, bt.ty))
        self.info.joins[id(s)] = joins
        for n in consumed_both:
            b = env.lookup(n)
            if b is not None:
                b.consumed = True
        for j in joins:
            old = env.lookup(j.name)
            if old is not None and T.is_linear(old.ty):
                old.consumed = True
            env.bind(Binding(j.name, j.ty, s.span))

    # -- terms ------------------------------------------------------------------
    def check_term(self, t, env: Env) -> T.Ty:
        if isinstance(t, A.ValueTerm):
            return self.use_value(t.value, env)
        if isinstance(t, A.BlockTerm):
            env.push()
            ty = self.check_value_block(t.block, env, "block")
            self.leak_check(env.pop(), t.span, "this block")
            return ty
        if isinstance(t, A.NewTerm):
            return T.QUBIT
        if isinstance(t, A.ApplyTerm):
            return self.check_apply(t, env)
        if isinstance(t, A.MeasureTerm):
            ty = self.use_value(t.arg, env)
            if not T.compatible(ty, T.QUBIT):
                self.err(f"measure expects a qubit but its argument has type {ty} (measurement takes a single qubit, §5.1)", t.span, "type")
            return T.BIT
        if isinstance(t, A.ForTerm):
            return self.check_for(t, env)
        if isinstance(t, A.WhileTerm):
            return self.check_while(t, env)
        if isinstance(t, A.CallTerm):
            self.unsupported(f"the procedure call '{t.name}(...)'", t.span)
            for a in t.args:
                self.use_value(a, env)
            return T.ERR
        raise AssertionError(t)

    def check_apply(self, t: A.ApplyTerm, env: Env) -> T.Ty:
        arg_ty = self.use_value(t.arg, env)
        try:
            term = elab(t.gate)
        except ElabError as e:
            self.err(e.msg, e.span or t.span, "fqc")
            return T.ERR
        s_ty, t_ty = to_source_type(term.src), to_source_type(term.tgt)
        if s_ty is None or t_ty is None:
            self.err(
                f"apply[...] needs a unitary on a quantum-only interface (qubits and tensor units, §5.1); "
                f"this term has type {F.show_type(term.src)} <-> {F.show_type(term.tgt)}",
                t.span,
                "fqc",
            )
            return T.ERR
        if not T.compatible(arg_ty, s_ty):
            self.err(
                f"apply[...] expects an argument of type {s_ty} but got {arg_ty}",
                t.arg.span or t.span,
                "type",
            )
        label = F.show_term(term) if not isinstance(t.gate, A.FName) else t.gate.name
        self.info.regions[id(t)] = Region(
            term, F.required_level(term), s_ty, t_ty, len(F.qubit_shape(term.src)), label
        )
        return t_ty

    # -- loops ------------------------------------------------------------------
    def loop_env(self, env: Env) -> Env:
        """Fresh environment for a loop component: immutable classical context (R4),
        linear outer resources not capturable (R3)."""
        new = Env()
        for n, b in env.visible().items():
            if T.is_linear(b.ty):
                if not b.consumed:
                    nb = Binding(n, b.ty, b.span, forbidden="R3")
                    new.bind(nb)
            else:
                new.bind(Binding(n, b.ty, b.span, frozen=True))
        new.push()
        return new

    def check_for(self, t: A.ForTerm, env: Env) -> T.Ty:
        u = self.check_term(t.init, env)
        benv = self.loop_env(env)
        benv.bind(Binding(t.var, u, t.span))
        got = self.check_value_block(t.body, benv, "the body of a for-loop")
        if not T.compatible(got, u):
            self.err(
                f"the body of for[{t.count}] returns {got} but the carried state has type {u}: "
                "the loop-carried interface must be stable (R1, §14.1)",
                t.body.span,
                "R1",
            )
        self.leak_check(benv.pop(), t.span, "the for-loop body")
        return u

    def check_while(self, t: A.WhileTerm, env: Env) -> T.Ty:
        u = self.check_term(t.init, env)
        # guard: a term of type  qubit (x) W  built from the carried state
        penv = self.loop_env(env)
        penv.bind(Binding(t.var, u, t.span))
        pty = self.check_term(t.predicate, penv)
        self.leak_check(penv.pop(), t.predicate.span, "the loop guard")
        if isinstance(pty, T.ProdTy) and T.compatible(pty.left, T.QUBIT):
            w = pty.right
        else:
            if not isinstance(pty, T.ErrorTy):
                self.err(
                    f"invalid loop condition: the guard must have type qubit * W (a qubit that is measured at each "
                    f"evaluation, paired with the residual state W) but has type {pty} (§15.2, measured form)",
                    t.predicate.span or t.span,
                    "loop-guard",
                )
            w = T.ERR
        cenv = self.loop_env(env)
        cenv.bind(Binding(t.cont_var, w, t.span))
        cty = self.check_value_block(t.cont_body, cenv, "the continue-branch of a while-loop")
        if not T.compatible(cty, u):
            self.err(
                f"the continue-branch returns {cty} but the loop-carried state has type {u} (R1, §15.3)",
                t.cont_body.span,
                "R1",
            )
        self.leak_check(cenv.pop(), t.span, "the continue-branch")
        eenv = self.loop_env(env)
        eenv.bind(Binding(t.exit_var, w, t.span))
        b = self.check_value_block(t.exit_body, eenv, "the exit-branch of a while-loop")
        self.leak_check(eenv.pop(), t.span, "the exit-branch")
        self.info.while_roles[id(t)] = WhileRoles(u, w, b)
        return b

    # -- values -----------------------------------------------------------------
    def use_value(self, v, env: Env) -> T.Ty:
        """Type a value and consume the linear variables it mentions."""
        if isinstance(v, A.Var):
            b = env.lookup(v.name)
            if b is None:
                self.err(f"undefined variable '{v.name}'", v.span, "undefined")
                return T.ERR
            if b.forbidden == "R3":
                self.err(
                    f"qubit variable '{v.name}' is used inside a loop but defined outside it: loop components cannot "
                    "capture linear resources (rule R3, §15.3); pass it through the loop-carried state instead",
                    v.span,
                    "R3",
                )
                return b.ty
            if T.is_linear(b.ty):
                if b.consumed:
                    self.err(
                        f"qubit variable '{v.name}' (type {b.ty}) was already consumed; qubits cannot be copied or reused (no-cloning, §4.3)",
                        v.span,
                        "linearity",
                    )
                b.consumed = True
            return b.ty
        if isinstance(v, A.UnitV):
            return T.UNIT
        if isinstance(v, A.BitLit):
            if v.value not in (0, 1):
                self.err(f"{v.value} is not a bit: literals are 0 or 1 (paper §1.3: bit = 1 + 1; no integer arithmetic exists)", v.span, "type")
            return T.BIT
        if isinstance(v, A.PairV):
            return T.ProdTy(self.use_value(v.left, env), self.use_value(v.right, env))
        if isinstance(v, (A.InlV, A.InrV)):
            self.unsupported("general sum values inl/inr (only bit = 1 + 1 and its literals 0/1 are supported)", v.span)
            return T.ERR
        raise AssertionError(v)


def analyze(program: A.Program, entry: Optional[str] = None) -> SemanticInfo:
    return Analyzer().analyze(program, entry)
