"""FQC / Pi_k reversible core (paper §8).

Reversible types   A, B ::= 0 | 1 | A (+) B | A (x) B                 [D §8.1]
Reversible terms   u : A <-> B, built from
  * structural combinators (associativity, symmetry, units, distributivity,
    absorption) and their inverses                                    [D §8.1]
  * sequential composition, (+) and (x)                               [D §8.1]
  * the FQC generators zeta_k : 1 <-> 1 and V : 2 <-> 2, 2 := 1 (+) 1  [D §8.2]
Derived:  X := swap_plus_{1,1},  S := id_1 (+) zeta_k^(2^(k-2))        [D §8.2]

Interpretation R_k (paper §8.3):  R_k(zeta_k) = e^{2 pi i/2^k},
R_k(V) = 1/2 [[1+i, 1-i], [1-i, 1+i]]; structural combinators are the evident
permutation matrices, composition is matrix product, (+) block-diagonal and
(x) the Kronecker product.  The basis of A (+) B is the basis of A followed by
that of B; the basis of A (x) B is lexicographic.  With this convention
associators, units and the distributor are identity matrices and only the two
symmetries move basis vectors.

Design decisions that are NOT stated in the paper (flagged for review):
  * Level-polymorphic phases.  The paper fixes a level k per region and says
    each exact primitive phase e^{2 pi i a/2^d} forces k >= d (§8.4).  We store
    phases as Phase(a, d) and interpret them at any level k >= d as
    zeta_k^(a * 2^(k-d)), which is exactly the paper's level translation
    zeta_k -> zeta_l^(2^(l-k)).
  * The list of structural combinators below (the paper only gives examples).
  * Qubit-register convention: a qubit is the type 1 (+) 1 with |0> = inl,
    |1> = inr; n qubits are a right-nested tensor.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from .ring import (
    Elt,
    Matrix,
    m_blockdiag,
    m_dagger,
    m_identity,
    m_kron,
    m_mul,
    m_zero,
)


class FqcTypeError(Exception):
    pass


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------
class FType:
    pass


@dataclass(frozen=True)
class Zero(FType):
    def __str__(self):
        return "0"


@dataclass(frozen=True)
class One(FType):
    def __str__(self):
        return "1"


@dataclass(frozen=True)
class Sum(FType):
    left: FType
    right: FType

    def __str__(self):
        return f"({self.left} + {self.right})"


@dataclass(frozen=True)
class Tensor(FType):
    left: FType
    right: FType

    def __str__(self):
        return f"({self.left} * {self.right})"


ZERO = Zero()
ONE = One()
TWO = Sum(ONE, ONE)  # a qubit, 2 := 1 (+) 1


def dim(t: FType) -> int:
    if isinstance(t, Zero):
        return 0
    if isinstance(t, One):
        return 1
    if isinstance(t, Sum):
        return dim(t.left) + dim(t.right)
    if isinstance(t, Tensor):
        return dim(t.left) * dim(t.right)
    raise TypeError(t)


def show_type(t: FType) -> str:
    if t == TWO:
        return "qubit"
    if isinstance(t, Sum):
        return f"({show_type(t.left)} + {show_type(t.right)})"
    if isinstance(t, Tensor):
        return f"({show_type(t.left)} * {show_type(t.right)})"
    return str(t)


def qubit_shape(t: FType) -> Optional[list]:
    """Return the list of qubit leaves if t is a quantum-only interface
    (built from qubits and the tensor unit, paper §5.1), else None."""
    if t == ONE:
        return []
    if t == TWO:
        return ["q"]
    if isinstance(t, Tensor):
        a, b = qubit_shape(t.left), qubit_shape(t.right)
        if a is None or b is None:
            return None
        return a + b
    return None


def qubits_type(n: int) -> FType:
    """Right-nested tensor of n qubits (n = 0 gives 1)."""
    if n == 0:
        return ONE
    if n == 1:
        return TWO
    return Tensor(TWO, qubits_type(n - 1))


# ---------------------------------------------------------------------------
# Terms
# ---------------------------------------------------------------------------
class Term:
    """Base class: every term has a source and a target type."""

    @property
    def src(self) -> FType:
        raise NotImplementedError

    @property
    def tgt(self) -> FType:
        raise NotImplementedError

    # evaluation at level k --------------------------------------------------
    def matrix(self, k: int) -> Matrix:
        raise NotImplementedError


@dataclass(frozen=True)
class Id(Term):
    typ: FType

    src = property(lambda s: s.typ)
    tgt = property(lambda s: s.typ)

    def matrix(self, k):
        return m_identity(k, dim(self.typ))


@dataclass(frozen=True)
class Comp(Term):
    """g after f (written g o f in the paper); f is applied first."""

    g: Term
    f: Term

    def __post_init__(self):
        if self.f.tgt != self.g.src:
            raise FqcTypeError(
                f"cannot compose: first term ends in {show_type(self.f.tgt)} "
                f"but second starts at {show_type(self.g.src)}"
            )

    src = property(lambda s: s.f.src)
    tgt = property(lambda s: s.g.tgt)

    def matrix(self, k):
        return m_mul(self.g.matrix(k), self.f.matrix(k), k)


@dataclass(frozen=True)
class Plus(Term):
    left: Term
    right: Term

    src = property(lambda s: Sum(s.left.src, s.right.src))
    tgt = property(lambda s: Sum(s.left.tgt, s.right.tgt))

    def matrix(self, k):
        return m_blockdiag(self.left.matrix(k), self.right.matrix(k), k)


@dataclass(frozen=True)
class Times(Term):
    left: Term
    right: Term

    src = property(lambda s: Tensor(s.left.src, s.right.src))
    tgt = property(lambda s: Tensor(s.left.tgt, s.right.tgt))

    def matrix(self, k):
        return m_kron(self.left.matrix(k), self.right.matrix(k), k)


@dataclass(frozen=True)
class Phase(Term):
    """The scalar e^{2 pi i a / 2^d} : 1 <-> 1, i.e. zeta_k^(a*2^(k-d)) at level k >= d."""

    a: int
    d: int

    src = property(lambda s: ONE)
    tgt = property(lambda s: ONE)

    def reduced(self) -> Tuple[int, int]:
        """(a', d') in lowest terms, with d' = 0 when the phase is 1."""
        a, d = self.a % (1 << self.d), self.d
        if a == 0:
            return 0, 0
        while a % 2 == 0:
            a //= 2
            d -= 1
        return a, d

    def matrix(self, k):
        a, d = self.reduced()
        if d > k:
            raise FqcTypeError(f"phase e^(2 pi i {a}/2^{d}) needs level k >= {d}, got k={k}")
        e = a * (1 << (k - d)) if d > 0 else 0
        return [[Elt.zeta_pow(k, e)]]


