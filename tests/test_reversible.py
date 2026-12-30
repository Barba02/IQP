"""The reversible translation and its equations.  Term and rule tests compare exactly in the
cyclotomic ring; program tests compare numerically with the reference interpreter."""
import itertools
import random
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import isapi
from fqc import ring
from fqc import terms as F
from frontend.parser import parse
from ir.builder import build_ir
from reversible.check import _apply, max_difference
from reversible.gates import Gate, gate_term, phase, program_term
from reversible.rewrite import commute, simplify
from reversible.translate import C, Program, Q, flatten, translate
from semantic.analyzer import analyze
from semantic.fqc_elab import elab

ROOT = Path(__file__).resolve().parent.parent
K = 3
N = 3


def exact_equal(a: F.Term, b: F.Term) -> bool:
    return ring.m_equal(a.matrix(K), b.matrix(K))


def random_gate(rng: random.Random, n: int = N) -> Gate:
    kind = rng.choice(["V", "X", "SWAP", "P", "P"])
    wires = rng.sample(range(n), n)
    n_targets = {"V": 1, "X": 1, "SWAP": 2, "P": 0}[kind]
    targets, free = tuple(wires[:n_targets]), wires[n_targets:]
    controls = frozenset((w, rng.randint(0, 1)) for w in free[: rng.choice([0, 0, 1, 1, 2, 3])])
    if kind == "P":
        return phase(Fraction(rng.choice([1, 2, 4, 6]), 8), controls)
    return Gate(kind, targets, controls)


def all_returned(gates, n=N) -> Program:
    return Program(n, list(range(n)), list(gates), tuple(Q(w) for w in range(n)), [])


def test_gate_terms_denote_the_gates():
    """gate_term (FQC terms) and the state-vector action used by --check agree."""
    rng = random.Random(1)
    for _ in range(150):
        g = random_gate(rng)
        got = np.array(ring.m_to_numpy(gate_term(g, N).matrix(K)))
        for col in range(2**N):
            basis = sum(((col >> (N - 1 - w)) & 1) << w for w in range(N))
            expected = np.zeros(2**N, dtype=complex)
            for b, amp in _apply({basis: 1}, g).items():
                expected[sum(((b >> w) & 1) << (N - 1 - w) for w in range(N))] = amp
            assert np.allclose(got[:, col], expected), g


RULES = {
    "vv": [Gate("V", (0,), frozenset({(1, 0)}))] * 2,
    "involution": [Gate("SWAP", (0, 2), frozenset({(1, 1)}))] * 2,
    "phase-sum": [phase(Fraction(7, 8), {(0, 1)}), phase(Fraction(1, 8), {(0, 1)})],
    "complementarity": [Gate("V", (0,), frozenset({(1, 0), (2, 1)})), Gate("V", (0,), frozenset({(1, 1), (2, 1)}))],
    "colour-change": [Gate("X", (0,)), Gate("V", (1,), frozenset({(0, 0)})), Gate("X", (0,))],
    "vzv": [Gate("V", (0,), frozenset({(1, 1)})), phase(Fraction(1, 2), {(0, 1), (1, 1)}),
            Gate("V", (0,), frozenset({(1, 1)}))],
}


@pytest.mark.parametrize("rule", sorted(RULES))
def test_each_equation_exactly(rule):
    before = RULES[rule]
    after, stats = simplify(all_returned(before))
    assert stats[rule] >= 1 and len(after.gates) < len(before)
    assert exact_equal(program_term(before, N), program_term(after.gates, N))


def test_commutation_exactly():
    rng = random.Random(2)
    seen = 0
    while seen < 200:
        g, h = random_gate(rng), random_gate(rng)
        if commute(g, h):
            seen += 1
            assert exact_equal(program_term([g, h], N), program_term([h, g], N)), (g, h)


def test_random_programs_keep_their_meaning_exactly():
    rng = random.Random(3)
    used = set()
    for _ in range(200):
        pool = [random_gate(rng) for _ in range(3)]  # repeats make the rules fire
        before = [rng.choice(pool) for _ in range(rng.randint(2, 7))]
        after, stats = simplify(all_returned(before))
        used |= set(stats)
        if stats:
            assert exact_equal(program_term(before, N), program_term(after.gates, N)), before
    assert used >= {"vv", "involution", "phase-sum"}


