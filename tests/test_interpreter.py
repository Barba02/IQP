"""Reference interpreter against the paper's closed-form results (§10, §17-§21)."""
import numpy as np
import pytest

from interpreter import states
from interpreter.interpreter import Interpreter, InterpreterError
from tests.helpers import ir_from_source, load_ir, rand_ket


def dm(label):
    return states.dm(states.ket(label))


def test_dephase_channel_on_random_states():
    ir = load_ir("dephase")
    Z = np.diag([1, -1])
    for seed in range(3):
        v = rand_ket(1, seed)
        rho = np.outer(v, v.conj())
        out = Interpreter(ir).run(state=v).unconditional_state()
        assert np.allclose(out, 0.5 * rho + 0.5 * Z @ rho @ Z)


def test_dephase_on_plus_gives_maximally_mixed():
    out = Interpreter(load_ir("dephase")).run(state=dm("+")).unconditional_state()
    assert np.allclose(out, np.eye(2) / 2)


def test_dephase_entangled_reference_loses_coherence():
    bell = np.array([1, 0, 0, 1]) / np.sqrt(2)
    out = Interpreter(load_ir("dephase")).run(state=bell, n_reference=1).unconditional_state()
    assert np.allclose(out, np.diag([0.5, 0, 0, 0.5]))


def test_bell_pair():
    r = Interpreter(load_ir("bell")).run()
    v = np.array([1, 0, 0, 1]) / np.sqrt(2)
    assert np.allclose(r.unconditional_state(), np.outer(v, v))


def test_teleportation_is_identity_channel():
    v = rand_ket(1, 3)
    out = Interpreter(load_ir("teleport")).run(state=v).unconditional_state()
    assert np.allclose(out, np.outer(v, v.conj()))


def test_teleportation_preserves_entanglement_with_reference():
    bell = np.array([1, 0, 0, 1]) / np.sqrt(2)
    out = Interpreter(load_ir("teleport")).run(state=bell, n_reference=1).unconditional_state()
    assert np.allclose(out, np.outer(bell, bell))


def test_for_is_iterated_body():
    out = Interpreter(load_ir("for_hadamard")).run(state=dm("0")).unconditional_state()
    assert np.allclose(out, dm("+"))  # H^3 = H


def test_classical_result_distribution():
    r = Interpreter(load_ir("classical_result")).run(state=dm("+"))
    d = r.distribution()
    assert d[(0,)] == pytest.approx(0.5) and d[(1,)] == pytest.approx(0.5)


# ---- paper Examples 21.1, 21.2, 21.3 -------------------------------------------------
def test_example_21_3_partial_trace_series():
    ir = load_ir("fair_coin_while")
    for m in (1, 2, 5, 10):
        r = Interpreter(ir, max_iter=m).run()
        assert r.total_mass == pytest.approx(1 - 2.0**-m, abs=1e-12)  # tr L_m
        assert r.loops[0].tail_mass == pytest.approx(2.0**-m, abs=1e-12)  # s_m
        assert not r.loops[0].converged


def test_example_21_3_converges_to_total_with_default_tolerance():
    r = Interpreter(load_ir("fair_coin_while")).run()
    L = r.loops[0]
    assert L.converged and L.tail_mass < 1e-12
    assert r.total_mass == pytest.approx(1.0, abs=2e-12)
    assert L.expected_guard_evaluations == pytest.approx(2.0, abs=1e-9)  # geometric(1/2)


def test_example_21_1_never_terminates_so_cap_is_reported():
    r = Interpreter(load_ir("diverge"), max_iter=50).run()
    assert r.total_mass == 0 and r.blocks == {} or r.total_mass == pytest.approx(0)
    L = r.loops[0]
    assert not L.converged and L.tail_mass == pytest.approx(1.0)


def test_example_21_2_exits_immediately():
    r = Interpreter(load_ir("exit_now")).run()
    assert r.total_mass == pytest.approx(1.0) and r.loops[0].converged and r.loops[0].iterations == 1


def test_loop_carrying_data_qubit_geometric_mixture():
    r = Interpreter(load_ir("rus_hadamard")).run(state=dm("0"))
    rho = r.unconditional_state()
    # data = H^k |0>, k ~ geometric: P(k even) = 2/3 -> |0>, P(k odd) = 1/3 -> |+>
    expect = 2 / 3 * dm("0") + 1 / 3 * dm("+")
    assert np.allclose(rho, expect, atol=1e-10)


def test_loop_in_for_sequences_two_loops():
    r = Interpreter(load_ir("loop_in_for"), max_iter=3).run()
    assert len(r.loops) == 2


def test_nested_if_branches_probability_and_state():
    r = Interpreter(load_ir("nested_if")).run(state=np.kron(rand_ket(1, 1), rand_ket(1, 2)))
    assert r.total_mass == pytest.approx(1.0)


def test_swap_join_permutes_qubits():
    x, y = rand_ket(1, 4), rand_ket(1, 5)
    out = Interpreter(load_ir("swap_join")).run(state=np.kron(x, y)).unconditional_state()
    a = np.outer(np.kron(x, y), np.kron(x, y).conj())
    b = np.outer(np.kron(y, x), np.kron(y, x).conj())
    assert np.allclose(out, 0.5 * a + 0.5 * b)


def test_wrong_input_shape_rejected():
    with pytest.raises(InterpreterError):
        Interpreter(load_ir("dephase")).run(state=np.eye(4) / 4)


def test_missing_bit_argument_rejected():
    ir = ir_from_source("proc f(b : bit) -> bit { return b; }")
    with pytest.raises(InterpreterError):
        Interpreter(ir).run()
    assert Interpreter(ir).run(args={"b": 1}).distribution() == {(1,): 1.0}


def test_no_renormalisation_mass_is_probability():
    r = Interpreter(load_ir("fair_coin_while"), max_iter=3).run()
    assert r.total_mass == pytest.approx(0.875)
    assert r.missing_mass == pytest.approx(0.125)
