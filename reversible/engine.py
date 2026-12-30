"""Execution of a reversible program on a classical-quantum state.

The steps produced by reversible/translate.py are executed one by one.  The state is a finite family of
*branches*.  A branch is the value of the classical records it has seen plus an UNNORMALISED density
matrix over its live wires: the classical-quantum state (rho_0, ..., rho_k) of §2.5, one block per
classical history.  tr(rho) is the probability of that history.  Nothing is ever renormalised.

A step acts on the branches whose records satisfy its path.  This is the reversible program read with
its records measured as soon as they are made, which is the same channel as measuring them at the end
(measurement commutes with control, FQC axiom B):

    New       rho -> rho (x) |0><0|
    Apply     rho -> U rho U^dag, U = R_k(u) computed exactly in Z[1/2][zeta_k]
    Measure   the branch splits into <i|_q rho |i>_q, i = 0, 1; the wire becomes a record
    Discard   partial trace
    Record    a new record: the bit of whichever source holds
    Route     the two wires exchange their contents
    Cut       the branch is removed and its mass is reported
    Live      records that are no longer read are forgotten, and branches that agree are added

The same engine runs a program while it is being unfolded (the interpreter) and a finished Plan
(`execute`), so interpreted and compiled programs share one definition of every step.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from fqc import terms as F

from . import translate as R


class EngineError(Exception):
    pass


_MATRICES: Dict[Tuple, np.ndarray] = {}


def region_matrix(term: F.Term, level: int) -> np.ndarray:
    """R_level(term) as a complex matrix (evaluated exactly, then converted)."""
    key = (term, level)
    m = _MATRICES.get(key)
    if m is None:
        m = _MATRICES[key] = F.unitary(term, level)
    return m


class Branch:
    __slots__ = ("records", "wires", "rho", "sat")

    def __init__(self, records: Dict[int, int], wires: List[int], rho: np.ndarray, sat: R.Path):
        self.records, self.wires, self.rho = records, wires, rho
        self.sat = sat  # a path this branch is known to satisfy

    @property
    def mass(self) -> float:
        return float(np.real(np.trace(self.rho)))


class Engine:
    """wires: the wires of rho, in order (first = most significant).  Wires the program never touches
    (reference qubits) are allowed.  zero_tol: a measurement outcome with trace below this is dropped."""

    def __init__(self, rho: np.ndarray, wires: List[int], root: R.Path, zero_tol: float = 1e-14):
        self.zero_tol = zero_tol
        self.branches: List[Branch] = [Branch({}, list(wires), rho, root)]
        self.cut_mass: Dict[int, float] = {}  # flag wire -> mass removed by that Cut
        self.dropped = 0.0
        self.observer: Optional[Callable] = None  # observer(step, branches before, mass before, after, mass after)
        self._cache: Dict[R.Path, List[Branch]] = {}

    # ------------------------------------------------------------------ selection
    def _holds(self, b: Branch, path: R.Path) -> bool:
        """Does the branch satisfy every condition of the path?  A record the branch does not have was
        made under a condition the branch fails, so a missing record means no."""
        sat, n = b.sat, path
        if n is sat:
            return True
        records = b.records
        while n.depth > sat.depth:
            if records.get(n.wire) != n.value:
                return False
            n = n.parent
        while sat.depth > n.depth:
            sat = sat.parent
        while sat is not n:
            if records.get(n.wire) != n.value:
                return False
            n, sat = n.parent, sat.parent
        b.sat = path
        return True

    def select(self, path: R.Path) -> List[Branch]:
        hit = self._cache.get(path)
        if hit is not None:
            return hit
        above = self._cache.get(path.parent) if path.parent is not None else None
        pool = above if above is not None else self.branches
        hit = [b for b in pool if self._holds(b, path)]
        self._cache = {path: hit} if above is None else {path.parent: above, path: hit}
        return hit

    def _focus(self, path: R.Path) -> List[Branch]:
        """select(), for a step that adds records: selections of longer paths are no longer valid."""
        pool = self.select(path)
        self._cache = {path: pool}
        return pool

    def mass(self, path: R.Path) -> float:
        return sum(b.mass for b in self.select(path))

    def _replace(self, old: Branch, new: List[Branch]) -> None:
        for pool in (self.branches, *self._cache.values()):
            i = next((k for k, b in enumerate(pool) if b is old), None)
            if i is not None:
                pool[i:i + 1] = new

    # ------------------------------------------------------------------ steps
    def step(self, op) -> None:
        if self.observer is None:
            self._step(op)
            return
        path = op.when if isinstance(op, R.Route) else op.path
        before = self.select(path)
        n, m = len(before), sum(b.mass for b in before)
        self._step(op)
        after = self.select(path)
        self.observer(op, n, m, len(after), sum(b.mass for b in after))

    def _step(self, op) -> None:
        if isinstance(op, R.New):
            zero = np.zeros((2, 2), dtype=complex)
            zero[0, 0] = 1
            for b in self.select(op.path):
                b.rho = np.kron(b.rho, zero)
                b.wires.append(op.wire)
        elif isinstance(op, R.Apply):
            u = region_matrix(op.term, op.level)
            for b in self.select(op.path):
                b.rho = _apply_unitary(b.rho, b.wires, op.wires, u)
        elif isinstance(op, R.Measure):
            for b in list(self._focus(op.path)):
                out = []
                for bit, rho in enumerate(_measure(b.rho, b.wires, op.wire)):
                    m = float(np.real(np.trace(rho)))
                    if m <= self.zero_tol:
                        self.dropped += max(m, 0.0)
                        continue
                    out.append(Branch({**b.records, op.wire: bit}, [w for w in b.wires if w != op.wire], rho, b.sat))
                self._replace(b, out)
        elif isinstance(op, R.Discard):
            for b in self.select(op.path):
                for w in op.wires:
                    r0, r1 = _measure(b.rho, b.wires, w)
                    b.rho = r0 + r1
                    b.wires.remove(w)
        elif isinstance(op, R.Cut):
            cut = 0.0
            for b in list(self.select(op.path)):
                cut += b.mass
                self._replace(b, [])
            self.cut_mass[op.flag] = self.cut_mass.get(op.flag, 0.0) + cut
        elif isinstance(op, R.Record):
            for b in self._focus(op.path):
                bit = 0
                for src, when in op.sources:
                    if self._holds(b, when):
                        bit ^= src.const if src.const is not None else b.records.get(src.wire, 0)
                b.records[op.wire] = bit
        elif isinstance(op, R.Route):
            for b in self._focus(op.when):
                b.wires = [op.b if w == op.a else op.a if w == op.b else w for w in b.wires]
                ra, rb = b.records.pop(op.a, None), b.records.pop(op.b, None)
                if ra is not None:
                    b.records[op.b] = ra
                if rb is not None:
                    b.records[op.a] = rb
        elif isinstance(op, R.Live):
            self._forget(op)
        else:
            raise EngineError(f"unknown step {op!r}")

    def _forget(self, op: R.Live) -> None:
        group = self.select(op.path)
        if len(group) < 2:
            return  # nothing to add it to; a later Live forgets the same records
        keep = set(op.wires)
        keep.update(w for w, _ in op.path)
        merged: Dict[Tuple, Branch] = {}
        for b in group:
            b.records = {w: v for w, v in b.records.items() if w in keep}
            order = sorted(b.wires)
            if order != b.wires:
                b.rho = _permute(b.rho, [b.wires.index(w) for w in order])
                b.wires = order
            key = (tuple(sorted(b.records.items())), tuple(order))
            first = merged.get(key)
            if first is None:
                merged[key] = b
                b.sat = op.path
            else:
                first.rho = first.rho + b.rho
        if len(merged) < len(group):
            gone = {id(b) for b in group} - {id(b) for b in merged.values()}
            self.branches = [b for b in self.branches if id(b) not in gone]
            self._cache = {op.path: list(merged.values())}

    # ------------------------------------------------------------------ result
    def blocks(self, result, last: List[int]) -> Dict[Tuple, np.ndarray]:
        """Classical outcome -> unnormalised rho over [returned qubits..., the wires `last`...]."""
        qubits, bits = _leaves(result, R.Q), _leaves(result, R.C)
        order = [q.wire for q in qubits] + list(last)
        out: Dict[Tuple, np.ndarray] = {}
        for b in self.branches:
            if sorted(b.wires) != sorted(order):
                raise EngineError(f"live wires {b.wires} differ from the returned wires {order}")
            outcome = tuple(c.const if c.wire is None else b.records[c.wire] for c in bits)
            rho = b.rho if b.wires == order else _permute(b.rho, [b.wires.index(w) for w in order])
            out[outcome] = out[outcome] + rho if outcome in out else rho
        return out


def execute(plan: R.Plan, rho: np.ndarray, extra_wires: List[int] = (), zero_tol: float = 1e-14) -> Engine:
    """Run a finished Plan.  rho is over plan.inputs followed by `extra_wires` (untouched by the plan)."""
    root = next((op.when if isinstance(op, R.Route) else op.path for op in plan.ops), R.Path())
    while root.parent is not None:
        root = root.parent
    engine = Engine(rho, list(plan.inputs) + list(extra_wires), root, zero_tol)
    for op in plan.ops:
        engine.step(op)
    return engine


def _leaves(v, kind) -> list:
    if isinstance(v, kind):
        return [v]
    if isinstance(v, tuple):
        return [x for part in v for x in _leaves(part, kind)]
    return []


# ---------------------------------------------------------------------------
# Density-matrix kernels.  rho is a (2^n x 2^n) array whose qubit order is `wires`
# (wires[0] is the most significant bit, matching the FQC tensor convention).
# ---------------------------------------------------------------------------
def _apply_unitary(rho, wires, targets, U):
    n = len(wires)
    idx = [wires.index(t) for t in targets]
    k = len(idx)
    if U.shape != (2**k, 2**k):
        raise EngineError(f"unitary of size {U.shape} applied to {k} qubit(s)")
    R_ = rho.reshape([2] * (2 * n))
    Ut = U.reshape([2] * (2 * k))
    R_ = np.tensordot(Ut, R_, axes=(list(range(k, 2 * k)), idx))
    R_ = np.moveaxis(R_, list(range(k)), idx)
    R_ = np.tensordot(R_, Ut.conj(), axes=([n + i for i in idx], list(range(k, 2 * k))))
    R_ = np.moveaxis(R_, list(range(2 * n - k, 2 * n)), [n + i for i in idx])
    return R_.reshape(2**n, 2**n)


def _measure(rho, wires, wire):
    """<b|_q rho |b>_q for b = 0, 1 (qubit removed)."""
    n = len(wires)
    i = wires.index(wire)
    R_ = rho.reshape([2] * (2 * n))
    out = []
    for b in (0, 1):
        S = np.take(np.take(R_, b, axis=n + i), b, axis=i)
        out.append(S.reshape(2 ** (n - 1), 2 ** (n - 1)))
    return out[0], out[1]


def _permute(rho, perm):
    """New qubit order: position p holds old qubit perm[p]."""
    n = len(perm)
    R_ = rho.reshape([2] * (2 * n))
    R_ = np.transpose(R_, list(perm) + [n + p for p in perm])
    return R_.reshape(2**n, 2**n)
