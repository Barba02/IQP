"""Source-language types (paper §4.1): 1 | qubit | bit | A (x) B.  (A+B and fin(n) are v1-unsupported.)"""
from __future__ import annotations

from dataclasses import dataclass


class Ty:
    pass


@dataclass(frozen=True)
class UnitTy(Ty):
    def __str__(self):
        return "unit"


@dataclass(frozen=True)
class QubitTy(Ty):
    def __str__(self):
        return "qubit"


@dataclass(frozen=True)
class BitTy(Ty):
    def __str__(self):
        return "bit"


@dataclass(frozen=True)
class ProdTy(Ty):
    left: Ty
    right: Ty

    def __str__(self):
        return f"({self.left} * {self.right})"


@dataclass(frozen=True)
class ErrorTy(Ty):
    """Poison type produced after a reported error; compatible with everything."""

    def __str__(self):
        return "<error>"


UNIT, QUBIT, BIT, ERR = UnitTy(), QubitTy(), BitTy(), ErrorTy()


def is_linear(t: Ty) -> bool:
    """A type is linear iff it contains a qubit (paper §4.3): qubits cannot be copied or dropped."""
    if isinstance(t, QubitTy):
        return True
    if isinstance(t, ProdTy):
        return is_linear(t.left) or is_linear(t.right)
    return False


def compatible(a: Ty, b: Ty) -> bool:
    if isinstance(a, ErrorTy) or isinstance(b, ErrorTy):
        return True
    if isinstance(a, ProdTy) and isinstance(b, ProdTy):
        return compatible(a.left, b.left) and compatible(a.right, b.right)
    return a == b
