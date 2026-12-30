"""Reference interpreter: runs a program on a density matrix.

The interpreter has no execution rules of its own.  The reversible backend unfolds the program into steps
(reversible/translate.py) and its engine executes each step as it is produced (reversible/engine.py);
these are the steps the compiler prints as OpenQASM.  What the interpreter adds is the *loop controller*:
the compiler stops every `while` after a fixed number of guard evaluations, the interpreter stops it when
the mass still looping is below a tolerance (or at a safety bound), and reports that mass (§17, §18).
With `max_iter = m` it computes exactly the approximant L_m that the compiler emits at depth m.

The result is the classical-quantum state of §2.5: one unnormalised density matrix per classical outcome.
Nothing is ever renormalised (§1.3, §18.6).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from ir import nodes as N
from reversible import translate as R
from reversible.engine import Engine, EngineError, region_matrix  # noqa: F401  (region_matrix: public)


@dataclass
class LoopReport:
    loop_id: int
    iterations: int  # guard evaluations performed
    tail_mass: float  # mass still looping when the loop was stopped (s_m, §17)
    guard_cutoff_mass: float  # mass that took outcome 1 at the last guard evaluation
    converged: bool  # stopped because the continuing mass fell below the tolerance
    exit_mass_history: List[float]
    continue_mass_history: List[float]

    @property
    def expected_guard_evaluations(self) -> float:
        """sum_j (j+1) * tr(E T^j rho): the truncated expectation (exact limit if converged)."""
        return sum((j + 1) * m for j, m in enumerate(self.exit_mass_history))


@dataclass
class Result:
    blocks: Dict[Tuple, np.ndarray]  # classical outcome -> unnormalised rho over [returned qubits..., reference qubits...]
    n_returned: int
    n_reference: int
    loops: List[LoopReport]
    bottom_mass: Dict[int, float]  # loop_id -> mass that reached a Bottom node of the IR (unrolled approximants)
    dropped_mass: float  # mass of branches dropped as numerically zero (<= zero_tol each)
    return_type: Any = None

    @property
    def total_mass(self) -> float:
        return sum(float(np.real(np.trace(r))) for r in self.blocks.values())

    @property
    def cutoff_mass(self) -> float:
        """Mass removed because a loop was stopped: by the controller or by a Bottom node."""
        return sum(L.tail_mass for L in self.loops) + sum(self.bottom_mass.values())

    def distribution(self) -> Dict[Tuple, float]:
        """Probability of every classical outcome (the block traces)."""
        return {k: float(np.real(np.trace(r))) for k, r in self.blocks.items()}

    def conditional_state(self, outcome: Tuple) -> np.ndarray:
        """Normalised state of the returned qubits given a classical outcome (post-processing, §18.6)."""
        r = self.blocks[outcome]
        return r / np.real(np.trace(r))

    def unconditional_state(self) -> np.ndarray:
        """Sum of all blocks: the state after forgetting the classical result."""
        return sum(self.blocks.values())

    @property
    def missing_mass(self) -> float:
        return 1.0 - self.total_mass if self.blocks else 1.0


class InterpreterError(Exception):
    pass


class _Controller(R.Unfolding):
    """Stops a loop when the mass on its continuing path is below `tol`, or after `max_iter` guard
    evaluations.  The masses are read from the engine that is executing the program."""

    def __init__(self, tol: float, max_iter: Optional[int]):
        self.tol, self.max_iter = tol, max_iter
        self.engine: Optional[Engine] = None
        self.reports: List[LoopReport] = []
        self._open: Dict[int, LoopReport] = {}

    def _report(self, loop: R.Loop) -> LoopReport:
        return self._open.setdefault(id(loop), LoopReport(loop.loop_id, 0, 0.0, 0.0, True, [], []))

    def enter(self, loop: R.Loop, path: R.Path) -> bool:
        self._report(loop)
        return bool(self.engine.select(path)) and (self.max_iter is None or self.max_iter > 0)

    def proceed(self, loop: R.Loop, path: R.Path) -> bool:
        rep = self._report(loop)
        going = self.engine.mass(path)
        rep.iterations = loop.evaluations
        rep.exit_mass_history.append(self.engine.mass(path.sibling()))
        rep.continue_mass_history.append(going)
        rep.tail_mass = rep.guard_cutoff_mass = going
        rep.converged = going < self.tol
        return not rep.converged and (self.max_iter is None or loop.evaluations < self.max_iter)

    def leave(self, loop: R.Loop) -> None:
        report = self._open.pop(id(loop))
        if loop.evaluations:  # a loop on a path that no branch takes is not reported
            self.reports.append(report)


class Interpreter:
    def __init__(self, program: N.IRProgram, tol: float = 1e-12, max_iter: Optional[int] = 10000, zero_tol: float = 1e-14):
        """tol       stop a while-loop when the continuing mass is below this
        max_iter  safety bound on guard evaluations.  The paper's loops need not terminate
                  (Example 21.1); without a bound the controller would run forever.  If it is
                  hit, `converged` is False and the whole remaining mass is reported as tail.
                  Also used (set to m) to obtain the approximant L_m exactly.
        zero_tol  a measurement branch with trace below this is dropped and counted in dropped_mass."""
        self.program = program
        self.tol, self.max_iter, self.zero_tol = tol, max_iter, zero_tol
        self.observer: Optional[Callable] = None  # see reversible.engine.Engine.observer

    def run(
        self,
        args: Optional[Dict[str, Any]] = None,
        state: Optional[np.ndarray] = None,
        n_reference: int = 0,
        entry: Optional[str] = None,
    ) -> Result:
        """Run the entry procedure.

        args       values of classical parameters (bit: 0/1, unit: (), pair: tuple)
        state      density matrix (or ket) over the qubit parameters in parameter order followed by
                   `n_reference` reference qubits that the program never touches (default |0..0>)
        """
        proc = self.program.entry_proc() if entry is None else next(p for p in self.program.procs if p.name == entry)
        controller = _Controller(self.tol, self.max_iter)
        reference = [-(i + 1) for i in range(n_reference)]  # wire names the program cannot use
        box: Dict[str, Engine] = {}

        def start(inputs: List[int], root: R.Path):
            rho = _input_state(state, len(inputs), n_reference)
            engine = box["engine"] = controller.engine = Engine(rho, inputs + reference, root, self.zero_tol)
            engine.observer = self.observer
            return engine.step

        try:
            plan = R.unfold(self.program, controller, args, entry, start=start)
        except R.MissingBitArgument as e:
            raise InterpreterError(f"missing value for bit parameter '{e.name}'") from e
        except (R.TranslationError, EngineError) as e:
            raise InterpreterError(str(e)) from e
        engine = box["engine"]
        blocks = engine.blocks(plan.result, reference) if plan.result is not None else {}
        by_loop = {loop.flag for loop in plan.loops}
        bottom: Dict[int, float] = {}
        for op in plan.ops:
            if isinstance(op, R.Cut) and op.flag not in by_loop:
                bottom[op.loop_id] = bottom.get(op.loop_id, 0.0) + engine.cut_mass[op.flag]
        n_ret = len(R._qubits(plan.result)) if plan.result is not None else 0
        return Result(blocks, n_ret, n_reference, controller.reports, bottom, engine.dropped, proc.ret)


def _input_state(state, n_in: int, n_reference: int) -> np.ndarray:
    n = n_in + n_reference
    if state is None:
        rho = np.zeros((2**n, 2**n), dtype=complex)
        rho[0, 0] = 1.0
        return rho
    state = np.asarray(state, dtype=complex)
    if state.ndim == 1 or (state.ndim == 2 and 1 in state.shape and state.shape[0] != state.shape[1]):
        v = state.reshape(-1)
        rho = np.outer(v, v.conj())  # a ket
    else:
        rho = np.array(state, dtype=complex)
    if rho.shape != (2**n, 2**n):
        raise InterpreterError(f"input state has shape {rho.shape}, expected {(2**n, 2**n)} for {n_in} parameter qubit(s) + {n_reference} reference qubit(s)")
    return rho