@dataclass(frozen=True)
class V(Term):
    """sqrt(NOT): V : 2 <-> 2 (FQC generator, requires k >= 2)."""

    src = property(lambda s: TWO)
    tgt = property(lambda s: TWO)

    def matrix(self, k):
        if k < 2:
            raise FqcTypeError("V needs level k >= 2")
        i = Elt.zeta_pow(k, 1 << (k - 2))
        half = Fraction_half()
        one = Elt.one(k)
        p = (one + i) * half
        q = (one - i) * half
        return [[p, q], [q, p]]


def Fraction_half():
    from fractions import Fraction

    return Fraction(1, 2)


@dataclass(frozen=True)
class SwapPlus(Term):
    a: FType
    b: FType
    src = property(lambda s: Sum(s.a, s.b))
    tgt = property(lambda s: Sum(s.b, s.a))

    def matrix(self, k):
        da, db = dim(self.a), dim(self.b)
        n = da + db
        m = m_zero(k, n, n)
        one = Elt.one(k)
        for i in range(da):
            m[db + i][i] = one
        for j in range(db):
            m[j][da + j] = one
        return m


@dataclass(frozen=True)
class SwapTimes(Term):
    a: FType
    b: FType
    src = property(lambda s: Tensor(s.a, s.b))
    tgt = property(lambda s: Tensor(s.b, s.a))

    def matrix(self, k):
        da, db = dim(self.a), dim(self.b)
        n = da * db
        m = m_zero(k, n, n)
        one = Elt.one(k)
        for i in range(da):
            for j in range(db):
                m[j * da + i][i * db + j] = one
        return m


