"""FQC layer (paper §8): exact ring arithmetic, term typing, levels, prelude."""
import numpy as np
import pytest

from fqc import terms as F
from fqc.prelude import PRELUDE
from fqc import ring


def U(t, k=None):
    return F.unitary(t, k)


def test_zeta_power_is_identity():
    for k in (2, 3, 4):
        z = F.Phase(1, k)
        m = F.unitary(F.scalar(1, k, F.ONE), k)
        assert np.isclose(abs(m[0, 0]), 1)
        # zeta^(2^k) = 1  <=>  applying the phase 2^k times is the identity
        t = F.Id(F.ONE)
        for _ in range(2**k):
            t = F.Comp(F.scalar(1, k, F.ONE), t)
        assert np.allclose(F.unitary(t, k), np.eye(1))


@pytest.mark.parametrize("name", sorted(PRELUDE))
def test_prelude_is_unitary_exactly(name):
    t = PRELUDE[name]()
    k = max(F.required_level(t), 2)
    m = F.unitary(t, k)
    assert np.allclose(m @ m.conj().T, np.eye(m.shape[0]), atol=1e-12)


def test_known_matrices():
    k = 3
    assert np.allclose(U(F.X(), k), [[0, 1], [1, 0]])
    assert np.allclose(U(F.Z(), k), [[1, 0], [0, -1]])
    assert np.allclose(U(F.H(), k), np.array([[1, 1], [1, -1]]) / np.sqrt(2))
    assert np.allclose(U(F.CX(), k), [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0]])
    assert np.allclose(U(F.T(), k), np.diag([1, np.exp(1j * np.pi / 4)]))


def test_v_squared_is_x_and_braid_relation_exactly():
    V, S = F.Vterm(), F.S()
    assert np.allclose(U(F.Comp(V, V), 3), U(F.X(), 3))
    assert np.allclose(U(F.compose(V, S, V), 3), U(F.compose(S, V, S), 3))


def test_levels():
    assert F.required_level(F.X()) == 2
    assert F.required_level(F.H()) == 3  # H needs zeta_8
    assert F.required_level(F.T()) == 3
    assert F.required_level(F.CX()) == 2


def test_types_and_shapes():
    assert F.qubit_shape(F.CX().src) == [F.TWO, F.TWO] or len(F.qubit_shape(F.CX().src)) == 2
    assert len(F.qubit_shape(F.CCX().src)) == 3
    with pytest.raises(F.FqcTypeError):
        F.Comp(F.CX(), F.X())  # type mismatch in composition


def test_h_squared_is_identity():
    # the matrices are computed exactly in the ring and converted to floating point only at the end
    assert np.allclose(F.unitary(F.Comp(F.H(), F.H()), 3), np.eye(2), atol=1e-15)
