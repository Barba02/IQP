"""The literal reversible form in OpenQASM 2.0 (`--deferred`): quantum controls, every measurement at the end."""
import glob
import os

import numpy as np
import pytest

from compiler.openqasm2_generator import compile_to_openqasm2
from qiskit_integration.equivalence import compare
from tests.exact_qasm import qasm_blocks
from tests.helpers import ex, ir_from_source, load_ir
from tests.random_programs import program
from tests.test_differential import CLOBBER, DEPTH, distance, reference, state
from tests.test_qasm_pipeline import UNEVEN_CV, run_cli

EXAMPLES = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(ex("*")))
BOTH_MEASURE = """
proc f(p : qubit, r : qubit) -> bit {
    b := measure(p);
    if b then { r := apply[H](r); c := measure(r); } else { r := apply[X](r); c := measure(r); }
    return c;
}
"""
V_AND_FINE_PHASE = """
proc f(p : qubit, r : qubit) -> qubit * qubit {
    p := apply[H](p);
    r := apply[H](r);
    (p, r) := apply[ctrl(V)]((p, r));
    (p, r) := apply[ctrl(id[1] + phase(1,5))]((p, r));
    r := apply[H](r);
    s := new(); s := apply[H](s); b := measure(s);
    if b then { (p, r) := apply[ctrl(V)]((p, r)); } else { r := apply[id[1] + phase(3,4)](r); }
    return (p, r);
}
"""


def statements(text):
    return [ln for ln in text.splitlines() if ln and not ln.startswith(("//", "OPENQASM", "include", "qreg", "creg"))]


def assert_deferred_shape(text):
    body = statements(text)
    assert not any(ln.startswith(("if(", "reset")) for ln in body)
    first = next((i for i, ln in enumerate(body) if ln.startswith("measure")), len(body))
    assert all(ln.startswith("measure") for ln in body[first:])


def assert_matches_interpreter(src, deferred, n_params=2):
    ir = ir_from_source(src)
    q = compile_to_openqasm2(ir, n_reference=1, depth=DEPTH, deferred=deferred)
    for seed in range(3):
        psi = state(seed, n_params + 1)
        assert distance(reference(ir, psi), qasm_blocks(q, psi)) < 1e-9, q.text
    return q


@pytest.mark.parametrize("deferred", [False, True])
@pytest.mark.parametrize("src", [BOTH_MEASURE, CLOBBER, V_AND_FINE_PHASE], ids=["both_measure", "clobber", "v_and_phase"])
def test_both_modes_match_the_interpreter(src, deferred):
    q = assert_matches_interpreter(src, deferred)
    assert q.exact
    if deferred:
        assert_deferred_shape(q.text)


def test_a_qubit_measured_in_both_branches_uses_one_register():
    q = compile_to_openqasm2(ir_from_source(BOTH_MEASURE))
    lines = [ln for ln in statements(q.text) if "measure" in ln and ln.startswith("if(")]
    assert len(lines) == 2 and len({ln.split("-> ")[1] for ln in lines}) == 1
    assert q.output_bits == [("reg", lines[0].split("-> ")[1].split("[")[0])]


@pytest.mark.parametrize("name", EXAMPLES)
def test_every_example_has_the_deferred_shape(name):
    assert_deferred_shape(compile_to_openqasm2(load_ir(name), depth=3, deferred=True).text)


@pytest.mark.parametrize("name", ["teleport", "nested_if", "swap_join", "loop_in_for", "rus_hadamard"])
def test_deferred_circuit_is_equivalent_on_aer(name):
    ir = load_ir(name)
    prog = compile_to_openqasm2(ir, depth=4, deferred=True)
    report = compare(ir, None, 0, depth=4, shots=4000, prog=prog)
    assert report.ok, report.summary()


@pytest.mark.parametrize("whiles", [False, True])
def test_deferred_qasm_matches_the_interpreter_on_random_programs(whiles):
    checked = 0
    for seed in range(200):
        ir = ir_from_source(program(seed, whiles))
        q = compile_to_openqasm2(ir, n_reference=1, depth=DEPTH, deferred=True)
        assert_deferred_shape(q.text)
        if q.n_slots > 7:
            continue
        psi = state(seed)
        assert distance(reference(ir, psi), qasm_blocks(q, psi)) < 1e-9, program(seed, whiles)
        checked += 1
    assert checked > 100


def test_command_line_flag():
    r = run_cli("compile", ex("teleport"), "--deferred")
    assert r.returncode == 0, r.stderr
    assert_deferred_shape(r.stdout)
    r = run_cli("simulate", ex("teleport"), "--deferred", "--state", "+", "--shots", "2000")
    assert r.returncode == 0 and "equivalent: True" in r.stdout, r.stdout + r.stderr


ONE = ["H", "Y", "Z", "S", "inv(S)", "T", "inv(T)", "V", "inv(V)", "H @ T", "H @ T @ H", "id[1] + phase(1,6)"]
TWO = ["CX", "CY", "CZ", "CH", "SWAP", "ctrl(S)", "ctrl(inv(T))", "ctrl(V)", "ctrl(inv(V))", "ctrl(H @ T)",
       "ctrl(id[1] + phase(3,5))", "ctrl(Y)"]
TWO.append(UNEVEN_CV)  # the numeric fallback (cu3, u1) under conditions
THREE = ["ctrl(CX)", "ctrl(CY)", "ctrl(CZ)", "ctrl(SWAP)"]


def conditioned(term, width):
    """term on the last `width` qubits, under `x = 1` and again under `x = 0 and y = 0`."""
    names = ["a", "b", "c"]
    pat = {1: "a", 2: "(a, b)", 3: "(a, (b, c))"}[width]
    use = f"{pat} := apply[{term}]({pat});"
    return ("proc f(s : qubit, t : qubit, a : qubit, b : qubit, c : qubit) -> (qubit * qubit) * qubit { "
            f"x := measure(s); y := measure(t); "
            f"if x then {{ {use} }} else {{ if y then {{ skip; }} else {{ {use} }} }} "
            f"return (({names[0]}, {names[1]}), {names[2]}); }}")


@pytest.mark.parametrize("term, width", [(t, 1) for t in ONE] + [(t, 2) for t in TWO] + [(t, 3) for t in THREE])
def test_every_gate_under_measured_conditions(term, width):
    ir = ir_from_source(conditioned(term, width))
    psi = state(5, 6)  # five parameters and one reference qubit
    want = reference(ir, psi)
    for deferred in (False, True):
        q = compile_to_openqasm2(ir, n_reference=1, depth=DEPTH, deferred=deferred)
        assert distance(want, qasm_blocks(q, psi)) < 1e-9, (deferred, q.text)


def test_simulating_a_circuit_too_wide_for_aer_is_reported_cleanly():
    r = run_cli("simulate", ex("fair_coin_while"), "--deferred")
    assert r.returncode == 3 and "too many for Aer" in r.stderr and "Traceback" not in r.stderr, r.stderr
