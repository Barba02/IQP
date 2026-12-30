"""Regression tests for the path  ISA -> IR -> OpenQASM 2.0 -> Qiskit loader -> Aer."""
import glob
import os
import subprocess
import sys

import numpy as np
import pytest
from qiskit import qasm2, transpile
from qiskit.quantum_info import Operator
from qiskit_aer import AerSimulator

from compiler import lowering as L
from compiler.gateset import GateOp, gates
from compiler.openqasm2_generator import CompileError, compile_to_openqasm2
from qiskit_integration.equivalence import compare
from qiskit_integration.simulator import circuit_from_file, load_circuit, simulate, write_qasm
from tests.helpers import ROOT, ex, ir_from_source, load_ir

EXAMPLES = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(ex("*")))
EMITTED = [(name, params, arity) for arity, table in gates(3).items() for name, params, _ in table if name != "swap"]
EMITTED += [("u1", ("0.3",), 1), ("u3", ("0.3", "1.1", "-2.0"), 1), ("cu3", ("0.3", "1.1", "-2.0"), 2)]


def run_cli(*args):
    return subprocess.run([sys.executable, "isa.py", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


@pytest.mark.parametrize("name, params, arity", EMITTED)
def test_qiskit_reads_each_emitted_gate_with_the_assumed_matrix(name, params, arity):
    text = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[%d];\n' % arity
    text += name + (f"({','.join(params)})" if params else "") + " " + ",".join(f"q[{i}]" for i in range(arity)) + ";\n"
    loaded = Operator(load_circuit(text).reverse_bits()).data  # reverse_bits: q[0] most significant, as here
    assumed = L.ops_matrix([GateOp(name, params, tuple(range(arity)))], arity)
    assert np.allclose(loaded, assumed, rtol=0, atol=1e-12)


@pytest.mark.parametrize("name", EXAMPLES)
def test_every_example_compiles_loads_and_runs(name, tmp_path):
    prog = compile_to_openqasm2(load_ir(name), depth=3)
    path = write_qasm(prog, str(tmp_path / "out.qasm"))
    from_text, from_file = load_circuit(prog.text), circuit_from_file(path)
    assert from_text.num_qubits == from_file.num_qubits == prog.n_slots
    assert from_text.count_ops() == from_file.count_ops()
    result = simulate(prog, shots=200, seed=1)
    assert sum(result.counts.values()) + result.cutoff_shots == 200


@pytest.mark.parametrize("name", ["teleport", "nested_if", "swap_join", "loop_in_for", "rus_hadamard"])
def test_compiled_circuit_is_equivalent_on_aer(name):
    ir = load_ir(name)
    report = compare(ir, None, 0, depth=4, shots=4000)
    assert report.ok, report.summary()


@pytest.mark.parametrize("body, params", [
    ("(a, (b, c)) := apply[ctrl(CZ)]((a, (b, c))); return (a, (b, c));", 3),
    ("(a, (b, c)) := apply[ctrl(SWAP)]((a, (b, c))); return (a, (b, c));", 3),
    ("(a, (b, c)) := apply[ctrl(ctrl(Y))]((a, (b, c))); return (a, (b, c));", 3),
    ("(a, b) := apply[inv(dist[1,1,qubit]) @ ((id[1] * H) + (id[1] * X)) @ dist[1,1,qubit]]((a, b)); return (a, b);", 2),
])
def test_newly_supported_controls_run_through_qiskit(body, params):
    names = "abc"[:params]
    signature = ", ".join(f"{n} : qubit" for n in names)
    ir = ir_from_source(f"proc f({signature}) -> {' * '.join(['qubit'] * params)} {{ {body} }}")
    for exact_only in (True, False):
        assert compile_to_openqasm2(ir, allow_numeric=not exact_only).exact
    rng = np.random.default_rng(3)
    psi = rng.normal(size=2**params) + 1j * rng.normal(size=2**params)
    report = compare(ir, psi / np.linalg.norm(psi), 0, shots=64)
    assert report.ok, report.summary()


def test_repository_ghz_qasm_still_loads_and_runs():
    circuit = qasm2.load(os.path.join(ROOT, "examples", "parametric", "ghz.qasm"))
    sim = AerSimulator()
    counts = sim.run(transpile(circuit, sim), shots=500, seed_simulator=1).result().get_counts()
    assert sum(counts.values()) == 500
    assert all(len(set(key.replace(" ", ""))) == 1 for key in counts)  # only 00...0 and 11...1


def test_size_parameterised_program_through_the_cli(tmp_path):
    out = tmp_path / "ghz.qasm"
    r = run_cli("compile", "examples/parametric/ghz.isa", "--arg", "n=4", "-o", str(out))
    assert r.returncode == 0, r.stderr
    assert circuit_from_file(str(out)).num_qubits >= 4


@pytest.mark.parametrize("flags", [[], ["--exact-only"], ["--simplify"]])
def test_cli_compile_and_simulate(flags, tmp_path):
    out = tmp_path / "x.qasm"
    r = run_cli("compile", "examples/teleport.isa", "-o", str(out), *flags)
    assert r.returncode == 0, r.stderr
    assert circuit_from_file(str(out)).num_qubits == 3
    r = run_cli("simulate", "examples/teleport.isa", "--state", "+", "--shots", "2000", *flags)
    assert r.returncode == 0 and "equivalent: True" in r.stdout, r.stdout + r.stderr


# controlled-V behind an unevenly split direct sum: only the numeric fallback lowers this spelling
UNEVEN_CV = ("inv(dist[1,1,qubit]) @ inv(unit_times[qubit] + unit_times[qubit]) @ inv(assoc_plus[1,1,qubit]) @ "
             "(id[1] + (id[1] + V)) @ assoc_plus[1,1,qubit] @ (unit_times[qubit] + unit_times[qubit]) @ dist[1,1,qubit]")


def test_refused_region_produces_no_qasm():
    ir = ir_from_source("proc f(a : qubit, b : qubit) -> qubit * qubit { (a, b) := apply[" + UNEVEN_CV + "]((a, b)); return (a, b); }")
    with pytest.raises(CompileError):
        compile_to_openqasm2(ir, allow_numeric=False)
    assert not compile_to_openqasm2(ir, allow_numeric=True).exact
