"""Reference interpreter: the executable model of the paper's semantics on the IR.

State.  A computation is a finite family of *branches*.  Each branch is a classical
environment plus an UNNORMALISED density matrix over the currently live qubits: this is
the classical-quantum state (rho_0, ..., rho_k) of §2.5, one block per classical history.
tr(rho) is the probability of that history.  Nothing is ever renormalised (§1.3, §18.6).

Primitives (paper §5.1):
  new      rho -> rho (x) |0><0|
  unitary  rho -> U rho U^dag, U = R_k(u) computed exactly in Z[1/2][zeta_k]
  measure  destructive: splits a branch into rho_i = <i|_q rho |i>_q  (tr = probability)
  discard  partial trace
  case     branches are partitioned by the classical scrutinee (§6.3)
  for      N sequential body runs (§14.1)
  while    external loop controller: evaluate guard (measure), route outcome 0 to exit and
           outcome 1 to the body, iterate; result = sum_j E T^j (theta rho) up to the stop
           criterion; the mass still looping is reported as tail mass (§17, §18).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from fqc import terms as F
from ir import nodes as N
from semantic import types as T


@dataclass(frozen=True)
class Q:
    """Reference to a live qubit."""

    id: int

    def __repr__(self):
        return f"q{self.id}"


@dataclass
class Branch:
    env: Dict[str, Any]
    qs: List[int]
    rho: np.ndarray
    value: Any = None

    def copy(self):
        return Branch(dict(self.env), list(self.qs), self.rho, self.value)

    @property
    def mass(self) -> float:
        return float(np.real(np.trace(self.rho)))


@dataclass
class LoopReport:
    loop_id: int
    iterations: int  # guard evaluations performed
    tail_mass: float  # tr T^m(theta rho): mass still looping after `iterations` iterations (s_m, §17)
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
    bottom_mass: Dict[int, float]  # loop_id -> mass that reached a Bottom node (unrolled approximants)
    dropped_mass: float  # mass of branches dropped as numerically zero (<= zero_tol each)
    return_type: Any = None

    @property
    def total_mass(self) -> float:
        return sum(float(np.real(np.trace(r))) for r in self.blocks.values())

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


_GATE_CACHE: Dict[Tuple, np.ndarray] = {}


def region_matrix(term: F.Term, level: int) -> np.ndarray:
    key = (term, level)
    m = _GATE_CACHE.get(key)
    if m is None:
        m = F.unitary(term, level)
        _GATE_CACHE[key] = m
    return m


def flatten_qubits(v) -> List[int]:
    if isinstance(v, Q):
        return [v.id]
    if isinstance(v, tuple):
        out = []
        for x in v:
            out += flatten_qubits(x)
        return out
    return []


def flatten_bits(v) -> List[int]:
    if isinstance(v, bool):
        return [int(v)]
    if isinstance(v, int):
        return [v]
    if isinstance(v, tuple):
        out = []
        for x in v:
            out += flatten_bits(x)
        return out
    return []


def _build_value(ftype: F.FType, ids: List[int]):
    """Rebuild a value of the (quantum-only) FQC type from a flat list of qubit ids."""
    if ftype == F.ONE:
        return ()
    if ftype == F.TWO:
        return Q(ids.pop(0))
    if isinstance(ftype, F.Tensor):
        l = _build_value(ftype.left, ids)
        r = _build_value(ftype.right, ids)
        return (l, r)
    raise AssertionError(ftype)


def _relabel(v, m: Dict[int, int]):
    if isinstance(v, Q):
        return Q(m[v.id])
    if isinstance(v, tuple):
        return tuple(_relabel(x, m) for x in v)
    return v


class InterpreterError(Exception):
    pass


class Interpreter:
    def __init__(self, program: N.IRProgram, tol: float = 1e-12, max_iter: Optional[int] = 10000, zero_tol: float = 1e-14):
        """tol       stop a while-loop when the continuing mass is below this (decision D5: 1e-12)
        max_iter  safety bound on guard evaluations.  The paper's loops need not terminate
                  (Example 21.1); without a bound the controller would run forever.  If it is
                  hit, `converged` is False and the whole remaining mass is reported as tail.
                  Also used (set to m) to obtain the approximant L_m exactly.
        zero_tol  a measurement branch with trace below this is dropped and counted in dropped_mass."""
        self.program = program
        self.tol, self.max_iter, self.zero_tol = tol, max_iter, zero_tol
        self._fv: Dict[int, frozenset] = {}
        self.loops: List[LoopReport] = []
        self.bottom_mass: Dict[int, float] = {}
        self.dropped = 0.0
        self.ref_ids: List[int] = []

    # ------------------------------------------------------------------ driver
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
        self.loops, self.bottom_mass, self.dropped = [], {}, 0.0
        proc = self.program.entry_proc() if entry is None else next(p for p in self.program.procs if p.name == entry)
        args = args or {}
        env: Dict[str, Any] = {}
        qs: List[int] = []
        for name, ty in proc.params:
            env[name] = self._init_value(name, ty, args, qs)
        n_in = len(qs)
        self.ref_ids = [-(i + 1) for i in range(n_reference)]
        qs = qs + self.ref_ids
        n = len(qs)
        if state is None:
            rho = np.zeros((2**n, 2**n), dtype=complex)
            rho[0, 0] = 1.0
        else:
            state = np.asarray(state, dtype=complex)
            if state.ndim == 1 or (state.ndim == 2 and 1 in state.shape and state.shape[0] != state.shape[1]):
                v = state.reshape(-1)
                rho = np.outer(v, v.conj())  # a ket
            else:
                rho = np.array(state, dtype=complex)
            if rho.shape != (2**n, 2**n):
                raise InterpreterError(f"input state has shape {rho.shape}, expected {(2**n, 2**n)} for {n_in} parameter qubit(s) + {n_reference} reference qubit(s)")
        branch = Branch(env, qs, rho)
        out = self.exec(proc.body, [branch], frozenset())
        blocks: Dict[Tuple, np.ndarray] = {}
        n_ret = None
        for b in out:
            bits = tuple(flatten_bits(b.value))
            n_ret = len(flatten_qubits(b.value))
            if bits in blocks:
                blocks[bits] = blocks[bits] + b.rho
            else:
                blocks[bits] = b.rho
        if n_ret is None:
            n_ret = 0
        return Result(blocks, n_ret, n_reference, list(self.loops), dict(self.bottom_mass), self.dropped, proc.ret)

    def _init_value(self, name, ty, args, qs):
        if isinstance(ty, T.QubitTy):
            i = (max([q for q in qs]) + 1) if qs else 0
            qs.append(i)
            return Q(i)
        if isinstance(ty, T.UnitTy):
            return ()
        if isinstance(ty, T.BitTy):
            if name not in args:
                raise InterpreterError(f"missing value for bit parameter '{name}'")
            return int(args[name])
        if isinstance(ty, T.ProdTy):
            sub = args.get(name)
            l = self._init_sub(f"{name}.0", ty.left, sub[0] if sub else None, qs)
            r = self._init_sub(f"{name}.1", ty.right, sub[1] if sub else None, qs)
            return (l, r)
        raise InterpreterError(f"unsupported parameter type {ty}")

    def _init_sub(self, name, ty, val, qs):
        return self._init_value(name, ty, {name: val}, qs)

    # ------------------------------------------------------------ free variables
    def fv(self, t: N.Term) -> frozenset:
        k = id(t)
        r = self._fv.get(k)
        if r is None:
            r = frozenset(N.free_vars(t))
            self._fv[k] = (r)
            self._keep = getattr(self, "_keep", [])
            self._keep.append(t)
        return r

    # ------------------------------------------------------------- evaluation
    def eval(self, v: N.IValue, env):
        if isinstance(v, N.IVar):
            return env[v.name]
        if isinstance(v, N.IUnit):
            return ()
        if isinstance(v, N.IBit):
            return v.value
        return (self.eval(v.left, env), self.eval(v.right, env))

    def bind(self, pat: N.Pat, val, env):
        if isinstance(pat, N.PVar):
            env[pat.name] = val
        elif isinstance(pat, N.PPair):
            self.bind(pat.left, val[0], env)
            self.bind(pat.right, val[1], env)
        # PUnit: nothing

    # ------------------------------------------------------------- execution
    def exec(self, t: N.Term, bs: List[Branch], live: frozenset) -> List[Branch]:
        if not bs and not isinstance(t, N.Bottom):
            return []
        if isinstance(t, N.Return):
            for b in bs:
                b.value = self.eval(t.value, b.env)
            return self.canonicalise(bs, live)
        if isinstance(t, N.Let):
            bound = set(N.pat_vars(t.pat))
            live_rhs = (self.fv(t.body) - bound) | live
            mid = self.exec(t.rhs, bs, live_rhs)
            for b in mid:
                self.bind(t.pat, b.value, b.env)
                b.value = None
            return self.exec(t.body, mid, live)
        if isinstance(t, N.New):
            out = []
            for b in bs:
                nid = 1 + max([q for q in b.qs if q >= 0], default=-1)
                e0 = np.zeros((2, 2), dtype=complex)
                e0[0, 0] = 1
                nb = Branch(dict(b.env), b.qs + [nid], np.kron(b.rho, e0), Q(nid))
                out.append(nb)
            return out
        if isinstance(t, N.Unitary):
            U = region_matrix(t.fqc, t.level)
            tgt_shape_n = len(F.qubit_shape(t.fqc.tgt))
            out = []
            for b in bs:
                ids = flatten_qubits(self.eval(t.arg, b.env))
                rho = _apply_unitary(b.rho, b.qs, ids, U)
                val = _build_value(t.fqc.tgt, list(ids))
                out.append(Branch(dict(b.env), list(b.qs), rho, val))
            return out
        if isinstance(t, N.Measure):
            out = []
            for b in bs:
                q = self.eval(t.arg, b.env)
                assert isinstance(q, Q)
                r0, r1 = _measure(b.rho, b.qs, q.id)
                qs2 = [x for x in b.qs if x != q.id]
                for bit, r in ((0, r0), (1, r1)):
                    m = float(np.real(np.trace(r)))
                    if m <= self.zero_tol:
                        self.dropped += max(m, 0.0)
                        continue
                    out.append(Branch(dict(b.env), list(qs2), r, bit))
            return out
        if isinstance(t, N.Discard):
            out = []
            for b in bs:
                ids = flatten_qubits(self.eval(t.arg, b.env))
                rho, qs2 = b.rho, list(b.qs)
                for i in ids:
                    r0, r1 = _measure(rho, qs2, i)
                    rho = r0 + r1
                    qs2.remove(i)
                out.append(Branch(dict(b.env), qs2, rho, ()))
            return out
        if isinstance(t, N.Case):
            g0, g1 = [], []
            for b in bs:
                (g1 if self.eval(t.scrut, b.env) == 1 else g0).append(b)
            for b in g0:
                b.env[t.zero_var] = ()
            for b in g1:
                b.env[t.one_var] = ()
            r0 = self.exec(t.zero, g0, live)
            r1 = self.exec(t.one, g1, live)
            return self.merge(r0 + r1)
        if isinstance(t, N.For):
            return self.exec_for(t, bs, live)
        if isinstance(t, N.While):
            return self.exec_while(t, bs, live)
        if isinstance(t, N.Bottom):
            mass = sum(b.mass for b in bs)
            self.bottom_mass[t.loop_id] = self.bottom_mass.get(t.loop_id, 0.0) + mass
            return []
        raise InterpreterError(f"cannot execute {t}")

    # -- for ----------------------------------------------------------------------
    def exec_for(self, t: N.For, bs, live):
        live_body = live | (self.fv(t.body) - {t.var})
        for b in bs:
            b.value = self.eval(t.init, b.env)
        cur = bs
        for _ in range(t.count):
            for b in cur:
                b.env[t.var] = b.value
            cur = self.exec(t.body, cur, live_body)
        return self.canonicalise(cur, live)

    # -- while (external loop controller, §15.4, §17) ---------------------------------
    def exec_while(self, t: N.While, bs, live):
        comp_fv = (self.fv(t.predicate) - {t.var}) | (self.fv(t.cont) - {t.cont_var}) | (self.fv(t.exit) - {t.exit_var})
        live_loop = live | comp_fv
        for b in bs:
            b.value = self.eval(t.init, b.env)
        cur = self.canonicalise(bs, live_loop)
        out: List[Branch] = []
        exit_hist, cont_hist = [], []
        j = 0
        converged = False
        guard_cutoff = 0.0
        tail = sum(b.mass for b in cur)
        while cur:
            if self.max_iter is not None and j >= self.max_iter:
                break
            for b in cur:
                b.env[t.var] = b.value
            ps = self.exec(t.predicate, cur, live_loop)
            exits, conts = [], []
            for b in ps:
                q, y = b.value
                r0, r1 = _measure(b.rho, b.qs, q.id)
                qs2 = [x for x in b.qs if x != q.id]
                for bit, r, dest in ((0, r0, exits), (1, r1, conts)):
                    m = float(np.real(np.trace(r)))
                    if m <= self.zero_tol:
                        self.dropped += max(m, 0.0)
                        continue
                    dest.append(Branch(dict(b.env), list(qs2), r, y))
            for b in exits:
                b.env[t.exit_var] = b.value
            eo = self.exec(t.exit, exits, live)
            out = self.merge(out + eo)
            for b in conts:
                b.env[t.cont_var] = b.value
            exit_hist.append(sum(b.mass for b in exits))
            guard_cutoff = sum(b.mass for b in conts)
            cont_hist.append(guard_cutoff)
            cur = self.exec(t.cont, conts, live_loop)
            j += 1
            tail = sum(b.mass for b in cur)
            if tail < self.tol:
                converged = True
                break
        self.loops.append(LoopReport(getattr(t, "loop_id", 0), j, tail, guard_cutoff, converged or not cur, exit_hist, cont_hist))
        return out

    # -- branch bookkeeping ----------------------------------------------------------
    def canonicalise(self, bs: List[Branch], live: frozenset) -> List[Branch]:
        """Restrict env to live variables, relabel qubits canonically, merge equal branches."""
        out = []
        for b in bs:
            env = {k: b.env[k] for k in sorted(live) if k in b.env}
            ids: List[int] = []
            for k in sorted(env):
                for i in flatten_qubits(env[k]):
                    if i not in ids:
                        ids.append(i)
            for i in flatten_qubits(b.value):
                if i not in ids:
                    ids.append(i)
            ref = [i for i in b.qs if i < 0]
            owned = [i for i in b.qs if i >= 0]
            leaked = [i for i in owned if i not in ids]
            if leaked:
                raise InterpreterError(f"internal error: live qubit(s) {leaked} are unreachable (linearity violated)")
            order = ids + ref
            if order != b.qs:
                perm = [b.qs.index(i) for i in order]
                rho = _permute(b.rho, perm)
            else:
                rho = b.rho
            m = {old: new for new, old in enumerate(ids)}
            m.update({r: r for r in ref})
            nenv = {k: _relabel(v, m) for k, v in env.items()}
            out.append(Branch(nenv, list(range(len(ids))) + ref, rho, _relabel(b.value, m)))
        return self.merge(out)

    def merge(self, bs: List[Branch]) -> List[Branch]:
        table: Dict[Any, Branch] = {}
        order = []
        for b in bs:
            try:
                key = (tuple(sorted(b.env.items())), b.value, tuple(b.qs))
            except TypeError:
                key = (repr(sorted(b.env.items(), key=lambda kv: kv[0])), repr(b.value), tuple(b.qs))
            if key in table:
                table[key].rho = table[key].rho + b.rho
            else:
                table[key] = Branch(b.env, b.qs, b.rho.copy(), b.value)
                order.append(key)
        return [table[k] for k in order]


# ---------------------------------------------------------------------------
# Density-matrix kernels.  rho is a (2^n x 2^n) array whose qubit order is `qs`
# (qubit qs[0] is the most significant bit, matching the FQC tensor convention).
# ---------------------------------------------------------------------------
def _apply_unitary(rho, qs, targets, U):
    n = len(qs)
    idx = [qs.index(t) for t in targets]
    k = len(idx)
    if U.shape != (2**k, 2**k):
        raise InterpreterError(f"unitary of size {U.shape} applied to {k} qubit(s)")
    R = rho.reshape([2] * (2 * n))
    Ut = U.reshape([2] * (2 * k))
    R = np.tensordot(Ut, R, axes=(list(range(k, 2 * k)), idx))
    R = np.moveaxis(R, list(range(k)), idx)
    R = np.tensordot(R, Ut.conj(), axes=([n + i for i in idx], list(range(k, 2 * k))))
    R = np.moveaxis(R, list(range(2 * n - k, 2 * n)), [n + i for i in idx])
    return R.reshape(2**n, 2**n)


def _measure(rho, qs, qid):
    """<b|_q rho |b>_q for b = 0, 1 (qubit removed)."""
    n = len(qs)
    i = qs.index(qid)
    R = rho.reshape([2] * (2 * n))
    out = []
    for b in (0, 1):
        S = np.take(np.take(R, b, axis=n + i), b, axis=i)
        out.append(S.reshape(2 ** (n - 1), 2 ** (n - 1)))
    return out[0], out[1]


def _permute(rho, perm):
    """New qubit order: position p holds old qubit perm[p]."""
    n = len(perm)
    R = rho.reshape([2] * (2 * n))
    R = np.transpose(R, list(perm) + [n + p for p in perm])
    return R.reshape(2**n, 2**n)
