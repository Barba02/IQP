"""The reversible backend is the one definition of execution: the interpreter and the compiler are both
built on its steps.  These tests pin that structure down and check the engine step by step."""
import ast
import dataclasses
import glob
import os

import numpy as np
import pytest

from compiler.openqasm2_generator import compile_to_openqasm2
from interpreter.interpreter import Interpreter
from ir.passes import lower_ir
from reversible import translate as R
from reversible.engine import Engine, execute
from tests.helpers import ROOT, ex, ir_from_source, load_ir
from tests.random_programs import program

EXAMPLES = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(ex("*")))


def plain(op):
    """A step with its paths written out, so that steps of different plans can be compared."""
    def value(v):
        if isinstance(v, R.Path):
            return tuple(v)
        if isinstance(v, tuple):
            return tuple(value(x) for x in v)
        return v
    return (type(op).__name__,) + tuple(value(getattr(op, f.name)) for f in dataclasses.fields(op))


def random_state(n, seed=3):
    rng = np.random.default_rng(seed)
    psi = rng.normal(size=2**n) + 1j * rng.normal(size=2**n)
    return psi / np.linalg.norm(psi)


def distance(a, b):
    return max((np.max(np.abs(a.get(k, 0) - b.get(k, 0))) for k in set(a) | set(b)), default=0.0)


# ------------------------------------------------------------------ layering
def imports(package):
    found = set()
    for path in glob.glob(os.path.join(ROOT, package, "*.py")):
        for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                found.update(a.name.split(".")[0] for a in node.names)
    return found


def test_the_reversible_backend_depends_on_no_other_backend():
    assert not imports("reversible") & {"interpreter", "compiler", "qiskit_integration", "qiskit"}
    assert not imports("ir") & {"reversible", "interpreter", "compiler"}


def test_interpreter_and_compiler_are_built_on_the_reversible_backend_only():
    assert "reversible" in imports("interpreter") and "reversible" in imports("compiler")
    assert "compiler" not in imports("interpreter")
    assert "interpreter" not in imports("compiler")


def test_the_interpreter_has_no_execution_rules_of_its_own():
    source = open(os.path.join(ROOT, "interpreter", "interpreter.py"), encoding="utf-8").read()
    names = {n.id for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Attribute)}
    assert not names & {"tensordot", "kron", "moveaxis", "Unitary", "Case", "While", "For", "Let"}


# ------------------------------------------------------------------ one unfolding
@pytest.mark.parametrize("name", EXAMPLES)
@pytest.mark.parametrize("depth", [1, 2, 5])
def test_unfolding_step_by_step_equals_the_unrolling_pass(name, depth):
    """The translation unfolds loops itself; on IR that the pass has already unrolled it must produce the
    same steps, on the same wires, in the same order."""
    ir = load_ir(name)
    a, b = R.plan(ir, depth), R.plan(lower_ir(ir, depth), depth)
    assert [plain(op) for op in a.ops] == [plain(op) for op in b.ops]
    assert (a.n_wires, a.inputs, a.result, a.cut_flags) == (b.n_wires, b.inputs, b.result, b.cut_flags)


@pytest.mark.parametrize("seed", range(40))
def test_unfolding_equals_the_unrolling_pass_on_random_programs(seed):
    ir = ir_from_source(program(seed, whiles=True))
    a, b = R.plan(ir, 3), R.plan(lower_ir(ir, 3), 3)
    assert [plain(op) for op in a.ops] == [plain(op) for op in b.ops]


def test_depth_must_be_positive():
    with pytest.raises(ValueError):
        R.plan(load_ir("fair_coin_while"), 0)


# ------------------------------------------------------------------ one execution
def run_plan(ir, depth, psi, n_in):
    steps = R.plan(ir, depth)
    engine = execute(steps, np.outer(psi, psi.conj()), [-1])
    return engine.blocks(steps.result, [-1]), sum(engine.cut_mass.values())


@pytest.mark.parametrize("name", EXAMPLES)
@pytest.mark.parametrize("depth", [1, 3, 6])
def test_interpreter_at_depth_m_executes_the_plan_the_compiler_prints(name, depth):
    """Interpreter(max_iter=m) and the engine on the finished depth-m plan: same blocks, same cut mass."""
    ir = load_ir(name)
    n_in = compile_to_openqasm2(ir, depth=depth).n_param_qubits
    psi = random_state(n_in + 1)
    blocks, cut = run_plan(ir, depth, psi, n_in)
    res = Interpreter(ir, max_iter=depth).run(state=psi, n_reference=1)
    assert distance(blocks, res.blocks) < 1e-12
    assert abs(cut - res.cutoff_mass) < 1e-12
    assert abs(res.total_mass + res.cutoff_mass + res.dropped_mass - 1) < 1e-12


@pytest.mark.parametrize("seed", range(60))
def test_interpreter_executes_the_compiled_plan_on_random_programs(seed):
    ir = ir_from_source(program(seed, whiles=seed % 2 == 0))
    psi = random_state(3, seed)
    blocks, cut = run_plan(ir, 3, psi, 2)
    res = Interpreter(ir, max_iter=3).run(state=psi, n_reference=1)
    assert distance(blocks, res.blocks) < 1e-12 and abs(cut - res.cutoff_mass) < 1e-12


