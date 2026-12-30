"""Gate classification and controlled lowering.

Regressions for two miscompilations at commit 93682a3, where NumPy's default rtol=1e-5 let a region with a
phase e^(2 pi i / 2^20) (about 6e-6 rad) pass as a library gate, and tests for the exact controlled lowering.
"""
import random
import subprocess
import sys

import numpy as np
import pytest

from compiler import lowering as L
from compiler.gateset import gates, ops_exact
from compiler.openqasm2_generator import CompileError, compile_to_openqasm2
from fqc import exact as E
from fqc import terms as F
from tests.helpers import ROOT, ir_from_source

Q2 = "qubit * qubit"

SMALL_PHASE_1Q = """
proc f(q : qubit) -> qubit { q := apply[id[1] + (phase(1,1) @ phase(1,20))](q); return q; }
"""
SMALL_PHASE_MUX = """
proc f(q : qubit, r : qubit) -> qubit * qubit {
    (q, r) := apply[inv(dist[1,1,qubit]) @ ((id[1] * (id[1] + phase(1,20))) + (id[1] * V)) @ dist[1,1,qubit]]((q, r));
    return (q, r);
}
"""


# controlled-V behind an unevenly split direct sum: not recognised structurally, so only the numeric fallback lowers it
UNEVEN_CV = """
proc f(a : qubit, b : qubit) -> qubit * qubit {
    (a, b) := apply[inv(dist[1,1,qubit]) @ inv(unit_times[qubit] + unit_times[qubit]) @ inv(assoc_plus[1,1,qubit])
        @ (id[1] + (id[1] + V)) @ assoc_plus[1,1,qubit] @ (unit_times[qubit] + unit_times[qubit])
        @ dist[1,1,qubit]]((a, b));
    return (a, b);
}
"""


def compile_src(src, **kw):
    return compile_to_openqasm2(ir_from_source(src), **kw)


def body(qasm):
    return [ln for ln in qasm.splitlines() if ln and not ln.startswith(("//", "OPENQASM", "include", "qreg", "creg"))]


def test_float_comparison_has_no_relative_tolerance():
    a = np.diag([1, -1]).astype(complex)
    b = np.diag([1, -np.exp(2j * np.pi / 2**20)])
    assert np.allclose(a, b, atol=1e-14)  # why the default rtol was a bug
    assert not L.equal_up_to_phase(a, b)


def test_small_phase_is_not_classified_as_z():
    out = compile_src(SMALL_PHASE_1Q, allow_numeric=False)
    assert out.exact
    assert body(out.text) == ["u1(-524287*pi/524288) q[0];"]  # -e^(2 pi i / 2^20), written symbolically


@pytest.mark.parametrize("allow_numeric", [True, False])
def test_small_phase_in_a_multiplexor_is_not_dropped(allow_numeric):
    out = compile_src(SMALL_PHASE_MUX, allow_numeric=allow_numeric)
    assert out.exact and "cu1(pi/524288) q[0],q[1];" in body(out.text)
    check(mux(F.Plus(F.Id(F.ONE), F.Phase(1, 20)), F.V(), F.TWO), 20)


