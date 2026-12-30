"""Shot-free differential tests: reference interpreter against (a) the compiled OpenQASM, loaded by Qiskit,
and (b) the simplified IR.  Includes the regression for the ancilla-allocation miscompilation of 93682a3."""
import numpy as np
import pytest

from compiler.openqasm2_generator import compile_to_openqasm2
from ir.passes import lower_ir
from interpreter.interpreter import Interpreter
from ir.optimize import simplify
from tests.exact_qasm import qasm_blocks
from tests.helpers import ir_from_source
from tests.random_programs import program

DEPTH = 3
# at 93682a3 the reset of the scratch qubit for `if b` in branch 1 destroyed a qubit that branch 0 had returned
CLOBBER = """
proc f(p : qubit, r : qubit) -> qubit * qubit {
    b := measure(p);
    if b then { h := new(); h := apply[H](h); m := measure(h);
        if m then { r := apply[X](r); } else { skip; }
        s := new(); s := apply[X](s);
    } else { s := new(); s := apply[X](s); }
    return (r, s);
}
"""


def state(seed, n=3):
    rng = np.random.default_rng(seed)
    psi = rng.normal(size=2**n) + 1j * rng.normal(size=2**n)
    return psi / np.linalg.norm(psi)


def reference(ir, psi):
    return Interpreter(lower_ir(ir, DEPTH)).run(state=psi, n_reference=1).blocks


def distance(a, b):
    return max((np.max(np.abs(a.get(k, 0) - b.get(k, 0))) for k in set(a) | set(b)), default=0.0)


def test_scratch_qubits_do_not_clobber_the_sibling_branch():
    ir = ir_from_source(CLOBBER)
    q = compile_to_openqasm2(ir, n_reference=1, depth=DEPTH)
    for seed in range(3):
        psi = state(seed)
        assert distance(reference(ir, psi), qasm_blocks(q, psi)) < 1e-9


@pytest.mark.parametrize("whiles", [False, True])
def test_compiled_qasm_matches_the_interpreter_on_random_programs(whiles):
    checked = 0
    for seed in range(250):
        ir = ir_from_source(program(seed, whiles))
        q = compile_to_openqasm2(ir, n_reference=1, depth=DEPTH)
        if q.n_slots > 6:
            continue
        psi = state(seed)
        assert distance(reference(ir, psi), qasm_blocks(q, psi)) < 1e-9, program(seed, whiles)
        checked += 1
    assert checked > 180


@pytest.mark.parametrize("whiles", [False, True])
def test_simplification_preserves_the_meaning_of_random_programs(whiles):
    rewrites = 0
    for seed in range(600):
        ir = ir_from_source(program(seed, whiles))
        new, log = simplify(ir)
        if not log:
            continue
        rewrites += len(log)
        psi = state(seed)
        ref = reference(ir, psi)
        assert distance(ref, reference(new, psi)) < 1e-9, (program(seed, whiles), log)
        q = compile_to_openqasm2(new, n_reference=1, depth=DEPTH)
        if q.n_slots <= 6:
            assert distance(ref, qasm_blocks(q, psi)) < 1e-9, (program(seed, whiles), log)
    assert rewrites > 30
