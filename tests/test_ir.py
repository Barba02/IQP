"""IR: builder, SSA discipline, for/while unrolling, constant folding."""
import re

from interpreter.interpreter import Interpreter
from interpreter import states
from ir import nodes as N
from ir.passes import fold_constants, unroll_for, unroll_while
from tests.helpers import load_ir, ir_from_source
import numpy as np


def binders(t, acc):
    if isinstance(t, N.Let):
        acc += N.pat_vars(t.pat)
        binders(t.rhs, acc)
        binders(t.body, acc)
    elif isinstance(t, N.Case):
        acc += [t.zero_var, t.one_var]
        binders(t.zero, acc)
        binders(t.one, acc)
    elif isinstance(t, N.For):
        acc.append(t.var)
        binders(t.body, acc)
    elif isinstance(t, N.While):
        acc += [t.var, t.cont_var, t.exit_var]
        for c in (t.predicate, t.cont, t.exit):
            binders(c, acc)
    return acc


def mapp(ir, fn):
    return N.IRProgram([N.IRProc(p.name, p.params, p.ret, fn(p.body)) for p in ir.procs], ir.entry)


def test_ir_is_a_term_language_with_explicit_nodes():
    ir = load_ir("dephase")
    text = N.show_program(ir)
    for kw in ("new", "unitary", "measure", "case"):
        assert kw in text
    assert "OPENQASM" not in text and "qiskit" not in text.lower()


def test_if_becomes_case_with_join():
    body = load_ir("dephase").entry_proc().body
    cases = []
    t = body
    while isinstance(t, N.Let):
        if isinstance(t.rhs, N.Case):
            cases.append(t.rhs)
        t = t.body
    assert len(cases) == 1


def test_ssa_names_unique_after_unrolling():
    for name in ("for_hadamard", "fair_coin_while", "rus_hadamard", "loop_in_for"):
        ir = load_ir(name)
        lowered = mapp(ir, lambda t: fold_constants(unroll_while(unroll_for(t), 4)))
        names = binders(lowered.entry_proc().body, [])
        assert len(names) == len(set(names)), name


def test_unroll_for_has_no_for_and_is_equivalent():
    ir = load_ir("for_hadamard")
    un = mapp(ir, unroll_for)
    assert "for[" not in N.show_program(un)
    for ket in ("0", "1", "+"):
        a = Interpreter(ir).run(state=states.dm(states.ket(ket))).unconditional_state()
        b = Interpreter(un).run(state=states.dm(states.ket(ket))).unconditional_state()
        assert np.allclose(a, b)


def test_unroll_while_denotes_approximant():
    ir = load_ir("fair_coin_while")
    for m in (1, 2, 5):
        a = Interpreter(ir, max_iter=m).run()
        un = Interpreter(mapp(ir, lambda t: unroll_while(t, m))).run()
        assert abs(a.total_mass - un.total_mass) < 1e-12
        assert abs(a.loops[0].guard_cutoff_mass - sum(un.bottom_mass.values())) < 1e-12
        assert abs(un.total_mass - (1 - 2.0**-m)) < 1e-12


def test_unrolled_while_has_no_while():
    un = mapp(load_ir("fair_coin_while"), lambda t: unroll_while(t, 3))
    text = N.show_program(un)
    assert "while x" not in text and "while p" not in text and "bottom" in text.lower()


def test_fold_constants_removes_constant_case():
    ir = ir_from_source("proc f() -> bit { if 1 then { x := 1; } else { x := 0; } return x; }")
    folded = mapp(ir, fold_constants)
    assert "case" not in N.show_program(folded).lower()
