"""Lowering of FQC unitary regions to OpenQASM 2.0 / qelib1 gates.

The IR keeps every `apply[u]` as one exact FQC term u evaluated at level k (R_k(u), computed in
Z[1/2][zeta_{2^k}]).  OpenQASM has a fixed gate library, so each region must be expressed with it.
The strategy never guesses:

  1. scalar region (a global phase)      -> no gate.  Dropping a global phase of a region that is
                                            applied as rho -> U rho U^dag is exact (the phase cancels).
  2. the region's whole matrix equals a library gate up to a global phase (all qubit orders tried)
                                         -> that gate.  Exact.
  3. Comp / Times / SwapTimes / Id structure -> lower the components.  Exact.
  3b. coherent sums (controls, multiplexors) built from table gates -> compiler/controlled.py.  Exact.
  4. numeric fallback, FLAGGED (exact=False):
       1 qubit : u1 (diagonal) or u3 with ZYZ angles
       2 qubits: controlled 1-qubit unitary -> cu3 (+ u1 on the control for the phase)
     The decomposition is mathematically exact but the angles are doubles; the reconstruction
     error against the exact matrix is checked (< 1e-12) and recorded.
  5. anything else -> LoweringError: the region needs a synthesis strategy that is not implemented
     (docs/openqasm-translation.md, "Gate lowering").

Which gate a region IS (steps 1-3b) is decided in Z[1/2][zeta_k], never with a float tolerance.
"""
from __future__ import annotations

import cmath
import itertools
import math
from dataclasses import dataclass, field
from typing import List, Sequence

import numpy as np

from compiler.controlled import lower_exact
from compiler.gateset import GateOp, gates
from fqc import exact as E
from fqc import terms as F
from reversible.engine import region_matrix

TOL = 1e-14  # float round-off only (verification of float matrices, never used to classify a gate)
RECON_TOL = 1e-12


class LoweringError(Exception):
    pass


@dataclass
class Lowered:
    ops: List[GateOp] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    exact: bool = True
    max_error: float = 0.0


def _x():
    return np.array([[0, 1], [1, 0]], dtype=complex)


def _diag(*d):
    return np.diag(np.array(d, dtype=complex))


_I2 = np.eye(2, dtype=complex)
_H = np.array([[1, 1], [1, -1]], dtype=complex) / math.sqrt(2)


def _ctrl(u):
    m = np.eye(4, dtype=complex)
    m[2:, 2:] = u
    return m


def _rx(t):
    c, s = math.cos(t / 2), math.sin(t / 2)
    return np.array([[c, -1j * s], [-1j * s, c]], dtype=complex)


_Y = np.array([[0, -1j], [1j, 0]], dtype=complex)
_Z = _diag(1, -1)
_S = _diag(1, 1j)
_T = _diag(1, cmath.exp(1j * math.pi / 4))

# (qelib1 name, parameter strings, matrix) -- matrix acts on the gate's qubits in order, first = most significant
LIBRARY = {
    1: [
        ("x", (), _x()),
        ("y", (), _Y),
        ("z", (), _Z),
        ("h", (), _H),
        ("s", (), _S),
        ("sdg", (), _S.conj()),
        ("t", (), _T),
        ("tdg", (), _T.conj()),
        ("rx", ("pi/2",), _rx(math.pi / 2)),  # = V = sqrt(X) up to a global phase
        ("rx", ("-pi/2",), _rx(-math.pi / 2)),
    ],
    2: [
        ("cx", (), _ctrl(_x())),
        ("cy", (), _ctrl(_Y)),
        ("cz", (), _ctrl(_Z)),
        ("ch", (), _ctrl(_H)),
        ("swap", (), np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=complex)),
        ("cu1", ("pi/2",), _ctrl(_S)),
        ("cu1", ("-pi/2",), _ctrl(_S.conj())),
        ("cu1", ("pi/4",), _ctrl(_T)),
        ("cu1", ("-pi/4",), _ctrl(_T.conj())),
    ],
    3: [
        ("ccx", (), None),  # filled below
    ],
}
_ccx = np.eye(8, dtype=complex)
_ccx[6:, 6:] = _x()
LIBRARY[3] = [("ccx", (), _ccx)]


def embed(g: np.ndarray, targets: Sequence[int], n: int) -> np.ndarray:
    """The n-qubit matrix of gate g applied to qubits `targets` (in order)."""
    k = len(targets)
    ident = np.eye(2**n, dtype=complex).reshape([2] * (2 * n))
    gt = g.reshape([2] * (2 * k))
    r = np.tensordot(gt, ident, axes=(list(range(k, 2 * k)), list(targets)))
    r = np.moveaxis(r, list(range(k)), list(targets))
    return r.reshape(2**n, 2**n)


