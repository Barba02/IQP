"""Exact arithmetic in Z[1/2][zeta], zeta a primitive 2^k-th root of unity.

Paper §8.3 interprets FQC terms at level k with R_k(zeta_k) = e^{2 pi i / 2^k}
and R_k(V) = 1/2 [[1+i, 1-i], [1-i, 1+i]].  All entries therefore lie in the
ring Z[1/2][zeta_k].  Working in this ring (rather than in floating point)
makes equalities between FQC terms exact, which is what the "exact symbolic
variant" of §12.1 requires.

Representation.  N = 2^k.  The minimal polynomial of zeta over Q is
x^(N/2) + 1, so every element is a unique polynomial of degree < N/2 with
rational coefficients, and zeta^(N/2) = -1.
"""
from __future__ import annotations

import cmath
import math
from fractions import Fraction
from functools import lru_cache
from typing import List, Mapping


class Elt:
    """An element of Q[zeta_k] (in practice always inside Z[1/2][zeta_k]).

    Stored sparsely as {exponent: non-zero coefficient}.  A level-k element has up to 2^(k-1)
    coefficients, but phases and V use one or two, so large k (e.g. a QFT on many qubits) stays cheap.
    """

    __slots__ = ("k", "c")

    def __init__(self, k: int, coeffs: Mapping[int, Fraction]):
        self.k = k
        self.c = {j: Fraction(a) for j, a in coeffs.items() if a}

    # -- constructors -------------------------------------------------
    @staticmethod
    def zero(k: int) -> "Elt":
        return Elt(k, {})

    @staticmethod
    def one(k: int) -> "Elt":
        return Elt.from_int(k, 1)

    @staticmethod
    def from_int(k: int, v) -> "Elt":
        return Elt(k, {0: v})

    @staticmethod
    def zeta_pow(k: int, e: int) -> "Elt":
        """zeta_k^e for any integer e (negative allowed)."""
        n = 1 << k
        half = n >> 1
        e %= n
        return Elt(k, {e - half: -1} if e >= half else {e: 1})

    # -- ring operations ------------------------------------------------
    def __add__(self, other: "Elt") -> "Elt":
        if isinstance(other, int):
            other = Elt.from_int(self.k, other)
        out = dict(self.c)
        for j, b in other.c.items():
            out[j] = out.get(j, 0) + b
        return Elt(self.k, out)

    __radd__ = __add__

    def __neg__(self) -> "Elt":
        return Elt(self.k, {j: -a for j, a in self.c.items()})

    def __sub__(self, other: "Elt") -> "Elt":
        return self + (-other)

    def __mul__(self, other) -> "Elt":
        if isinstance(other, (int, Fraction)):
            return Elt(self.k, {j: a * other for j, a in self.c.items()})
        half = 1 << (self.k - 1)
        out = {}
        for i, a in self.c.items():
            for j, b in other.c.items():
                e = i + j
                if e >= half:
                    out[e - half] = out.get(e - half, 0) - a * b
                else:
                    out[e] = out.get(e, 0) + a * b
        return Elt(self.k, out)

    __rmul__ = __mul__

    def conj(self) -> "Elt":
        """Complex conjugate: zeta -> zeta^-1."""
        half = 1 << (self.k - 1)
        # zeta^-j = -zeta^(half - j) for 0 < j < half
        return Elt(self.k, {(half - j if j else 0): (-a if j else a) for j, a in self.c.items()})

    # -- comparison ------------------------------------------------------
    def __eq__(self, other) -> bool:
        if isinstance(other, int):
            other = Elt.from_int(self.k, other)
        return isinstance(other, Elt) and self.k == other.k and self.c == other.c

    def __hash__(self) -> int:
        return hash((self.k, frozenset(self.c.items())))

    def is_zero(self) -> bool:
        return not self.c

    def to_complex(self) -> complex:
        n = 1 << self.k
        return sum((float(a) * cmath.exp(1j * (2 * math.pi * (j / n))) for j, a in sorted(self.c.items())), 0j)

    def __repr__(self) -> str:
        terms = [f"{a}*z^{j}" for j, a in sorted(self.c.items())]
        return "Elt(k=%d: %s)" % (self.k, " + ".join(terms) if terms else "0")