class _Perm(Term):
    """Structural isomorphisms that are the identity matrix in our basis ordering."""

    def matrix(self, k):
        return m_identity(k, dim(self.src))


@dataclass(frozen=True)
class AssocPlus(_Perm):
    a: FType
    b: FType
    c: FType
    src = property(lambda s: Sum(Sum(s.a, s.b), s.c))
    tgt = property(lambda s: Sum(s.a, Sum(s.b, s.c)))


@dataclass(frozen=True)
class AssocTimes(_Perm):
    a: FType
    b: FType
    c: FType
    src = property(lambda s: Tensor(Tensor(s.a, s.b), s.c))
    tgt = property(lambda s: Tensor(s.a, Tensor(s.b, s.c)))


@dataclass(frozen=True)
class UnitPlus(_Perm):
    """0 (+) A <-> A"""

    a: FType
    src = property(lambda s: Sum(ZERO, s.a))
    tgt = property(lambda s: s.a)


@dataclass(frozen=True)
class UnitTimes(_Perm):
    """1 (x) A <-> A"""

    a: FType
    src = property(lambda s: Tensor(ONE, s.a))
    tgt = property(lambda s: s.a)


@dataclass(frozen=True)
class Dist(_Perm):
    """(A (+) B) (x) C <-> (A (x) C) (+) (B (x) C)   (paper's d_{A,B,C})"""

    a: FType
    b: FType
    c: FType
    src = property(lambda s: Tensor(Sum(s.a, s.b), s.c))
    tgt = property(lambda s: Sum(Tensor(s.a, s.c), Tensor(s.b, s.c)))


@dataclass(frozen=True)
class Absorb(_Perm):
    """0 (x) A <-> 0"""

    a: FType
    src = property(lambda s: Tensor(ZERO, s.a))
    tgt = property(lambda s: ZERO)


@dataclass(frozen=True)
class Inv(Term):
    """Inverse of a reversible term (every term of Pi_k is invertible)."""

    u: Term
    src = property(lambda s: s.u.tgt)
    tgt = property(lambda s: s.u.src)

    def matrix(self, k):
        return m_dagger(self.u.matrix(k), k)


# ---------------------------------------------------------------------------
# Derived constructors (all expand into the primitives above)
# ---------------------------------------------------------------------------
def compose(*terms: Term) -> Term:
    """compose(g, f, ...) = g o f o ... (rightmost applied first)."""
    out = terms[-1]
    for t in reversed(terms[:-1]):
        out = Comp(t, out)
    return out


def scalar(a: int, d: int, typ: FType) -> Term:
    """Global scalar phase e^{2 pi i a/2^d} on a system of type A, via 1 (x) A."""
    ut = UnitTimes(typ)
    return Comp(ut, Comp(Times(Phase(a, d), Id(typ)), Inv(ut)))


def X() -> Term:
    return SwapPlus(ONE, ONE)


def S() -> Term:
    return Plus(Id(ONE), Phase(1, 2))


def Sdg() -> Term:
    return Inv(S())


def Z() -> Term:
    return Comp(S(), S())


def T() -> Term:
    return Plus(Id(ONE), Phase(1, 3))


def Tdg() -> Term:
    return Inv(T())


def Vterm() -> Term:
    return V()


def Vdg() -> Term:
    return Inv(V())


def H() -> Term:
    """Hadamard = e^{-i pi/4} * (S o V o S); exact at level k >= 3 (§8.4)."""
    return Comp(scalar(7, 3, TWO), compose(S(), V(), S()))