def equal_up_to_phase(a: np.ndarray, b: np.ndarray, tol: float = TOL) -> bool:
    i = np.unravel_index(np.argmax(np.abs(a)), a.shape)
    if abs(b[i]) < 1e-12:
        return False
    ph = a[i] / b[i]
    if abs(abs(ph) - 1) > tol:
        return False
    # rtol=0: NumPy's default rtol=1e-5 would identify phases that differ by up to about 1e-5 rad
    return bool(np.allclose(a, ph * b, rtol=0.0, atol=tol))


def _fmt(x: float) -> str:
    return repr(float(x))


def u3_angles(u: np.ndarray):
    """u = e^{i alpha} U3(theta, phi, lam).  Returns (theta, phi, lam, alpha)."""
    a, b, c, d = u[0, 0], u[0, 1], u[1, 0], u[1, 1]
    theta = 2 * math.atan2(abs(c), abs(a))
    if abs(a) > 1e-12 and abs(c) > 1e-12:
        alpha = cmath.phase(a)
        phi = cmath.phase(c) - alpha
        lam = cmath.phase(-b) - alpha
    elif abs(c) <= 1e-12:  # diagonal
        alpha = cmath.phase(a)
        phi = 0.0
        lam = cmath.phase(d) - alpha
    else:  # a == 0
        alpha = cmath.phase(c)
        phi = 0.0
        lam = cmath.phase(-b) - alpha
    return theta, phi, lam, alpha


def u3_matrix(theta, phi, lam):
    c, s = math.cos(theta / 2), math.sin(theta / 2)
    return np.array([[c, -cmath.exp(1j * lam) * s], [cmath.exp(1j * phi) * s, cmath.exp(1j * (phi + lam)) * c]], dtype=complex)


def lower_region(term: F.Term, level: int, allow_numeric: bool = False) -> Lowered:
    """allow_numeric=False (default): regions that need the double-precision fallback are a LoweringError."""
    n = len(F.qubit_shape(term.src))
    out = Lowered()
    _lower(term, list(range(n)), level, out, allow_numeric)
    return out


def _lower(term: F.Term, wires: List[int], level: int, out: Lowered, allow_numeric: bool = False):
    n = len(wires)
    if n == 0:
        return
    M = region_matrix(term, level)
    exact = term.matrix(level)
    if E.is_scalar(exact):
        if not E.is_identity(exact):
            out.notes.append("global phase dropped (exact under conjugation)")
        return
    # 2. library match (all wire orders), decided in the exact ring
    k = max(level, 3)
    lifted = E.lift(exact, k)
    for name, params, G in gates(k).get(n, []):
        for perm in itertools.permutations(range(n)):
            if name == "swap" and perm != tuple(range(n)):
                continue
            if E.equal_up_to_phase(lifted, E.permute(G, perm)):
                out.ops.append(GateOp(name, params, tuple(wires[p] for p in perm)))
                return
    # 3. structure
    if isinstance(term, F.Comp):
        _lower(term.f, wires, level, out, allow_numeric)
        _lower(term.g, wires, level, out, allow_numeric)
        return
    if isinstance(term, F.Times):
        n1 = F.dim(term.left.src).bit_length() - 1  # a factor of 2^n is itself a power of two
        _lower(term.left, wires[:n1], level, out, allow_numeric)
        _lower(term.right, wires[n1:], level, out, allow_numeric)
        return
    if isinstance(term, F.SwapTimes):
        a = F.dim(term.a).bit_length() - 1
        b = F.dim(term.b).bit_length() - 1
        # wires = A..B.. -> B..A.. by adjacent swaps
        for i in range(a):
            for j in range(b):
                p = a - 1 - i + j  # position of the A-wire being moved right, then adjacent swap
                out.ops.append(GateOp("swap", (), (wires[p], wires[p + 1])))
        return
    # 3b. coherent sums: exact decomposition by the control equations
    ops = lower_exact(term, wires, level)
    if ops is not None:
        out.ops.extend(ops)
        out.notes.append("controlled region lowered exactly by the control equations")
        return
    # 4. numeric fallback (flagged, opt-in)
    if allow_numeric and n == 1:
        _numeric_1q(M, wires[0], out)
        return
    if allow_numeric and n == 2 and _numeric_controlled(M, lifted, wires, out):
        return
    raise LoweringError(
        f"cannot lower the FQC region {F.show_term(term)} on {n} qubit(s) exactly: it is not in the gate library "
        "(x y z h s sdg t tdg u1 rx(+-pi/2) cx cy cz ch swap cu1 ccx), is not a composition/tensor of such gates or a "
        "supported control of them, and is not a 1-qubit unitary or a controlled 1-qubit unitary.  A synthesis strategy "
        "is required; 1-qubit and controlled-1-qubit regions can be lowered with "
        "double-precision angles if numeric synthesis is explicitly allowed."
    )


