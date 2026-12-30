import numpy as np
from tests.helpers import error_codes, ir_from_source, rand_ket, load_ir
from interpreter.interpreter import Interpreter
from qiskit_integration.equivalence import compare


def test_cloning_is_rejected():
    assert "linearity" in error_codes("proc f(q : qubit) -> (qubit * qubit) { return (q, q); }")


def test_x_flips_zero():
    ir = ir_from_source("proc f() -> bit { q := new(); q := apply[X](q); b := measure(q); return b; }")
    r = Interpreter(ir).run()
    assert abs(r.distribution()[(1,)] - 1.0) < 1e-12


def test_hh_is_identity():
    ir = ir_from_source("proc f(q : qubit) -> qubit { q := apply[H](q); q := apply[H](q); return q; }")
    psi = rand_ket(1, seed=3)
    r = Interpreter(ir).run(state=psi)
    assert np.allclose(r.unconditional_state(), np.outer(psi, psi.conj()), atol=1e-12)


def test_cx_pair_matches_aer():
    ir = ir_from_source("proc f(a : qubit, b : qubit) -> qubit * qubit { (a, b) := apply[CX]((a, b)); return (a, b); }")
    rep = compare(ir, rand_ket(2, seed=5), 0, depth=4, shots=20000)
    assert rep.ok, rep.summary()


def test_fair_coin_mass():
    ir = load_ir("fair_coin_while")
    for m in (1, 2, 3, 6):
        assert abs(Interpreter(ir, max_iter=m).run().total_mass - (1 - 2**-m)) < 1e-12
