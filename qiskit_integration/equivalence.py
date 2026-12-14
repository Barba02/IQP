"""Semantic-equivalence check: reference interpreter vs. compiled OpenQASM run on Aer.

"Syntactically valid OpenQASM" is not evidence of correct compilation, so the comparison is made on semantics:

  1. classical outcome distribution, including the cut-off category (mass cut by while-unrolling):
     Pearson chi-square test (categories with expected count < 5 are pooled), plus total-variation distance;
  2. for each classical outcome seen often enough: the conditional state of the returned qubits (and the
     reference qubits), Frobenius distance against a tolerance 5/sqrt(n_o) derived from the number n_o of
     shots in that outcome (a pure-state trajectory estimate has variance <= 1 per shot).
The interpreter is run with its loop controller capped at the compiler's unrolling depth m, so both sides
denote the same approximant L_m.  Everything is deterministic for a fixed seed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.stats import chi2

from compiler.openqasm2_generator import QasmProgram, compile_to_openqasm2
from compiler.pipeline import DEFAULT_DEPTH, lower_ir
from interpreter.interpreter import Interpreter
from ir import nodes as N
from .simulator import CompiledResult, simulate


@dataclass
class EquivalenceReport:
    ok: bool
    tv_distance: float
    chi2_pvalue: float
    ref_cutoff: float
    compiled_cutoff: float
    state_checks: List[Tuple[Tuple, float, float, int]] = field(default_factory=list)  # (outcome, distance, tolerance, shots)
    ref_distribution: Dict[Tuple, float] = field(default_factory=dict)
    compiled_distribution: Dict[Tuple, float] = field(default_factory=dict)
    messages: List[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"equivalent: {self.ok}",
            f"  classical distribution: TV = {self.tv_distance:.4f}, chi2 p = {self.chi2_pvalue:.3f}",
            f"  cut-off mass: interpreter {self.ref_cutoff:.5f}  compiled {self.compiled_cutoff:.5f}",
        ]
        for o, d, tol, n in self.state_checks:
            lines.append(f"  outcome {o}: state distance {d:.4f} (tolerance {tol:.4f}, {n} shots)")
        lines += ["  " + m for m in self.messages]
        return "\n".join(lines)


def reference_cutoff(ir: N.IRProgram, depth: int, state, n_reference: int, bit_args) -> Tuple[float, str]:
    """Mass cut by the approximant L_depth.  Primary: the interpreter's own loop controller (independent of the
    unrolling pass).  If the program executes more than one loop, the cut-off of the unrolled IR is used instead."""
    it = Interpreter(ir, max_iter=depth)
    res = it.run(args=bit_args, state=state, n_reference=n_reference)
    if len(res.loops) == 1:
        return res.loops[0].guard_cutoff_mass, "controller"
    it2 = Interpreter(lower_ir(ir, depth))
    r2 = it2.run(args=bit_args, state=state, n_reference=n_reference)
    return sum(r2.bottom_mass.values()), "unrolled IR"


def compare(
    ir: N.IRProgram,
    state: Optional[np.ndarray] = None,
    n_reference: int = 0,
    depth: int = DEFAULT_DEPTH,
    shots: int = 20000,
    seed: int = 1234,
    bit_args: Optional[Dict[str, int]] = None,
    alpha: float = 1e-4,
    prog: Optional[QasmProgram] = None,
    compiled: Optional[CompiledResult] = None,
) -> EquivalenceReport:
    bit_args = bit_args or {}
    prog = prog or compile_to_openqasm2(ir, depth=depth, bit_args=bit_args, n_reference=n_reference)
    compiled = compiled or simulate(prog, state, shots=shots, seed=seed)
    ref = Interpreter(ir, max_iter=depth).run(args=bit_args, state=state, n_reference=n_reference)
    ref_cut, how = reference_cutoff(ir, depth, state, n_reference, bit_args)
    rd = ref.distribution()
    cd = compiled.distribution()
    cats = sorted(set(rd) | set(cd), key=str)
    exp = {o: rd.get(o, 0.0) for o in cats}
    exp["<cutoff>"] = ref_cut
    obs = {o: compiled.counts.get(o, 0) for o in cats}
    obs["<cutoff>"] = compiled.cutoff_shots
    tv = 0.5 * sum(abs(exp[o] - obs[o] / shots) for o in exp)
    # chi-square with pooling
    stat, df = 0.0, -1
    pool_e = pool_o = 0.0
    for o in exp:
        e, n = exp[o] * shots, obs[o]
        if e < 5:
            pool_e += e
            pool_o += n
            continue
        stat += (n - e) ** 2 / e
        df += 1
    if pool_e >= 5:
        stat += (pool_o - pool_e) ** 2 / pool_e
        df += 1
    elif pool_o > 0 and pool_e < 5 and pool_o > pool_e + 5 * max(pool_e, 1) ** 0.5:
        # outcomes the reference says are (almost) impossible but the circuit produced
        stat += 1e9
        df += 1
    p = float(chi2.sf(stat, df)) if df > 0 else (1.0 if stat < 1e-9 or df <= 0 and stat < 5 else 0.0)
    ok = p > alpha
    msgs = [] if ok else ["classical distribution differs beyond statistical tolerance"]
    checks = []
    for o in cats:
        n = compiled.counts.get(o, 0)
        if n < 50 or o not in ref.blocks or o not in compiled.blocks:
            continue
        a = ref.blocks[o] / np.real(np.trace(ref.blocks[o]))
        b = compiled.blocks[o] / np.real(np.trace(compiled.blocks[o]))
        d = float(np.linalg.norm(a - b))
        tol = 5.0 / n**0.5 + 1e-9
        checks.append((o, d, tol, n))
        if d > tol:
            ok = False
            msgs.append(f"conditional state for outcome {o} differs (distance {d:.4f} > {tol:.4f})")
    msgs.append(f"interpreter cut-off obtained from the {how}")
    return EquivalenceReport(ok, tv, p, ref_cut, compiled.cutoff_mass, checks, rd, cd, msgs)