def _numeric_1q(M, w, out: Lowered):
    theta, phi, lam, alpha = u3_angles(M)
    rec = np.exp(1j * alpha) * u3_matrix(theta, phi, lam)
    err = float(np.max(np.abs(rec - M)))
    if err > RECON_TOL:
        raise LoweringError(f"1-qubit decomposition error {err:.2e} exceeds {RECON_TOL}")
    if abs(theta) < 1e-12:
        err = max(err, abs(theta))  # the dropped rotation is part of the error
        out.ops.append(GateOp("u1", (_fmt(phi + lam),), (w,), exact=False))
    else:
        out.ops.append(GateOp("u3", (_fmt(theta), _fmt(phi), _fmt(lam)), (w,), exact=False))
    out.exact = False
    out.max_error = max(out.max_error, err)
    out.notes.append("1-qubit unitary lowered with double-precision ZYZ angles (global phase dropped)")


def _numeric_controlled(M, exact, wires, out: Lowered) -> bool:
    """M = lambda (I + U) on one of the two wires as control.  The block shape is decided exactly
    (`exact` is M in the ring); only the angles of U are doubles."""
    for ctrl_first in (True, False):
        order = (0, 1) if ctrl_first else (1, 0)
        Ex = E.permute(exact, order)
        zero_blocks = all(Ex[i][j].is_zero() and Ex[j][i].is_zero() for i in (0, 1) for j in (2, 3))
        if not (zero_blocks and Ex[0][1].is_zero() and Ex[1][0].is_zero() and Ex[0][0] == Ex[1][1]):
            continue
        Mm = M if ctrl_first else embed(LIBRARY[2][4][2], (0, 1), 2) @ M @ embed(LIBRARY[2][4][2], (0, 1), 2)
        N = Mm / Mm[0, 0]
        U = N[2:, 2:]
        theta, phi, lam, alpha = u3_angles(U)
        rec = np.eye(4, dtype=complex)
        rec[2:, 2:] = np.exp(1j * alpha) * u3_matrix(theta, phi, lam)
        err = float(np.max(np.abs(rec - N)))  # error of the whole block, not only of U
        if err > RECON_TOL:
            continue
        c, t = (wires[0], wires[1]) if ctrl_first else (wires[1], wires[0])
        out.ops.append(GateOp("cu3", (_fmt(theta), _fmt(phi), _fmt(lam)), (c, t), exact=False))
        if abs(alpha) > 1e-12:
            out.ops.append(GateOp("u1", (_fmt(alpha),), (c,), exact=False))
        else:
            err = max(err, abs(alpha))
        out.exact = False
        out.max_error = max(out.max_error, err)
        out.notes.append("controlled 1-qubit unitary lowered with double-precision cu3 angles")
        return True
    return False


def ops_matrix(ops: List[GateOp], n: int) -> np.ndarray:
    """Matrix of a lowered op list (for verification in tests)."""
    M = np.eye(2**n, dtype=complex)
    for op in ops:
        G = _gate_matrix(op)
        M = embed(G, op.qubits, n) @ M
    return M


def _eval_param(s: str) -> float:
    return float(eval(s, {"__builtins__": {}}, {"pi": math.pi}))


def _gate_matrix(op: GateOp) -> np.ndarray:
    p = [_eval_param(s) for s in op.params]
    if op.name in ("x", "y", "z", "h", "s", "sdg", "t", "tdg", "cx", "cy", "cz", "ch", "swap", "ccx"):
        for name, params, G in LIBRARY[len(op.qubits)]:
            if name == op.name:
                return G
    if op.name == "rx":
        return _rx(p[0])
    if op.name == "u1":
        return _diag(1, cmath.exp(1j * p[0]))
    if op.name == "u3":
        return u3_matrix(*p)
    if op.name == "cu1":
        return _ctrl(_diag(1, cmath.exp(1j * p[0])))
    if op.name == "cu3":
        return _ctrl(u3_matrix(*p))
    raise KeyError(op.name)
