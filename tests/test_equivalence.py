"""Semantic equivalence: reference interpreter vs. compiled OpenQASM 2.0 simulated by Qiskit Aer.

Syntactically valid OpenQASM is not evidence of correct compilation, so every case compares
distributions and conditional states statistically.  Negative controls show that the check has power."""
import dataclasses

import numpy as np
import pytest

from compiler.openqasm2_generator import compile_to_openqasm2
from interpreter import states
from interpreter.interpreter import Interpreter
from qiskit_integration.equivalence import compare
from qiskit_integration.simulator import simulate, write_qasm, circuit_from_file
from tests.helpers import load_ir, rand_ket

SHOTS = 20000
BELL = np.array([1, 0, 0, 1]) / np.sqrt(2)

CASES = [
    ("dephase", states.ket("+"), 0, 4),
    ("dephase", rand_ket(1, 1), 0, 4),
    ("dephase", BELL, 1, 4),
    ("bell", None, 0, 4),
    ("teleport", rand_ket(1, 2), 0, 4),
    ("teleport", BELL, 1, 4),
    ("for_hadamard", states.ket("0"), 0, 4),
    ("classical_result", states.ket("+"), 0, 4),
    ("nested_if", rand_ket(2, 3), 0, 4),
    ("nested_if", np.kron(states.ket("+"), states.ket("+")), 0, 4),
    ("swap_join", rand_ket(2, 4), 0, 4),
    ("fair_coin_while", None, 0, 1),
    ("fair_coin_while", None, 0, 3),
    ("fair_coin_while", None, 0, 8),
    ("rus_hadamard", states.ket("0"), 0, 5),
    ("rus_hadamard", rand_ket(1, 6), 0, 3),
    ("diverge", None, 0, 3),
    ("exit_now", None, 0, 3),
    ("loop_in_for", None, 0, 3),
]


@pytest.mark.parametrize("name,state,nref,depth", CASES, ids=[f"{c[0]}-m{c[3]}-{i}" for i, c in enumerate(CASES)])
def test_interpreter_and_compiled_circuit_agree(name, state, nref, depth):
    rep = compare(load_ir(name), state, nref, depth=depth, shots=SHOTS)
    assert rep.ok, rep.summary()


def test_cutoff_mass_matches_paper_closed_form():
    ir = load_ir("fair_coin_while")
    for m in (2, 4):
        rep = compare(ir, None, 0, depth=m, shots=SHOTS)
        assert abs(rep.compiled_cutoff - 2.0**-m) < 5 * (2.0**-m * (1 - 2.0**-m) / SHOTS) ** 0.5 + 1e-3


# ---- negative controls: the checker must be able to fail -------------------------------
def test_control_wrong_gate_is_detected():
    ir = load_ir("dephase")
    prog = compile_to_openqasm2(ir, n_reference=1)
    bad = dataclasses.replace(prog, text=prog.text.replace("z q[0];", "x q[0];"))
    rep = compare(ir, BELL, 1, depth=4, shots=SHOTS, prog=prog, compiled=simulate(bad, BELL, shots=SHOTS))
    assert not rep.ok


def test_control_wrong_unrolling_depth_is_detected():
    ir = load_ir("fair_coin_while")
    prog3 = compile_to_openqasm2(ir, depth=3)
    rep = compare(ir, None, 0, depth=6, shots=SHOTS, prog=prog3, compiled=simulate(prog3, None, shots=SHOTS))
    assert not rep.ok


def test_control_missing_feedforward_is_detected():
    ir = load_ir("teleport")
    psi = rand_ket(1, 9)
    prog = compile_to_openqasm2(ir)
    bad = dataclasses.replace(prog, text="\n".join(l for l in prog.text.splitlines() if not l.startswith("if(m0==1) z")))
    rep = compare(ir, psi, 0, depth=4, shots=SHOTS, prog=prog, compiled=simulate(bad, psi, shots=SHOTS))
    assert not rep.ok


def test_control_wrong_swap_routing_is_detected():
    ir = load_ir("swap_join")
    st = rand_ket(2, 11)
    prog = compile_to_openqasm2(ir)
    assert "cx q[1],q[0];" in prog.text  # the routing swap exists
    bad = dataclasses.replace(prog, text="\n".join(l for l in prog.text.splitlines() if "cx q[" not in l or l.startswith("//")))
    rep = compare(ir, st, 0, depth=4, shots=SHOTS, prog=prog, compiled=simulate(bad, st, shots=SHOTS))
    assert not rep.ok


# ---- file round trip ----------------------------------------------------------------------
def test_qasm_file_round_trip(tmp_path):
    prog = compile_to_openqasm2(load_ir("teleport"))
    path = write_qasm(prog, str(tmp_path / "teleport.qasm"))
    qc = circuit_from_file(path)
    assert qc.num_qubits == prog.n_slots and qc.num_clbits == len(prog.cregs)


def test_reference_run_is_used_with_capped_controller():
    r = Interpreter(load_ir("fair_coin_while"), max_iter=4).run()
    assert abs(r.loops[0].guard_cutoff_mass - 2.0**-4) < 1e-12


# A controlled-V hidden behind an unevenly split direct sum: the structural exact lowering does not see it, so it still
# needs the numeric fallback.  (A plain ctrl(V) is exact: h ; cu1(pi/2) ; h.)
UNEVEN_CV = ("inv(dist[1,1,qubit]) @ inv(unit_times[qubit] + unit_times[qubit]) @ inv(assoc_plus[1,1,qubit]) @ "
             "(id[1] + (id[1] + V)) @ assoc_plus[1,1,qubit] @ (unit_times[qubit] + unit_times[qubit]) @ dist[1,1,qubit]")


def test_numeric_fallback_regions_are_equivalent_to_the_exact_interpreter():
    from tests.helpers import ir_from_source

    ir = ir_from_source("proc f(a : qubit, b : qubit) -> qubit * qubit { (a, b) := apply[" + UNEVEN_CV + "]((a, b)); (b, a) := apply[ctrl(T @ H)]((b, a)); return (a, b); }")
    st = rand_ket(2, 21)
    prog = compile_to_openqasm2(ir, allow_numeric=True)
    assert not prog.exact
    rep = compare(ir, st, 0, depth=4, shots=SHOTS, prog=prog)
    assert rep.ok, rep.summary()
    assert rep.state_checks[0][1] < 0.05
