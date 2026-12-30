"""Gate lowering and OpenQASM 2.0 generation (no simulation here; see test_equivalence.py)."""
import re

import numpy as np
import pytest

from compiler.lowering import LoweringError, equal_up_to_phase, lower_region, ops_matrix
from compiler.openqasm2_generator import CompileError, compile_to_openqasm2
from ir.passes import lower_ir
from fqc import terms as F
from fqc.prelude import PRELUDE
from reversible.engine import region_matrix
from ir import nodes as N
from tests.helpers import ir_from_source, load_ir


def level(t):
    return max(F.required_level(t), 2)


@pytest.mark.parametrize("name", sorted(PRELUDE))
def test_prelude_lowers_exactly_and_matches_matrix(name):
    t = PRELUDE[name]()
    lo = lower_region(t, level(t))
    n = len(F.qubit_shape(t.src))
    assert lo.exact and len(lo.ops) == 1
    assert equal_up_to_phase(region_matrix(t, level(t)), ops_matrix(lo.ops, n))


def test_expected_library_names():
    names = {n: lower_region(PRELUDE[n](), level(PRELUDE[n]())).ops[0].name for n in PRELUDE}
    assert names["H"] == "h" and names["CX"] == "cx" and names["CCX"] == "ccx" and names["Sdg"] == "sdg"
    assert names["V"] == "rx"


def test_reversed_cx_is_recognised_not_approximated():
    sw = F.SwapTimes(F.TWO, F.TWO)
    t = F.Comp(sw, F.Comp(F.CX(), sw))
    lo = lower_region(t, 2)
    assert lo.exact and [(o.name, o.qubits) for o in lo.ops] == [("cx", (1, 0))]


def test_composition_lowered_structurally():
    t = F.Comp(F.H(), F.X())
    lo = lower_region(t, 3)
    assert [o.name for o in lo.ops] == ["x", "h"] and lo.exact


# A controlled-V hidden behind an unevenly split direct sum: the structural exact lowering does not see it, so it still
# needs the numeric fallback.  (A plain ctrl(V) is exact: h ; cu1(pi/2) ; h.)
UNEVEN_CV = ("inv(dist[1,1,qubit]) @ inv(unit_times[qubit] + unit_times[qubit]) @ inv(assoc_plus[1,1,qubit]) @ "
             "(id[1] + (id[1] + V)) @ assoc_plus[1,1,qubit] @ (unit_times[qubit] + unit_times[qubit]) @ dist[1,1,qubit]")


def uneven_cv():
    """diag(1, 1, V) written as 1 + (1 + 2): not structurally a control, so it still needs the numeric fallback."""
    d = F.Dist(F.ONE, F.ONE, F.TWO)
    u = F.Plus(F.UnitTimes(F.TWO), F.UnitTimes(F.TWO))
    a = F.AssocPlus(F.ONE, F.ONE, F.TWO)
    middle = F.Plus(F.Id(F.ONE), F.Plus(F.Id(F.ONE), F.V()))
    return F.compose(F.Inv(d), F.Inv(u), F.Inv(a), middle, a, u, d)


def test_numeric_fallback_is_opt_in():
    with pytest.raises(LoweringError):
        lower_region(uneven_cv(), 2)


def test_controlled_v_is_exact():
    t = F.ctrl(F.Vterm())
    lo = lower_region(t, 2)
    assert lo.exact and [o.name for o in lo.ops] == ["h", "cu1", "h"]
    assert equal_up_to_phase(region_matrix(t, 2), ops_matrix(lo.ops, 2))


def test_controlled_gate_outside_library_uses_flagged_numeric_fallback():
    t = uneven_cv()
    lo = lower_region(t, 2, allow_numeric=True)
    assert not lo.exact and lo.max_error < 1e-12
    assert equal_up_to_phase(region_matrix(t, 2), ops_matrix(lo.ops, 2))


def test_unsupported_region_is_an_error_not_silently_approximated():
    with pytest.raises(LoweringError):
        lower_region(F.ctrl(F.CH()), 3)


def test_swap_times_general_wire_permutation():
    t = F.SwapTimes(F.TWO, F.Tensor(F.TWO, F.TWO))
    lo = lower_region(t, 2)
    assert equal_up_to_phase(region_matrix(t, 2), ops_matrix(lo.ops, 3))


