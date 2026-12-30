"""The equations of FQC and One Rig checked in exact arithmetic, the catalytic embedding (Theorem 4,
Lemma 18), and the structural combinators of Pi_k. (Measurement axioms: test_equivalence_exact.py.)"""
import random

import numpy as np
import pytest

from fqc import catalytic as C
from fqc import exact as E
from fqc import terms as F
from fqc.equivalence import same_channel, same_term, same_with_clean_ancillas
from fqc.laws import c0, c1, control_equations, fqc_equations
from fqc.ring import Elt, m_dagger, m_equal, m_identity, m_is_unitary, m_mul
from tests.test_exact_lowering import mux, random_term


# -- generators, derived gates, arithmetic ----------------------------------------------------------
@pytest.mark.parametrize("k", [2, 3, 4, 5, 6])
def test_fqc_equations_hold_exactly(k):
    for name, lhs, rhs in fqc_equations(k):
        assert m_equal(lhs.matrix(k), rhs.matrix(k)), name


@pytest.mark.parametrize("k", [3, 4, 7])
def test_derived_gates_are_exact(k):
    i = Elt.zeta_pow(k, 1 << (k - 2))
    zero, one = Elt.zero(k), Elt.one(k)
    r = (Elt.zeta_pow(k, 1 << (k - 3)) - Elt.zeta_pow(k, 3 << (k - 3))) * one  # sqrt 2
    assert r * r == Elt.from_int(k, 2)
    h = F.H().matrix(k)
    assert [[x * r for x in row] for row in h] == [[one, one], [one, -one]]  # sqrt 2 H = [[1,1],[1,-1]]
    assert F.X().matrix(k) == [[zero, one], [one, zero]]
    assert F.Y().matrix(k) == [[zero, -i], [i, zero]]
    assert F.Z().matrix(k) == [[one, zero], [zero, -one]]
    assert F.S().matrix(k) == [[one, zero], [zero, i]]
    for term in (F.V(), F.H(), F.Y(), F.T()):
        assert m_is_unitary(term.matrix(k), k)
    assert same_term(F.Comp(F.H(), F.H()), F.Id(F.TWO))  # consecutive Hadamards


def test_level_two_has_no_hadamard():
    with pytest.raises(F.FqcTypeError):
        F.H().matrix(2)


def test_ring_is_a_field_on_the_elements_used():
    k = 5
    for e in range(1 << k):
        z = Elt.zeta_pow(k, e)
        assert z * z.conj() == Elt.one(k)
        assert np.isclose(z.to_complex(), np.exp(2j * np.pi * e / 32), atol=1e-12)


# -- One Rig control equations ------------------------------------------------------------------------
def samples():
    rng = random.Random(3)
    out = [(F.X(), F.V(), F.T(), F.S()), (F.H(), F.Y(), F.Z(), F.V())]
    for n in (1, 2):
        for _ in range(4):
            out.append(tuple(random_term(rng, n, 2) for _ in range(3)) + (random_term(rng, 1, 1),))
    return out


@pytest.mark.parametrize("f, f1, f2, side", samples())
def test_one_rig_control_equations(f, f1, f2, side):
    for name, lhs, rhs in control_equations(f, f1, f2, side):
        assert (lhs.src, lhs.tgt) == (rhs.src, rhs.tgt), name
        assert same_term(lhs, rhs), name


def test_c0_and_c1_are_the_two_blocks_of_a_multiplexor():
    u, v = F.H(), F.T()
    assert same_term(F.Comp(c0(u), c1(v)), mux(u, v, F.TWO))


# -- equivalence -------------------------------------------------------------------------------------
def test_doubly_controlled_z():
    ccz = F.ctrl(F.CZ())
    via_ccx = F.compose(F.Times(F.Id(F.TWO), F.Times(F.Id(F.TWO), F.H())), F.CCX(),
                        F.Times(F.Id(F.TWO), F.Times(F.Id(F.TWO), F.H())))
    assert same_term(ccz, via_ccx)
    assert not same_term(ccz, F.CCX())


def test_global_phase():
    a, b = F.compose(F.S(), F.V(), F.S()), F.H()  # H = zeta_8^7 S V S
    assert same_channel(a, b) and not same_term(a, b)


def test_clean_ancilla_equivalence():
    # Toffoli-style: compute a AND b into a clean ancilla, apply Z, uncompute == CZ on (a, b)
    assoc = F.AssocTimes(F.TWO, F.TWO, F.TWO)
    compute = F.CCX()
    z_on_last = F.Times(F.Id(F.TWO), F.Times(F.Id(F.TWO), F.Z()))
    lhs = F.compose(compute, z_on_last, compute)
    rhs = F.compose(assoc, F.Times(F.CZ(), F.Id(F.TWO)), F.Inv(assoc))
    assert same_with_clean_ancillas(lhs, rhs, 1)
    assert not same_channel(lhs, rhs)


