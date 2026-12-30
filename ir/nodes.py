"""Hybrid IR (paper §25.1 item 2: "explicit allocation, measurement, discard, and case nodes").

A typed, linear, let-bound term language in A-normal form -- NOT an instruction list.
The paper's semantics is compositional over morphisms of F, and a measured loop is a
cyclic wiring (guard -> exit | body -> guard), not a jump; keeping terms keeps both
loops structural.  The IR knows nothing about OpenQASM or Qiskit.

    value   v ::= x | () | 0 | 1 | (v, v)
    term    t ::= Return v                         identity / wiring
                | Let p = t in t                   composition  [[t2]] o [[t1]]
                | New                              z |-> z |0><0|                (§5.1)
                | Unitary[u, k] v                  J(R_k(u)): rho |-> U rho U^dag (§8.3)
                | Measure v                        destructive, qubit -> bit      (§5.1)
                | Discard v                        partial trace                  (§5.1)
                | Case v (x0 => t0 | x1 => t1)     classical alternative         (§6.3)
                | For n x = v { t }                f^n o theta                    (§14.1)
                | While x = v { guard; cont; exit }  L o theta, L = sup L_m       (§15.4)
                | Bottom                           the zero map (approximant cut) (§17)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Set, Tuple, Union

from fqc import terms as F
from semantic import types as T


# ------------------------------------------------------------------ values
@dataclass(frozen=True)
class IVar:
    name: str


@dataclass(frozen=True)
class IUnit:
    pass


@dataclass(frozen=True)
class IBit:
    value: int


@dataclass(frozen=True)
class IPair:
    left: "IValue"
    right: "IValue"


IValue = Union[IVar, IUnit, IBit, IPair]


# ---------------------------------------------------------------- patterns
@dataclass(frozen=True)
class PVar:
    name: str


@dataclass(frozen=True)
class PUnit:
    pass


@dataclass(frozen=True)
class PPair:
    left: "Pat"
    right: "Pat"


Pat = Union[PVar, PUnit, PPair]


# ------------------------------------------------------------------- terms
@dataclass(frozen=True)
class Return:
    value: IValue


@dataclass(frozen=True)
class Let:
    pat: Pat
    rhs: "Term"
    body: "Term"


@dataclass(frozen=True)
class New:
    pass


@dataclass(frozen=True)
class Unitary:
    """An FQC unitary region applied to a (tuple of) qubit value(s)."""

    fqc: F.Term
    level: int
    label: str
    arg: IValue


@dataclass(frozen=True)
class Measure:
    arg: IValue


@dataclass(frozen=True)
class Discard:
    arg: IValue


@dataclass(frozen=True)
class Case:
    """Outcome 0 (inl) selects `zero`; outcome 1 (inr) selects `one` (paper §1.3)."""

    scrut: IValue
    zero_var: str
    zero: "Term"
    one_var: str
    one: "Term"


@dataclass(frozen=True)
class For:
    count: int
    var: str
    init: IValue
    body: "Term"


@dataclass(frozen=True)
class While:
    """Measured while-loop (paper §15.2 with the sugar of §1.3 / §15.2):
        guard   = let (q, y) = predicate in case measure(q) of inl _ => inl y | inr _ => inr y
    `roles` records U (carried), W (residual), B (output) from the typing derivation."""

    var: str  # carried state, bound in `predicate`
    init: IValue  # entry theta : A -> U (already let-bound outside)
    predicate: "Term"  # term of type qubit (x) W
    cont_var: str  # y : W
    cont: "Term"  # beta : W -> U
    exit_var: str  # y : W
    exit: "Term"  # xi : W -> B
    roles: Tuple[T.Ty, T.Ty, T.Ty]  # (U, W, B)
    loop_id: int = 0


@dataclass(frozen=True)
class Bottom:
    """Zero map.  Produced only by passes: the cut of a while-approximant L_m (§17).
    `loop_id` identifies the loop whose tail mass reaches this node."""

    reason: str = "while-cutoff"
    loop_id: int = 0


Term = Union[Return, Let, New, Unitary, Measure, Discard, Case, For, While, Bottom]


@dataclass
class IRProc:
    name: str
    params: List[Tuple[str, T.Ty]]
    ret: T.Ty
    body: Term


@dataclass
class IRProgram:
    procs: List[IRProc]
    entry: str

    def entry_proc(self) -> IRProc:
        for p in self.procs:
            if p.name == self.entry:
                return p
        raise KeyError(self.entry)


# ----------------------------------------------------------- helper functions
def pat_vars(p: Pat) -> List[str]:
    if isinstance(p, PVar):
        return [p.name]
    if isinstance(p, PPair):
        return pat_vars(p.left) + pat_vars(p.right)
    return []


def value_vars(v: IValue) -> List[str]:
    if isinstance(v, IVar):
        return [v.name]
    if isinstance(v, IPair):
        return value_vars(v.left) + value_vars(v.right)
    return []


def free_vars(t: Term) -> Set[str]:
    """Free variables of a term (SSA names are unique, so this is a plain set difference)."""
    if isinstance(t, Return):
        return set(value_vars(t.value))
    if isinstance(t, Let):
        return free_vars(t.rhs) | (free_vars(t.body) - set(pat_vars(t.pat)))
    if isinstance(t, (New, Bottom)):
        return set()
    if isinstance(t, (Unitary, Measure, Discard)):
        return set(value_vars(t.arg))
    if isinstance(t, Case):
        return set(value_vars(t.scrut)) | (free_vars(t.zero) - {t.zero_var}) | (free_vars(t.one) - {t.one_var})
    if isinstance(t, For):
        return set(value_vars(t.init)) | (free_vars(t.body) - {t.var})
    if isinstance(t, While):
        return (
            set(value_vars(t.init))
            | (free_vars(t.predicate) - {t.var})
            | (free_vars(t.cont) - {t.cont_var})
            | (free_vars(t.exit) - {t.exit_var})
        )
    raise TypeError(t)


def tuple_value(vals: List[IValue]) -> IValue:
    """Right-nested tuple: [] -> (), [a] -> a, [a,b,c] -> (a,(b,c))."""
    if not vals:
        return IUnit()
    if len(vals) == 1:
        return vals[0]
    return IPair(vals[0], tuple_value(vals[1:]))


def tuple_pat(pats: List[Pat]) -> Pat:
    if not pats:
        return PUnit()
    if len(pats) == 1:
        return pats[0]
    return PPair(pats[0], tuple_pat(pats[1:]))


# ------------------------------------------------------------------ printer
def show_value(v: IValue) -> str:
    if isinstance(v, IVar):
        return v.name
    if isinstance(v, IUnit):
        return "()"
    if isinstance(v, IBit):
        return str(v.value)
    return f"({show_value(v.left)}, {show_value(v.right)})"


def show_pat(p: Pat) -> str:
    if isinstance(p, PVar):
        return p.name
    if isinstance(p, PUnit):
        return "()"
    return f"({show_pat(p.left)}, {show_pat(p.right)})"


def show_term(t: Term, ind: int = 0) -> str:
    pad = "  " * ind
    if isinstance(t, Return):
        return f"{pad}return {show_value(t.value)}"
    if isinstance(t, Let):
        head = f"{pad}let {show_pat(t.pat)} = "
        rhs = t.rhs
        if isinstance(rhs, (Case, For, While)):
            return head + "\n" + show_term(rhs, ind + 2) + "\n" + show_term(t.body, ind)
        return head + show_term(rhs, 0).lstrip() + "\n" + show_term(t.body, ind)
    if isinstance(t, New):
        return f"{pad}new"
    if isinstance(t, Unitary):
        return f"{pad}unitary[{t.label}, k={t.level}] {show_value(t.arg)}"
    if isinstance(t, Measure):
        return f"{pad}measure {show_value(t.arg)}"
    if isinstance(t, Discard):
        return f"{pad}discard {show_value(t.arg)}"
    if isinstance(t, Bottom):
        return f"{pad}bottom({t.reason}#{t.loop_id})"
    if isinstance(t, Case):
        return (
            f"{pad}case {show_value(t.scrut)} of\n"
            f"{pad}  0 => {t.zero_var}.\n{show_term(t.zero, ind + 2)}\n"
            f"{pad}  1 => {t.one_var}.\n{show_term(t.one, ind + 2)}"
        )
    if isinstance(t, For):
        return f"{pad}for[{t.count}] {t.var} = {show_value(t.init)} {{\n{show_term(t.body, ind + 1)}\n{pad}}}"
    if isinstance(t, While):
        return (
            f"{pad}while {t.var} = {show_value(t.init)} {{\n"
            f"{pad}  guard: measure first component of\n{show_term(t.predicate, ind + 2)}\n"
            f"{pad}  continue {t.cont_var} =>\n{show_term(t.cont, ind + 2)}\n"
            f"{pad}  exit {t.exit_var} =>\n{show_term(t.exit, ind + 2)}\n{pad}}}"
        )
    raise TypeError(t)


def show_program(p: IRProgram) -> str:
    out = []
    for pr in p.procs:
        ps = ", ".join(f"{n}: {ty}" for n, ty in pr.params)
        out.append(f"proc {pr.name}({ps}) -> {pr.ret} {{\n{show_term(pr.body, 1)}\n}}")
    return "\n\n".join(out)