# ---- generator ------------------------------------------------------------------------
def test_qasm_header_and_dephase_text():
    q = compile_to_openqasm2(load_ir("dephase"))
    assert q.text.startswith("OPENQASM 2.0;\ninclude \"qelib1.inc\";")
    body = [l for l in q.text.splitlines() if not l.startswith("//")]
    assert "h q[1];" in body and "measure q[1] -> m0[0];" in body and "if(m0==1) z q[0];" in body
    assert q.output_slots == [0] and q.exact


def test_only_if_register_equals_integer_conditions_are_emitted():
    q = compile_to_openqasm2(load_ir("nested_if"))
    for line in q.text.splitlines():
        if line.startswith("if"):
            assert re.match(r"if\(\w+==[01]\) ", line), line


def test_nested_conditions_use_flag_registers():
    q = compile_to_openqasm2(load_ir("nested_if"))
    assert any(n.startswith("f") for n, _ in q.cregs)


def test_while_unrolling_depth_and_cutoff_register():
    for m in (1, 3, 6):
        q = compile_to_openqasm2(load_ir("fair_coin_while"), depth=m)
        assert len(q.cutoff_regs) == 1 and q.depth == m
        assert len(re.findall(r"measure .* -> m\d+\[0\]", q.text)) == m
    assert compile_to_openqasm2(load_ir("exit_now"), depth=2).cutoff_regs  # cut-off is never dropped silently


def test_depth_must_be_positive():
    with pytest.raises(ValueError):
        lower_ir(load_ir("fair_coin_while"), 0)


def test_slot_reuse_keeps_qubit_count_small():
    q = compile_to_openqasm2(load_ir("fair_coin_while"), depth=8)
    assert q.n_slots <= 4


def test_for_is_unrolled_exactly():
    q = compile_to_openqasm2(load_ir("for_hadamard"))
    assert q.text.count("h q[0];") == 3


def test_reference_qubits_declared_separately():
    q = compile_to_openqasm2(load_ir("dephase"), n_reference=1)
    assert "qreg ref[1];" in q.text


def test_bit_parameter_is_compile_time_constant():
    ir = ir_from_source("proc f(b : bit, q : qubit) -> qubit { if b then { q := apply[X](q); } else { skip; } return q; }")
    with pytest.raises(CompileError):
        compile_to_openqasm2(ir)
    q1 = compile_to_openqasm2(ir, bit_args={"b": 1})
    q0 = compile_to_openqasm2(ir, bit_args={"b": 0})
    assert "x q[0];" in q1.text and "x q[0];" not in q0.text
    assert "if(" not in q1.text


def test_ccx_on_nested_tuple_is_in_the_library():
    ir = ir_from_source("proc f(a : qubit, b : qubit, c : qubit) -> qubit * (qubit * qubit) { (a, (b, c)) := apply[CCX]((a, (b, c))); return (a, (b, c)); }")
    assert "ccx q[0],q[1],q[2];" in compile_to_openqasm2(ir).text


def test_region_outside_gate_library_is_a_compile_error():
    ir = ir_from_source("proc f(a : qubit, b : qubit, c : qubit) -> qubit * (qubit * qubit) { (a, (b, c)) := apply[ctrl(CH)]((a, (b, c))); return (a, (b, c)); }")
    with pytest.raises(CompileError) as e:
        compile_to_openqasm2(ir)
    assert "synthesis strategy" in str(e.value)


def test_generator_does_not_import_qiskit():
    import compiler.openqasm2_generator as g, compiler.lowering as l
    for mod in (g, l):
        src = open(mod.__file__, encoding="utf-8").read()
        assert "import qiskit" not in src and "from qiskit" not in src


def test_numeric_fallback_is_allowed_by_default_flagged_in_the_text_and_refusable():
    ir = ir_from_source("proc f(a : qubit, b : qubit) -> qubit * qubit { (a, b) := apply[" + UNEVEN_CV + "]((a, b)); return (a, b); }")
    q = compile_to_openqasm2(ir)
    assert not q.exact and "NOTE: 1 FQC region(s) lowered with double-precision" in q.text
    with pytest.raises(CompileError):
        compile_to_openqasm2(ir, allow_numeric=False)


def test_default_depth_is_32():
    from reversible.translate import DEFAULT_DEPTH
    assert DEFAULT_DEPTH == 32
    assert compile_to_openqasm2(load_ir("fair_coin_while")).depth == 32