def Y() -> Term:
    """Y = i * X Z ... (exact at k >= 2)."""
    return Comp(scalar(1, 2, TWO), Comp(X(), Z()))


def ctrl(u: Term) -> Term:
    """Coherent control: controlled-u on  2 (x) A  (control = first factor).

    ctrl(u) = d^-1 o (id (+) (unit^-1 o u o unit)) o d with 2 = 1 (+) 1: the
    paper's coherent routing through distributivity (§8.1, §8.3).  The result
    is a Hilbert-space direct sum, not a classical case (§3.4, §6).
    """
    if u.src != u.tgt:
        raise FqcTypeError("ctrl needs an endomorphism u : A <-> A")
    a = u.src
    d = Dist(ONE, ONE, a)
    ut = UnitTimes(a)
    inner = Comp(Inv(ut), Comp(u, ut))
    mid = Plus(Id(Tensor(ONE, a)), inner)
    return Comp(Inv(d), Comp(mid, d))


def CX() -> Term:
    return ctrl(X())


def CZ() -> Term:
    return ctrl(Z())


def CY() -> Term:
    return ctrl(Y())


def SWAP() -> Term:
    return SwapTimes(TWO, TWO)


def CCX() -> Term:
    return ctrl(ctrl(X()))


def CH() -> Term:
    return ctrl(H())


# ---------------------------------------------------------------------------
# Analysis helpers
# ---------------------------------------------------------------------------
def required_level(t: Term) -> int:
    """Smallest k satisfying the syntactic constraint of §8.4: each primitive
    phase e^{2 pi i a/2^d} (in lowest terms) needs k >= d; baseline k >= 2."""
    k = 2
    stack = [t]
    while stack:
        u = stack.pop()
        if isinstance(u, Phase):
            k = max(k, u.reduced()[1])
        elif isinstance(u, (Comp,)):
            stack += [u.g, u.f]
        elif isinstance(u, (Plus, Times)):
            stack += [u.left, u.right]
        elif isinstance(u, Inv):
            stack.append(u.u)
    return k


def interface_qubits(t: Term) -> Tuple[int, int]:
    """(#qubits at source, #qubits at target) if both are quantum-only interfaces."""
    s, g = qubit_shape(t.src), qubit_shape(t.tgt)
    if s is None or g is None:
        raise FqcTypeError(
            "the unitary region is not a quantum-only interface "
            f"({show_type(t.src)} <-> {show_type(t.tgt)})"
        )
    return len(s), len(g)


def unitary(t: Term, k: Optional[int] = None):
    """Concrete complex matrix R_k(t) as a numpy array (k defaults to the inferred level)."""
    from .ring import m_to_numpy

    kk = required_level(t) if k is None else k
    return m_to_numpy(t.matrix(kk))


def show_term(t: Term) -> str:
    if isinstance(t, Id):
        return f"id[{show_type(t.typ)}]"
    if isinstance(t, Comp):
        return f"({show_term(t.g)} @ {show_term(t.f)})"
    if isinstance(t, Plus):
        return f"({show_term(t.left)} + {show_term(t.right)})"
    if isinstance(t, Times):
        return f"({show_term(t.left)} * {show_term(t.right)})"
    if isinstance(t, Phase):
        a, d = t.reduced()
        return f"phase({t.a},{t.d})"
    if isinstance(t, V):
        return "V"
    if isinstance(t, Inv):
        return f"inv({show_term(t.u)})"
    names = {
        SwapPlus: "swap_plus",
        SwapTimes: "swap_times",
        AssocPlus: "assoc_plus",
        AssocTimes: "assoc_times",
        UnitPlus: "unit_plus",
        UnitTimes: "unit_times",
        Dist: "dist",
        Absorb: "absorb",
    }
    n = names[type(t)]
    args = [show_type(getattr(t, f)) for f in ("a", "b", "c") if hasattr(t, f)]
    return f"{n}[{', '.join(args)}]"
