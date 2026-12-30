"""Compare the two readings of a reversible program, as quantum channels on random inputs entangled with
a reference qubit: the controlled generators applied to a state vector with every measurement at the end
(this module), and the steps executed by the engine with records measured as they are made.
Used for testing only: it computes numerically."""
from __future__ import annotations

import numpy as np

from .engine import execute
from .translate import C, Program, Q, plan

H = 1 / np.sqrt(2)


def _apply(state: dict, g) -> dict:
    out: dict = {}

    def add(k, v):
        out[k] = out.get(k, 0) + v

    for basis, amp in state.items():
        if any((basis >> w) & 1 != v for w, v in g.controls):
            add(basis, amp)
        elif g.kind == "P":
            add(basis, amp * np.exp(2j * np.pi * float(g.turn)))
        elif g.kind == "X":
            add(basis ^ (1 << g.targets[0]), amp)
        elif g.kind == "V":
            add(basis, amp * (1 + 1j) / 2)
            add(basis ^ (1 << g.targets[0]), amp * (1 - 1j) / 2)
        else:
            a, b = g.targets
            if (basis >> a) & 1 != (basis >> b) & 1:
                basis ^= (1 << a) | (1 << b)
            add(basis, amp)
    return {k: v for k, v in out.items() if abs(v) > 1e-14}


def blocks(p: Program, psi: np.ndarray, n_ref: int) -> dict:
    """outcome bits -> unnormalised density matrix on (returned qubits, reference qubits)."""
    n_in = len(p.inputs)
    state = {}
    for index, amp in enumerate(psi):
        bits = [(index >> (n_in + n_ref - 1 - i)) & 1 for i in range(n_in + n_ref)]
        basis = sum(b << w for b, w in zip(bits, p.inputs))
        basis += sum(b << (p.n_wires + r) for r, b in enumerate(bits[n_in:]))
        state[basis] = state.get(basis, 0) + amp
    for g in p.gates:
        state = _apply(state, g)
    out_wires = [q.wire for q in p.leaves(Q)] + [p.n_wires + r for r in range(n_ref)]
    keep = sum(1 << w for w in out_wires)
    vectors: dict = {}
    for basis, amp in state.items():
        if any((basis >> f) & 1 for f in p.cut_flags):
            continue
        outcome = tuple(c.const if c.wire is None else (basis >> c.wire) & 1 for c in p.leaves(C))
        index = 0
        for w in out_wires:
            index = 2 * index + ((basis >> w) & 1)
        vec = vectors.setdefault((outcome, basis & ~keep), np.zeros(2 ** len(out_wires), dtype=complex))
        vec[index] += amp
    result: dict = {}
    for (outcome, _), v in vectors.items():
        result[outcome] = result.get(outcome, 0) + np.outer(v, v.conj())
    return result


def max_difference(ir, p: Program, depth: int, bit_args=None, trials: int = 4, seed: int = 7) -> float:
    steps = plan(ir, depth, bit_args)
    n_in, n_ref = len(p.inputs), 1
    reference = [-1]  # a wire name the program cannot use
    rng = np.random.default_rng(seed)
    worst = 0.0
    for _ in range(trials):
        psi = rng.normal(size=2 ** (n_in + n_ref)) + 1j * rng.normal(size=2 ** (n_in + n_ref))
        psi /= np.linalg.norm(psi)
        expected = execute(steps, np.outer(psi, psi.conj()), reference).blocks(steps.result, reference)
        got = blocks(p, psi, n_ref)
        for key in set(expected) | set(got):
            a = expected.get(key, 0)
            b = got.get(key, 0)
            worst = max(worst, float(np.max(np.abs(a - b))))
    return worst
