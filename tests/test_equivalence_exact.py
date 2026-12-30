"""Exact program equivalence (reversible/equivalence.py), and FQC's measurement axioms (A)-(L)
(SI Theorem 33) checked both by it and by the reference interpreter."""
import subprocess
import sys

import numpy as np
import pytest

from interpreter.interpreter import Interpreter
from ir.optimize import simplify
from reversible.equivalence import equivalent
from tests.helpers import ROOT, ir_from_source
from tests.random_programs import program


def mux(off, on):
    """D(off, on) = d^-1 o (off (+) on) o d : the control is the first qubit."""
    return f"inv(dist[1,1,qubit]) @ ((id[1] * {off}) + (id[1] * {on})) @ dist[1,1,qubit]"


def proc(params, ret, body):
    return f"proc f({params}) -> {ret} {{ {body} }}"


ONE, TWO = "q : qubit", "a : qubit, b : qubit"

AXIOMS = {
    "(A) measure o X = X o measure": (
        proc(ONE, "bit", "q := apply[X](q); b := measure(q); return b;"),
        proc(ONE, "bit", "b := measure(q); if b then { c := 0; } else { c := 1; } return c;")),
    "(B) deferred measurement": (
        proc(TWO, "bit * qubit", "x := measure(a); if x then { b := apply[H](b); } else { b := apply[T](b); } return (x, b);"),
        proc(TWO, "bit * qubit", f"(a, b) := apply[{mux('T', 'H')}]((a, b)); x := measure(a); return (x, b);")),
    "(C) discard o u = discard": (
        proc(ONE, "unit", "q := apply[H](q); discard(q); return ();"),
        proc(ONE, "unit", "discard(q); return ();")),
    "(D) measure o new = new": (
        proc("", "bit", "q := new(); b := measure(q); return b;"),
        proc("", "bit", "b := 0; return b;")),
    "(E) D(u, v) o (new x id) = new x u": (
        proc(ONE, "qubit * qubit", f"a := new(); (a, q) := apply[{mux('H', 'T')}]((a, q)); return (a, q);"),
        proc(ONE, "qubit * qubit", "a := new(); q := apply[H](q); return (a, q);")),
    "(F) symmetry of unitaries is symmetry of programs": (
        proc(TWO, "qubit * qubit", "(a, b) := apply[SWAP]((a, b)); return (a, b);"),
        proc(TWO, "qubit * qubit", "return (b, a);")),
    "(G) identity": (
        proc(ONE, "qubit", "q := apply[id[qubit]](q); return q;"),
        proc(ONE, "qubit", "return q;")),
    "(H) composition": (
        proc(ONE, "qubit", "q := apply[H](q); q := apply[T](q); return q;"),
        proc(ONE, "qubit", "q := apply[T @ H](q); return q;")),
    "(I) tensor": (
        proc(TWO, "qubit * qubit", "a := apply[H](a); b := apply[T](b); return (a, b);"),
        proc(TWO, "qubit * qubit", "(a, b) := apply[H * T]((a, b)); return (a, b);")),
    "(J) measures commute": (
        proc(TWO, "bit * bit", "x := measure(a); y := measure(b); return (x, y);"),
        proc(TWO, "bit * bit", "y := measure(b); x := measure(a); return (x, y);")),
    "(K) news commute": (
        proc("", "qubit * qubit", "x := new(); y := new(); y := apply[H](y); return (x, y);"),
        proc("", "qubit * qubit", "y := new(); y := apply[H](y); x := new(); return (x, y);")),
    "(L) measure and new are independent": (
        proc(ONE, "bit * qubit", "b := measure(q); r := new(); return (b, r);"),
        proc(ONE, "bit * qubit", "r := new(); b := measure(q); return (b, r);")),
}

DEPHASE_BY_MEASUREMENT = proc(ONE, "qubit", "b := measure(q); r := new(); if b then { r := apply[X](r); } else { skip; } return r;")
DEPHASE_BY_COPY = proc(ONE, "qubit", "e := new(); (q, e) := apply[CX]((q, e)); discard(e); return q;")


def interpreter_agrees(a, b):
    ir_a, ir_b = ir_from_source(a), ir_from_source(b)
    n = len(ir_a.entry_proc().params)
    rng = np.random.default_rng(5)
    psi = rng.normal(size=2 ** (n + 1)) + 1j * rng.normal(size=2 ** (n + 1))
    psi /= np.linalg.norm(psi)
    x, y = (Interpreter(ir).run(state=psi, n_reference=1).blocks for ir in (ir_a, ir_b))
    return all(np.allclose(x.get(k, 0), y.get(k, 0), rtol=0, atol=1e-12) for k in set(x) | set(y))


@pytest.mark.parametrize("name", AXIOMS)
def test_measurement_axioms(name):
    a, b = AXIOMS[name]
    assert equivalent(ir_from_source(a), ir_from_source(b))
    assert interpreter_agrees(a, b)


def test_dephasing_two_ways_and_not_the_identity():
    identity = proc(ONE, "qubit", "return q;")
    assert equivalent(ir_from_source(DEPHASE_BY_MEASUREMENT), ir_from_source(DEPHASE_BY_COPY))
    assert not equivalent(ir_from_source(DEPHASE_BY_COPY), ir_from_source(identity))
    assert not interpreter_agrees(DEPHASE_BY_COPY, identity)


@pytest.mark.parametrize("left, right, same", [
    ("q := apply[H](q); q := apply[H](q);", "", True),
    ("q := apply[H](q);", "q := apply[X](q);", False),
    ("q := apply[id[1] + (phase(1,1) @ phase(1,20))](q);", "q := apply[Z](q);", False),  # 6e-6 rad apart
])
def test_unitary_programs(left, right, same):
    a, b = (ir_from_source(proc(ONE, "qubit", body + " return q;")) for body in (left, right))
    assert equivalent(a, b) is same


def test_different_interfaces_are_not_equivalent():
    a = ir_from_source(proc(ONE, "qubit", "return q;"))
    b = ir_from_source(proc(ONE, "bit", "b := measure(q); return b;"))
    assert not equivalent(a, b)


def test_cli_equiv(tmp_path):
    for name, body in (("a.isa", DEPHASE_BY_MEASUREMENT), ("b.isa", DEPHASE_BY_COPY), ("c.isa", proc(ONE, "qubit", "return q;"))):
        (tmp_path / name).write_text(body)

    def run(x, y):
        return subprocess.run([sys.executable, "isapi.py", str(tmp_path / x), "--equiv", str(tmp_path / y)],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8")

    assert run("a.isa", "b.isa").returncode == 0
    r = run("a.isa", "c.isa")
    assert r.returncode == 1 and "NOT equivalent" in r.stdout


def test_deferred_measurement_with_the_branches_exchanged_is_different():
    a, _ = AXIOMS["(B) deferred measurement"]
    wrong = proc(TWO, "bit * qubit", f"(a, b) := apply[{mux('H', 'T')}]((a, b)); x := measure(a); return (x, b);")
    assert not equivalent(ir_from_source(a), ir_from_source(wrong))


@pytest.mark.parametrize("whiles", [False, True])
def test_simplified_random_programs_are_exactly_equivalent(whiles):
    checked = 0
    for seed in range(200):
        ir = ir_from_source(program(seed, whiles))
        new, log = simplify(ir)
        if log:
            assert equivalent(ir, new, 3), (program(seed, whiles), log)
            checked += 1
    assert checked > 5
