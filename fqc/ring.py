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
from typing import Iterable, List, Sequence


class Elt:
    """An element of Q[zeta_k] (in practice always inside Z[1/2][zeta_k])."""

    __slots__ = ("k", "c")

    def __init__(self, k: int, coeffs: Sequence[Fraction]):
        self.k = k
        n = 1 << (k - 1)
        if len(coeffs) != n:
            raise ValueError("wrong coefficient count")
        self.c = tuple(Fraction(x) for x in coeffs)

    # -- constructors -------------------------------------------------
    @staticmethod
    def zero(k: int) -> "Elt":
        return Elt(k, [0] * (1 << (k - 1)))

    @staticmethod
    def one(k: int) -> "Elt":
        return Elt.from_int(k, 1)

    @staticmethod
    def from_int(k: int, v) -> "Elt":
        c = [Fraction(0)] * (1 << (k - 1))
        c[0] = Fraction(v)
        return Elt(k, c)

    @staticmethod
    def zeta_pow(k: int, e: int) -> "Elt":
        """zeta_k^e for any integer e (negative allowed)."""
        n = 1 << k
        half = n >> 1
        e %= n
        sign = 1
        if e >= half:
            e -= half
            sign = -1
        c = [Fraction(0)] * half
        c[e] = Fraction(sign)
        return Elt(k, c)

    # -- ring operations ------------------------------------------------
    def __add__(self, other: "Elt") -> "Elt":
        if isinstance(other, int):
            other = Elt.from_int(self.k, other)
        return Elt(self.k, [a + b for a, b in zip(self.c, other.c)])

    __radd__ = __add__

    def __neg__(self) -> "Elt":
        return Elt(self.k, [-a for a in self.c])

    def __sub__(self, other: "Elt") -> "Elt":
        return self + (-other)

    def __mul__(self, other) -> "Elt":
        if isinstance(other, (int, Fraction)):
            return Elt(self.k, [a * other for a in self.c])
        half = 1 << (self.k - 1)
        out = [Fraction(0)] * half
        for i, a in enumerate(self.c):
            if a == 0:
                continue
            for j, b in enumerate(other.c):
                if b == 0:
                    continue
                e = i + j
                if e >= half:
                    out[e - half] -= a * b
                else:
                    out[e] += a * b
        return Elt(self.k, out)

    __rmul__ = __mul__

    def conj(self) -> "Elt":
        """Complex conjugate: zeta -> zeta^-1."""
        acc = Elt.zero(self.k)
        for j, a in enumerate(self.c):
            if a != 0:
                acc = acc + Elt.zeta_pow(self.k, -j) * a
        return acc

    # -- comparison ------------------------------------------------------
    def __eq__(self, other) -> bool:
        if isinstance(other, int):
            other = Elt.from_int(self.k, other)
        return isinstance(other, Elt) and self.k == other.k and self.c == other.c

    def __hash__(self) -> int:
        return hash((self.k, self.c))

    def is_zero(self) -> bool:
        return all(a == 0 for a in self.c)

    def to_complex(self) -> complex:
        n = 1 << self.k
        return sum(float(a) * cmath.exp(2j * math.pi * j / n) for j, a in enumerate(self.c))

    def __repr__(self) -> str:
        terms = []
        for j, a in enumerate(self.c):
            if a != 0:
                terms.append(f"{a}*z^{j}")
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