def test_the_interpreter_reports_the_loops_of_the_plan():
    ir = load_ir("loop_in_for")
    res = Interpreter(ir, max_iter=3).run()
    steps = R.plan(ir, 3)
    assert [L.loop_id for L in res.loops] == [L.loop_id for L in steps.loops]
    assert [L.iterations for L in res.loops] == [L.evaluations for L in steps.loops] == [3, 3]


# ------------------------------------------------------------------ paths
def test_paths_behave_like_tuples_of_conditions():
    root = R.Path()
    p = root + ((4, 1), (7, 0))
    assert not root and len(root) == 0 and tuple(root) == ()
    assert tuple(p) == ((4, 1), (7, 0)) and len(p) == 2 and p[-1] == (7, 0) and dict(p) == {4: 1, 7: 0}
    assert p[:-1] is root.extend(4, 1)  # shared nodes: equal paths are the same object
    assert p is root.extend(4, 1).extend(7, 0) and p.sibling() is root + ((4, 1), (7, 1))
    assert {p: "x"}[root + ((4, 1), (7, 0))] == "x"


# ------------------------------------------------------------------ engine, step by step
PLUS = np.full((2, 2), 0.5, dtype=complex)


def test_measure_splits_and_a_condition_selects():
    root = R.Path()
    e = Engine(PLUS, [0], root)
    e.step(R.Measure(0, root))
    assert sorted(b.records[0] for b in e.branches) == [0, 1]
    assert e.mass(root) == pytest.approx(1) and e.mass(root.extend(0, 1)) == pytest.approx(0.5)
    e.step(R.New(1, root.extend(0, 1)))
    assert sorted(len(b.wires) for b in e.branches) == [0, 1]


def test_cut_removes_the_branch_and_reports_its_mass():
    root = R.Path()
    e = Engine(PLUS, [0], root)
    e.step(R.Measure(0, root))
    e.step(R.Cut(5, root.extend(0, 1), loop_id=9))
    assert e.cut_mass == {5: pytest.approx(0.5)} and len(e.branches) == 1 and e.mass(root) == pytest.approx(0.5)


def test_record_copies_the_bit_of_the_branch_that_ran():
    root = R.Path()
    e = Engine(PLUS, [0], root)
    e.step(R.Measure(0, root))
    p0, p1 = root.extend(0, 0), root.extend(0, 1)
    e.step(R.Record(3, ((R.C(const=1), p0), (R.C(const=0), p1)), root))  # the negation of record 0
    assert all(b.records[3] == 1 - b.records[0] for b in e.branches)
    assert set(e.blocks(R.C(wire=3), [])) == {(0,), (1,)}


def test_route_exchanges_two_wires_under_its_condition():
    root = R.Path()
    rho = np.zeros((4, 4), dtype=complex)
    rho[1, 1] = 1  # |01> on wires (0, 1)
    e = Engine(rho, [0, 1], root)
    e.step(R.Route(0, 1, root))
    out = e.blocks((R.Q(0), R.Q(1)), [])[()]
    assert out[2, 2] == pytest.approx(1)  # now |10>


def test_live_forgets_dead_records_and_adds_the_branches():
    root = R.Path()
    e = Engine(PLUS, [0], root)
    e.step(R.Measure(0, root))
    e.step(R.Live(frozenset({0}), root))
    assert len(e.branches) == 2  # the record is still read
    e.step(R.Live(frozenset(), root))
    assert len(e.branches) == 1 and e.branches[0].records == {} and e.mass(root) == pytest.approx(1)


def test_measurements_in_a_long_loop_do_not_multiply_branches():
    ir = ir_from_source("""
    proc f(q : qubit) -> qubit {
        q := for[40] x := q {
            a := new(); a := apply[H](a); b := measure(a);
            if b then { x := apply[X](x); } else { x := apply[Z](x); }
            return x;
        };
        return q;
    }""")
    most = [0]
    it = Interpreter(ir)
    it.observer = lambda op, n_before, m_before, n_after, m_after: most.__setitem__(0, max(most[0], n_after))
    res = it.run(state=np.array([1, 0], dtype=complex))
    assert most[0] <= 4 and res.total_mass == pytest.approx(1)
    assert np.allclose(res.unconditional_state(), np.eye(2) / 2)


# ------------------------------------------------------------------ loop controller
def test_a_loop_that_no_branch_reaches_is_not_reported():
    ir = ir_from_source("""
    proc f() -> unit {
        q := new(); b := measure(q);
        if b then {
            u := while p := { a := new(); a := apply[H](a); return a; } {
                measure (p, ());
                continue y => { a := new(); a := apply[H](a); return a; }
                exit y => { return (); }
            };
        } else { skip; }
        return ();
    }""")
    res = Interpreter(ir).run()
    assert res.loops == [] and res.total_mass == pytest.approx(1)


def test_the_controller_stops_on_tolerance_and_the_compiler_on_depth():
    ir = load_ir("fair_coin_while")
    loose = Interpreter(ir, tol=1e-3).run().loops[0]
    assert loose.converged and loose.iterations == 10 and loose.tail_mass == pytest.approx(2.0**-10)
    capped = Interpreter(ir, max_iter=4).run().loops[0]
    assert not capped.converged and capped.iterations == 4
    assert R.plan(ir, 4).loops[0].evaluations == 4


def test_a_long_running_loop_needs_no_deep_plan_in_advance():
    res = Interpreter(load_ir("diverge"), max_iter=3000).run()
    assert res.total_mass == 0 and res.loops[0].iterations == 3000 and res.cutoff_mass == pytest.approx(1)