# -- catalytic embedding (the paper's auxiliary-qubit construction) ----------------------------------
def terms_of_level(k, rng, n):
    atoms = [F.X(), F.V(), F.S(), F.H(), F.Plus(F.Id(F.ONE), F.Phase(1, k)), F.scalar(3, k, F.TWO)]
    if n == 1:
        return F.compose(*[rng.choice(atoms) for _ in range(rng.randint(2, 4))])
    a, b = terms_of_level(k, rng, 1), terms_of_level(k, rng, 1)
    return rng.choice([F.Times(a, b), mux(a, b, F.TWO), F.Comp(F.ctrl(a), F.Times(b, F.Id(F.TWO)))])


@pytest.mark.parametrize("k", [3, 4])
@pytest.mark.parametrize("n", [1, 2])
def test_catalytic_embedding_lemma_18(k, n):
    rng = random.Random(k * 10 + n)
    for _ in range(8):
        a = terms_of_level(k, rng, n)
        image = C.phi(a, k)
        assert F.required_level(image) <= k - 1  # one level lower, also for the phases inside H
        lowered = E.lift(image.matrix(k - 1), k)
        cat = C.catalyst(k, a.src).matrix(k)
        lhs = m_mul(m_mul(cat, lowered, k), m_dagger(cat, k), k)
        assert m_equal(lhs, F.Plus(a, C.conjugate(a, k)).matrix(k)), F.show_term(a)


def test_catalytic_embedding_reflects_equality():
    # Theorem 4: f = g in Pi_k iff Phi(f) = Phi(g) in Pi_(k-1)
    rng = random.Random(11)
    terms = [terms_of_level(3, rng, 1) for _ in range(25)] + [F.Comp(F.H(), F.H()), F.Id(F.TWO)]
    images = [C.phi(t, 3).matrix(2) for t in terms]  # the images live in Pi_2
    matrices = [t.matrix(3) for t in terms]
    for i in range(len(terms)):
        for j in range(len(terms)):
            assert m_equal(matrices[i], matrices[j]) == m_equal(images[i], images[j])


def test_catalytic_embedding_uses_one_level_less():
    a = F.Plus(F.Id(F.ONE), F.Phase(1, 4))
    assert F.required_level(C.phi(a, 4)) == 3
    assert m_is_unitary(C.phi(a, 4).matrix(3), 3)
    h = C.phi(F.H(), 3).matrix(2)  # Hadamard itself needs level 3; its image lives in Pi_2
    assert m_is_unitary(h, 2) and not m_equal(h, m_identity(2, 4))


# --- structural combinators: independent reference definitions on labelled basis vectors ----------------
TYPES = [F.ZERO, F.ONE, F.TWO, F.Sum(F.TWO, F.ONE), F.Tensor(F.TWO, F.Sum(F.ONE, F.TWO))]


def basis(t):
    """The basis of a type as nested labels: a second, independent definition of the ordering."""
    if isinstance(t, F.Zero):
        return []
    if isinstance(t, F.One):
        return ["*"]
    if isinstance(t, F.Sum):
        return [("l", x) for x in basis(t.left)] + [("r", y) for y in basis(t.right)]
    return [(x, y) for x in basis(t.left) for y in basis(t.right)]


def expect(term, f, k=3):
    """term must be the basis bijection f : basis(src) -> basis(tgt)."""
    src, tgt, m = basis(term.src), basis(term.tgt), term.matrix(k)
    assert len(src) == len(tgt) == F.dim(term.src)
    for j, x in enumerate(src):
        assert [m[i][j].is_zero() for i in range(len(tgt))] == [y != f(x) for y in tgt]
        assert m[tgt.index(f(x))][j] == m_identity(k, 1)[0][0]
    if src:
        assert m_is_unitary(m, k)


@pytest.mark.parametrize("a", TYPES, ids=str)
@pytest.mark.parametrize("b", TYPES, ids=str)
def test_structural_combinators(a, b):
    c = F.Sum(F.ONE, F.TWO)
    expect(F.SwapPlus(a, b), lambda x: ("r" if x[0] == "l" else "l", x[1]))
    expect(F.SwapTimes(a, b), lambda x: (x[1], x[0]))
    expect(F.AssocTimes(a, b, c), lambda x: (x[0][0], (x[0][1], x[1])))
    expect(F.AssocPlus(a, b, c), lambda x: (("l", x[1][1]) if x[1][0] == "l" else ("r", ("l", x[1][1])))
           if x[0] == "l" else ("r", ("r", x[1])))
    expect(F.Dist(a, b, c), lambda x: (x[0][0], (x[0][1], x[1])))
    expect(F.UnitPlus(a), lambda x: x[1])
    expect(F.UnitTimes(a), lambda x: x[1])
    expect(F.Inv(F.SwapTimes(a, b)), lambda x: (x[1], x[0]))
    assert F.dim(F.Absorb(a).src) == F.dim(F.Absorb(a).tgt) == 0


def test_composition_is_type_checked():
    with pytest.raises(F.FqcTypeError):
        F.Comp(F.X(), F.Id(F.ONE))
