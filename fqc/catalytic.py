"""The catalytic embedding of FQC (arXiv:2602.16927, Definitions 16-17, Lemma 18, Theorem 4).

Phi_k : Pi_k -> Pi_(k-1) (k >= 3) trades one level of roots of unity for one auxiliary qubit:  Phi(a) acts on
2 x n, and  f = g in Pi_k  iff  Phi(f) = Phi(g) in Pi_(k-1).  With the catalyst c = (H o T_k) x id,
c Phi(a) c^-1 = a (+) a*, where a* replaces zeta_k by -zeta_k.

The paper defines Phi on the generators of a PROP (objects n, monoidal product (+)).  The terms of this
project also have (x) and structural combinators, handled here by functoriality:
    Phi(structural u) = id_2 x u,   Phi(a x b) = Phi(a x id) o Phi(id x b),
    Phi(a (+) b) = s^-1 o (Phi a (+) Phi b) o s   with s : 2 x (A+B) <-> (2 x A) + (2 x B).
"""
from __future__ import annotations

from . import terms as F


def _check(k: int):
    if k < 3:
        raise F.FqcTypeError("the catalytic embedding is defined for k >= 3")


def _exponent(p: F.Phase, k: int) -> int:
    a, d = p.reduced()
    if d > k:
        raise F.FqcTypeError(f"phase of level {d} in a level-{k} term")
    return (a << (k - d)) % (1 << k)


def conjugate(t: F.Term, k: int) -> F.Term:
    """a* (Definition 16): zeta_k -> -zeta_k; V, symmetries and structure are fixed."""
    _check(k)
    if isinstance(t, F.Phase):
        e = _exponent(t, k)
        return F.Phase((e + (e % 2) * (1 << (k - 1))) % (1 << k), k)
    if isinstance(t, F.Comp):
        return F.Comp(conjugate(t.g, k), conjugate(t.f, k))
    if isinstance(t, F.Plus):
        return F.Plus(conjugate(t.left, k), conjugate(t.right, k))
    if isinstance(t, F.Times):
        return F.Times(conjugate(t.left, k), conjugate(t.right, k))
    if isinstance(t, F.Inv):
        return F.Inv(conjugate(t.u, k))
    return t


def _phi_left(phi_a: F.Term, a: F.Term, b: F.FType) -> F.Term:
    """Phi(a x id_B) : 2 x (A x B) <-> 2 x (A' x B), from Phi(a) : 2 x A <-> 2 x A'."""
    return F.compose(F.AssocTimes(F.TWO, a.tgt, b), F.Times(phi_a, F.Id(b)), F.Inv(F.AssocTimes(F.TWO, a.src, b)))


def _phi_right(phi_b: F.Term, a: F.FType, b: F.Term) -> F.Term:
    """Phi(id_A x b), by conjugating Phi(b x id_A) with the symmetry."""
    before = F.Times(F.Id(F.TWO), F.SwapTimes(a, b.src))  # 2 x (A x B) -> 2 x (B x A)
    after = F.Times(F.Id(F.TWO), F.SwapTimes(b.tgt, a))
    return F.compose(after, _phi_left(phi_b, b, a), before)


def phi(t: F.Term, k: int) -> F.Term:
    """Phi_k(t) : 2 x src(t) <-> 2 x tgt(t), a term of level k-1."""
    _check(k)
    if isinstance(t, F.Phase):
        e = _exponent(t, k)
        unit = F.UnitTimes(F.ONE)  # 1 x 1 <-> 1
        base = F.Times(F.Id(F.TWO), F.Phase(e // 2, k - 1))
        if e % 2:
            # Phi(zeta_k) = X o (id (+) zeta_(k-1)) on 2; transport it along 2 x 1 ~ 2
            m = F.Comp(F.X(), F.Plus(F.Id(F.ONE), F.Phase(1, k - 1)))
            to2 = F.Comp(F.Plus(unit, unit), F.Dist(F.ONE, F.ONE, F.ONE))  # 2 x 1 <-> 2
            base = F.Comp(base, F.compose(F.Inv(to2), m, to2))
        return base
    if isinstance(t, F.Comp):
        return F.Comp(phi(t.g, k), phi(t.f, k))
    if isinstance(t, F.Inv):
        return F.Inv(phi(t.u, k))
    if isinstance(t, F.Plus):
        def split(a, b):  # 2 x (A + B) <-> (2 x A) + (2 x B)
            return F.compose(F.Plus(F.SwapTimes(a, F.TWO), F.SwapTimes(b, F.TWO)), F.Dist(a, b, F.TWO),
                             F.SwapTimes(F.TWO, F.Sum(a, b)))

        return F.compose(F.Inv(split(t.left.tgt, t.right.tgt)), F.Plus(phi(t.left, k), phi(t.right, k)),
                         split(t.left.src, t.right.src))
    if isinstance(t, F.Times):
        a, b = t.left, t.right
        return F.Comp(_phi_left(phi(a, k), a, b.tgt), _phi_right(phi(b, k), a.src, b))
    return F.Times(F.Id(F.TWO), t)  # V, symmetries, associators, unitors, distributor, identities


def catalyst(k: int, typ: F.FType) -> F.Term:
    """c_(k,n) = (H o T_k) x id_n."""
    _check(k)
    return F.Times(F.Comp(F.H(), F.Plus(F.Id(F.ONE), F.Phase(1, k))), F.Id(typ))