def test_discard_preserves_the_channel():
    """Random programs where some wires are traced out or measured midway."""
    rng = random.Random(4)
    fired = 0
    for _ in range(300):
        before = [random_gate(rng) for _ in range(rng.randint(1, 5))]
        measured = {1: (rng.randint(0, len(before)), frozenset())}
        # after its measurement, wire 1 may only be used as a control
        before = [g for i, g in enumerate(before) if not (i >= measured[1][0] and 1 in g.targets)]
        measured[1] = (min(measured[1][0], len(before)), frozenset())
        if any(1 in g.targets for g in before[measured[1][0]:]):
            continue
        prog = Program(N, [0, 1, 2], before, (Q(0), C(wire=1)), [], measured)
        after, stats = simplify(prog)
        fired += stats["discard"]
        u = np.array(ring.m_to_numpy(program_term(before, N).matrix(K)))
        v = np.array(ring.m_to_numpy(program_term(after.gates, N).matrix(K)))
        psi = np.random.default_rng(0).normal(size=(2, 8)).T @ [1, 1j]
        a, b = ((m @ psi).reshape(2, 2, 2) for m in (u, v))
        for bit in (0, 1):  # outcome of wire 1, wire 2 traced out
            assert np.allclose(a[:, bit] @ a[:, bit].conj().T, b[:, bit] @ b[:, bit].conj().T), before
    assert fired > 20


FQC = [
    "ctrl(ctrl(Z))",
    "ctrl(SWAP)",
    "CCX",
    "inv(dist[1,1,qubit]) @ ((id[1] * H) + (id[1] * X)) @ dist[1,1,qubit]",
    "inv((H @ T) * V) @ CX",
    "swap_times[qubit, qubit*qubit]",
    "ctrl(phase(1,3) * id[qubit])",
    "CCX @ assoc_times[qubit,qubit,qubit] @ (CX * id[qubit]) @ inv(assoc_times[qubit,qubit,qubit])",
]


def fqc_of(text: str) -> F.Term:
    prog = parse(f"proc main(q: qubit) -> qubit {{ q := apply[{text}](q); return q; }}")
    return elab(prog.procs[0].body.stmts[0].term.gate)


@pytest.mark.parametrize("text", FQC)
def test_flatten_is_exact(text):
    term = fqc_of(text)
    n = len(F.qubit_shape(term.src))
    gates = flatten(term, list(range(n)))
    assert exact_equal(term, program_term(gates, n))


PROGRAMS = {
    "quantum results routed out of branches": """
proc main(q: qubit, r: qubit) -> qubit * qubit {
  c := new(); c := apply[H](c); b := measure(c);
  if b then { a := new(); a := apply[H](a); (a, q) := apply[CX]((a, q)); discard(r); r := q; q := a; }
  else { (q, r) := apply[SWAP]((q, r)); }
  return (q, r);
}""",
    "classical results from branches": """
proc main(q: qubit, r: qubit) -> bit * bit {
  b := measure(q);
  if b then { r := apply[H](r); x := measure(r); y := b; }
  else { discard(r); x := 1; y := 0; }
  return (x, y);
}""",
    "measured in one branch only": """
proc main(q: qubit, r: qubit) -> qubit {
  r := apply[H](r); b := measure(r);
  if b then { q := apply[H](q); }
  else { x := measure(q); discard(x); q := new(); q := apply[V](q); }
  return q;
}""",
    "while inside if": """
proc main(q: qubit, r: qubit) -> qubit {
  b := measure(r);
  if b then {
    q := while x := q {
      measure { a := new(); a := apply[H](a); return (a, x); };
      continue y => { y := apply[T](y); return y; }
      exit y => { return y; }
    };
  } else { q := apply[H](q); }
  return q;
}""",
    "discard after entangling": """
proc main(q: qubit, r: qubit) -> qubit {
  (q, r) := apply[CX]((q, r)); r := apply[H](r); r := apply[T](r); discard(r); return q;
}""",
    "multiplexor": """
proc main(q: qubit, r: qubit) -> qubit * qubit {
  (q, r) := apply[inv(dist[1,1,qubit]) @ ((id[1] * H) + (id[1] * X)) @ dist[1,1,qubit]]((q, r));
  return (q, r);
}""",
}


def ir_of(source: str):
    prog = parse(source)
    return build_ir(prog, analyze(prog))


@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_programs_match_the_interpreter(name):
    ir = ir_of(PROGRAMS[name])
    program = translate(ir, 5)
    assert max_difference(ir, program, 5) < 1e-9
    assert max_difference(ir, simplify(program)[0], 5) < 1e-9


@pytest.mark.parametrize("path", sorted((ROOT / "examples").glob("*.isa")), ids=lambda p: p.stem)
def test_examples_match_the_interpreter(path):
    ir = isapi.load(str(path), {})
    program = translate(ir, 4)
    assert max_difference(ir, program, 4) < 1e-9
    assert max_difference(ir, simplify(program)[0], 4) < 1e-9