@pytest.mark.parametrize("source, code", [(SMALL_PHASE_1Q, 0), (SMALL_PHASE_MUX, 0), (UNEVEN_CV, 3)])
def test_exact_only_exit_code(tmp_path, source, code):
    path = tmp_path / "p.isa"
    path.write_text(source)
    r = subprocess.run([sys.executable, "isa.py", "compile", str(path), "--exact-only"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == code and ("OPENQASM" in r.stdout) == (code == 0), r.stderr


@pytest.mark.parametrize("term, lines", [
    (F.ctrl(F.V()), [("h", ()), ("cu1", ("pi/2",)), ("h", ())]),
    (F.ctrl(F.Vdg()), [("h", ()), ("cu1", ("-pi/2",)), ("h", ())]),
    (F.ctrl(F.Plus(F.Id(F.ONE), F.Phase(1, 5))), [("cu1", ("pi/16",))]),
    (F.ctrl(F.Plus(F.Id(F.ONE), F.Phase(-3, 5))), [("cu1", ("-3*pi/16",))]),
    (F.Plus(F.Id(F.ONE), F.Phase(1, 5)), [("u1", ("pi/16",))]),
    (F.Plus(F.Id(F.ONE), F.Phase(1, 3)), [("t", ())]),
])
def test_controlled_v_and_fine_phases_are_exact(term, lines):
    low = check(term, 5)
    assert low.exact and [(op.name, op.params) for op in low.ops] == lines


def test_gate_table_agrees_with_the_float_library():
    from fqc.ring import m_to_numpy

    for arity, table in gates(3).items():
        for (name, params, exact), (fname, fparams, flt) in zip(table, L.LIBRARY[arity]):
            assert (name, params) == (fname, fparams)
            assert L.equal_up_to_phase(m_to_numpy(exact), flt, 1e-15), name


def check(term, level=3, allow_numeric=False):
    low = L.lower_region(term, level, allow_numeric)
    n = len(F.qubit_shape(term.src))
    if low.exact:
        k = max(level, 3)
        assert E.equal_up_to_phase(ops_exact(low.ops, n, k), E.lift(term.matrix(level), k)), F.show_term(term)
    else:
        assert L.equal_up_to_phase(L.ops_matrix(low.ops, n), F.unitary(term, level), 1e-9), F.show_term(term)
    return low


def mux(a, b, rest):
    d = F.Dist(F.ONE, F.ONE, rest)
    one = F.Id(F.ONE)
    return F.compose(F.Inv(d), F.Plus(F.Times(one, a), F.Times(one, b)), d)


@pytest.mark.parametrize("term, gate_names", [
    (F.ctrl(F.CZ()), ["h", "ccx", "h"]),  # doubly controlled Z
    (F.ctrl(F.CY()), ["sdg", "ccx", "s"]),
    (F.ctrl(F.SWAP()), ["cx", "ccx", "cx"]),  # Fredkin
    (mux(F.H(), F.X(), F.TWO), ["x", "ch", "x", "cx"]),
    (mux(F.S(), F.Id(F.TWO), F.TWO), ["x", "cu1", "x"]),
    (F.ctrl(F.Comp(F.T(), F.S())), ["cu1", "cu1"]),
])
def test_controlled_regions_lower_exactly(term, gate_names):
    low = check(term)
    assert low.exact and [op.name for op in low.ops] == gate_names


@pytest.mark.parametrize("term", [F.ctrl(F.CH()), F.ctrl(F.ctrl(F.V()))])
def test_controls_outside_the_table_are_refused(term):
    with pytest.raises(L.LoweringError, match="synthesis strategy"):
        L.lower_region(term, 3)


def test_times_with_a_sum_typed_factor():
    # (qubit + qubit) is not a tensor of qubits, but has dimension 4 and may appear inside a qubit region
    unit = F.UnitTimes(F.TWO)
    split = F.Comp(F.Plus(unit, unit), F.Dist(F.ONE, F.ONE, F.TWO))  # qubit * qubit <-> qubit + qubit
    wrap = F.Times(split, F.Id(F.TWO))
    low = check(F.compose(F.Inv(wrap), F.Times(F.Plus(F.X(), F.H()), F.T()), wrap))
    assert low.exact


# -- random terms ----------------------------------------------------------------------------------
ONE_QUBIT = [F.X, F.Y, F.Z, F.H, F.S, F.Sdg, F.T, F.Tdg, F.V, F.Vdg,
             lambda: F.Id(F.TWO), lambda: F.scalar(1, 3, F.TWO), lambda: F.Plus(F.Id(F.ONE), F.Phase(1, 3)),
             lambda: F.Plus(F.Id(F.ONE), F.Phase(3, 5)), lambda: F.Plus(F.Phase(1, 5), F.Id(F.ONE))]


def random_term(rng, n, depth):
    typ = F.qubits_type(n)
    if n == 1:
        atom = rng.choice(ONE_QUBIT)()
    else:
        atom = rng.choice([F.Id(typ), F.scalar(rng.randrange(8), 3, typ)])
    if depth == 0:
        if n == 2:
            return rng.choice([F.CX, F.CY, F.CZ, F.CH, F.SWAP])()
        if n == 3:
            return F.Times(random_term(rng, 1, 0), random_term(rng, 2, 0))
        return atom
    kind = rng.choice(["comp", "comp", "inv", "atom"] + (["times", "ctrl", "ctrl", "mux"] if n > 1 else []))
    if kind == "comp":
        return F.Comp(random_term(rng, n, depth - 1), random_term(rng, n, depth - 1))
    if kind == "inv":
        return F.Inv(random_term(rng, n, depth - 1))
    if kind == "times":
        a = rng.randrange(1, n)
        t = F.Times(random_term(rng, a, depth - 1), random_term(rng, n - a, depth - 1))
        if t.src == typ:
            return t
        assoc = F.AssocTimes(F.TWO, F.TWO, F.TWO)  # (q * q) * q <-> q * (q * q)
        return F.compose(assoc, t, F.Inv(assoc))
    if kind == "ctrl":
        return F.ctrl(random_term(rng, n - 1, depth - 1))
    if kind == "mux":
        return mux(random_term(rng, n - 1, depth - 1), random_term(rng, n - 1, depth - 1), F.qubits_type(n - 1))
    return atom


@pytest.mark.parametrize("allow_numeric", [False, True])
def test_random_terms_are_lowered_faithfully_or_refused(allow_numeric):
    rng = random.Random(7)
    lowered = 0
    for _ in range(600):
        term = random_term(rng, rng.choice([1, 2, 2, 3]), rng.randrange(3))
        try:
            check(term, 5, allow_numeric)
            lowered += 1
        except L.LoweringError:
            pass
    assert lowered > 300
