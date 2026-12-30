"""Exact comparisons of R_k(u) matrices.  No floating point is used anywhere in this module.

Entries live in Q(zeta_k) (fqc/ring.py), a field, so "a is a unit-modulus multiple of b" is decided by
cross-multiplication: pick b_rs != 0 and require |a_rs|^2 = |b_rs|^2 and a_ij b_rs = a_rs b_ij for all ij.
"""
from __future__ import annotations

from typing import Sequence

from .ring import Elt, Matrix, m_equal, m_identity


def lift(m: Matrix, to: int) -> Matrix:
    """Move a level-k matrix to level `to` >= k, using zeta_k = zeta_to^(2^(to-k))."""
    def one(x: Elt) -> Elt:
        if x.k > to:
            raise ValueError(f"cannot lift level {x.k} to the lower level {to}")
        return Elt(to, {j << (to - x.k): a for j, a in x.c.items()})

    return [[one(x) for x in row] for row in m]


def is_identity(m: Matrix) -> bool:
    return bool(m) and m_equal(m, m_identity(m[0][0].k, len(m)))


def is_scalar(m: Matrix) -> bool:
    """Is m a multiple of the identity?"""
    return all((x == m[0][0]) if i == j else x.is_zero() for i, row in enumerate(m) for j, x in enumerate(row))


def equal_up_to_phase(a: Matrix, b: Matrix) -> bool:
    """a = lambda b for some lambda with |lambda| = 1 (any level-k scalar, not only a power of zeta)."""
    if len(a) != len(b):
        return False
    pivot = next(((r, s) for r, row in enumerate(b) for s, x in enumerate(row) if not x.is_zero()), None)
    if pivot is None:
        return False
    r, s = pivot
    p, q = a[r][s], b[r][s]
    if p * p.conj() != q * q.conj():
        return False
    return all(x * q == p * y for ra, rb in zip(a, b) for x, y in zip(ra, rb))


def permute(g: Matrix, targets: Sequence[int]) -> Matrix:
    """The matrix of an n-qubit gate applied to the wires `targets`, a permutation of range(n).
    Wire 0 is the most significant bit."""
    n = len(targets)

    def index(i: int) -> int:
        out = 0
        for w in targets:
            out = (out << 1) | ((i >> (n - 1 - w)) & 1)
        return out

    return [[g[index(i)][index(j)] for j in range(1 << n)] for i in range(1 << n)]
