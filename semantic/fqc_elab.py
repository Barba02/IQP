"""Elaboration of FQC term syntax (AST) into typed FQC terms (fqc package)."""
from __future__ import annotations

from typing import Callable, List, Optional

from frontend import ast_nodes as A
from fqc import terms as F
from fqc.prelude import PRELUDE
from semantic import types as T


class ElabError(Exception):
    def __init__(self, msg, span):
        super().__init__(msg)
        self.msg, self.span = msg, span


STRUCT = {
    # name: (arity, constructor)
    "id": (1, lambda a: F.Id(a)),
    "swap_plus": (2, F.SwapPlus),
    "swap_times": (2, F.SwapTimes),
    "assoc_plus": (3, F.AssocPlus),
    "assoc_times": (3, F.AssocTimes),
    "unit_plus": (1, F.UnitPlus),
    "unit_times": (1, F.UnitTimes),
    "dist": (3, F.Dist),
    "absorb": (1, F.Absorb),
}


def elab_type(t, ) -> F.FType:
    if isinstance(t, A.FQubit):
        return F.TWO
    if isinstance(t, A.FNum):
        if t.value == 0:
            return F.ZERO
        if t.value == 1:
            return F.ONE
        raise ElabError("only the numerals 0 and 1 are types (the empty and unit types)", t.span)
    if isinstance(t, A.FSumT):
        return F.Sum(elab_type(t.left), elab_type(t.right))
    if isinstance(t, A.FTensorT):
        return F.Tensor(elab_type(t.left), elab_type(t.right))
    raise AssertionError(t)


def elab(e) -> F.Term:
    try:
        return _elab(e)
    except F.FqcTypeError as ex:
        raise ElabError(str(ex), getattr(e, "span", None))


def _elab(e) -> F.Term:
    if isinstance(e, A.FName):
        if e.name == "V":
            return F.V()
        f = PRELUDE.get(e.name)
        if f is None:
            raise ElabError(
                f"unknown FQC term '{e.name}' (available: {', '.join(sorted(PRELUDE))})", e.span
            )
        return f()
    if isinstance(e, A.FStruct):
        if e.name not in STRUCT:
            raise ElabError(f"unknown structural combinator '{e.name}[...]' (known: {', '.join(STRUCT)})", e.span)
        arity, ctor = STRUCT[e.name]
        if len(e.types) != arity:
            raise ElabError(f"'{e.name}' takes {arity} type argument(s), got {len(e.types)}", e.span)
        return ctor(*[elab_type(t) for t in e.types])
    if isinstance(e, A.FApp):
        if e.name == "phase":
            if len(e.args) != 2 or not all(isinstance(a, int) for a in e.args):
                raise ElabError("phase(a, d) takes two integer literals: the scalar e^(2 pi i a / 2^d)", e.span)
            a, d = e.args
            if d < 1:
                raise ElabError("phase(a, d) needs d >= 1", e.span)
            return F.Phase(a, d)
        if e.name in ("inv", "ctrl"):
            if len(e.args) != 1 or isinstance(e.args[0], int):
                raise ElabError(f"{e.name}(u) takes exactly one FQC term", e.span)
            u = _elab(e.args[0])
            if e.name == "inv":
                return F.Inv(u)
            if u.src != u.tgt:
                raise ElabError("ctrl(u) needs an endomorphism u : A <-> A", e.span)
            return F.ctrl(u)
        raise ElabError(f"unknown FQC operator '{e.name}(...)' (known: phase, inv, ctrl)", e.span)
    if isinstance(e, A.FComp):
        return F.Comp(_elab(e.left), _elab(e.right))
    if isinstance(e, A.FPlus):
        return F.Plus(_elab(e.left), _elab(e.right))
    if isinstance(e, A.FTimes):
        return F.Times(_elab(e.left), _elab(e.right))
    raise AssertionError(e)


def to_source_type(t: F.FType) -> Optional[T.Ty]:
    """Quantum-only FQC interface -> source type (qubit <-> 1+1, 1 <-> unit, (x) <-> pair)."""
    if t == F.ONE:
        return T.UNIT
    if t == F.TWO:
        return T.QUBIT
    if isinstance(t, F.Tensor):
        l, r = to_source_type(t.left), to_source_type(t.right)
        if l is None or r is None:
            return None
        return T.ProdTy(l, r)
    return None