# ---------------------------------------------------------------------------
# Matrices over the ring: plain list-of-lists (small sizes only).
# ---------------------------------------------------------------------------
Matrix = List[List[Elt]]


def m_zero(k: int, rows: int, cols: int) -> Matrix:
    return [[Elt.zero(k) for _ in range(cols)] for _ in range(rows)]


def m_identity(k: int, n: int) -> Matrix:
    m = m_zero(k, n, n)
    for i in range(n):
        m[i][i] = Elt.one(k)
    return m


def m_mul(a: Matrix, b: Matrix, k: int) -> Matrix:
    rows = len(a)
    inner = len(b)
    cols = len(b[0]) if inner else (len(a[0]) if rows and a[0] else 0)
    if rows and len(a[0]) != inner:
        raise ValueError("dimension mismatch in matrix product")
    out = m_zero(k, rows, cols)
    for i in range(rows):
        for j in range(cols):
            acc = Elt.zero(k)
            for t in range(inner):
                x = a[i][t]
                if x.is_zero():
                    continue
                y = b[t][j]
                if y.is_zero():
                    continue
                acc = acc + x * y
            out[i][j] = acc
    return out


def m_kron(a: Matrix, b: Matrix, k: int) -> Matrix:
    ra, ca = len(a), (len(a[0]) if a else 0)
    rb, cb = len(b), (len(b[0]) if b else 0)
    out = m_zero(k, ra * rb, ca * cb)
    for i in range(ra):
        for j in range(ca):
            x = a[i][j]
            if x.is_zero():
                continue
            for p in range(rb):
                for q in range(cb):
                    out[i * rb + p][j * cb + q] = x * b[p][q]
    return out


def m_blockdiag(a: Matrix, b: Matrix, k: int) -> Matrix:
    ra, ca = len(a), (len(a[0]) if a else 0)
    rb, cb = len(b), (len(b[0]) if b else 0)
    out = m_zero(k, ra + rb, ca + cb)
    for i in range(ra):
        for j in range(ca):
            out[i][j] = a[i][j]
    for i in range(rb):
        for j in range(cb):
            out[ra + i][ca + j] = b[i][j]
    return out


def m_dagger(a: Matrix, k: int) -> Matrix:
    rows, cols = len(a), (len(a[0]) if a else 0)
    out = m_zero(k, cols, rows)
    for i in range(rows):
        for j in range(cols):
            out[j][i] = a[i][j].conj()
    return out


def m_scale(a: Matrix, s: Elt) -> Matrix:
    return [[x * s for x in row] for row in a]


def m_equal(a: Matrix, b: Matrix) -> bool:
    return len(a) == len(b) and all(
        len(r) == len(s) and all(x == y for x, y in zip(r, s)) for r, s in zip(a, b)
    )


def m_to_numpy(a: Matrix):
    import numpy as np

    rows = len(a)
    cols = len(a[0]) if rows else 0
    out = np.zeros((rows, cols), dtype=complex)
    for i in range(rows):
        for j in range(cols):
            out[i, j] = a[i][j].to_complex()
    return out


def m_is_unitary(a: Matrix, k: int) -> bool:
    n = len(a)
    return m_equal(m_mul(m_dagger(a, k), a, k), m_identity(k, n))


def equal_up_to_phase(a: Matrix, b: Matrix, k: int):
    """If a == zeta^j * b for some integer j, return j (0 <= j < 2^k); else None."""
    if len(a) != len(b):
        return None
    for j in range(1 << k):
        s = Elt.zeta_pow(k, j)
        if m_equal(a, m_scale(b, s)):
            return j
    return None
