import subprocess
import sys

import pytest

from compiler.openqasm2_generator import compile_to_openqasm2
from ir.optimize import simplify
from tests.helpers import ROOT, ir_from_source


def one_qubit(body):
    return ir_from_source("proc f(q : qubit) -> qubit { " + body + " return q; }")


def two_qubits(body):
    return ir_from_source("proc f(a : qubit, b : qubit) -> qubit * qubit { " + body + " return (a, b); }")


def gates_of(ir):
    q = compile_to_openqasm2(ir)
    return [ln.split()[0] for ln in q.text.splitlines() if "q[" in ln and not ln.startswith(("//", "qreg"))]


@pytest.mark.parametrize("body, expected", [
    ("q := apply[H](q); q := apply[H](q);", []),
    ("q := apply[H](q); q := apply[H](q); q := apply[H](q);", ["h"]),
    ("q := apply[V](q); q := apply[V](q);", ["x"]),
    ("q := apply[S](q); q := apply[Sdg](q);", []),
    ("q := apply[T](q); q := apply[T](q);", ["s"]),
    ("q := apply[H](q); q := apply[X](q); q := apply[X](q); q := apply[H](q);", []),
])
def test_one_qubit_runs(body, expected):
    assert gates_of(simplify(one_qubit(body))[0]) == expected


def test_default_compilation_is_not_changed():
    assert gates_of(one_qubit("q := apply[H](q); q := apply[H](q);")) == ["h", "h"]


def test_runs_skip_over_operations_on_other_wires():
    ir = two_qubits("a := apply[H](a); b := apply[X](b); c := measure(b); b := new(); a := apply[H](a);")
    assert gates_of(simplify(ir)[0]) == ["x", "measure", "reset"]


def test_two_qubit_involution_and_wire_order():
    assert gates_of(simplify(two_qubits("(a, b) := apply[CX]((a, b)); (a, b) := apply[CX]((a, b));"))[0]) == []
    # CX with the wires exchanged is a different gate: nothing may be cancelled
    crossed = two_qubits("(a, b) := apply[CX]((a, b)); (b, a) := apply[CX]((b, a));")
    assert gates_of(simplify(crossed)[0]) == ["cx", "cx"]


def test_no_rewrite_across_measurement():
    ir = one_qubit("q := apply[H](q); b := measure(q); q := new(); q := apply[H](q);")
    assert simplify(ir)[1] == []


def test_small_phase_is_not_cancelled():
    near_z = "q := apply[id[1] + (phase(1,1) @ phase(1,20))](q); q := apply[Z](q);"
    new, log = simplify(one_qubit(near_z))
    assert log == []
    exact_z = "q := apply[id[1] + phase(1,1)](q); q := apply[Z](q);"
    assert gates_of(simplify(one_qubit(exact_z))[0]) == []


def test_cli_flag(tmp_path):
    f = tmp_path / "hh.isa"
    f.write_text("proc f(q : qubit) -> qubit { q := apply[H](q); q := apply[H](q); return q; }")
    r = subprocess.run([sys.executable, "isa.py", "compile", str(f), "--simplify"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "h q[0]" not in r.stdout and "identity up to a global phase" in r.stderr
