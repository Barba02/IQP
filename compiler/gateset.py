"""The qelib1 gates used by lowering, as exact matrices over Z[1/2][zeta_k], k >= 3.

Phase gates with any dyadic angle are exact: they are written symbolically, e.g. u1(pi/16), cu1(-3*pi/8).

They are written out independently of the FQC derived gates, so that a match is a check and not a
tautology.  `rx(+-pi/2)` is stored as V / V-dagger, which equals it up to a global phase; it is therefore
only valid where a global phase does not matter (never under a control).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

from fqc.ring import Elt, Matrix, m_dagger, m_identity, m_mul


@dataclass
class GateOp:
    name: str  # qelib1 gate name, or 'swap' (expanded to three cx by the emitter)
    params: Tuple[str, ...]
    qubits: Tuple[int, ...]  # local wire indices
    exact: bool = True


@lru_cache(maxsize=None)
def gates(k: int) -> Dict[int, List[Tuple[str, Tuple[str, ...], Matrix]]]:
    """arity -> [(name, params, matrix)] at level k, in the matching order."""
    if k < 3:
        raise ValueError("the gate set needs level k >= 3 (1/sqrt 2 and T)")
    zero, one = Elt.zero(k), Elt.one(k)

    def w(e):  # e-th power of the primitive 8th root of unity
        return Elt.zeta_pow(k, e << (k - 3))

    i, mi = w(2), w(6)
    r = (w(1) - w(3)) * Fraction(1, 2)  # 1/sqrt 2

    def diag(*d):
        return [[d[a] if a == b else zero for b in range(len(d))] for a in range(len(d))]

    def ctrl(u):
        m = m_identity(k, 2 * len(u))
        for a in range(len(u)):
            for b in range(len(u)):
                m[len(u) + a][len(u) + b] = u[a][b]
        return m

    x = [[zero, one], [one, zero]]
    y = [[zero, mi], [i, zero]]
    z, s, sdg, t, tdg = diag(one, w(4)), diag(one, i), diag(one, mi), diag(one, w(1)), diag(one, w(7))
    h = [[r, r], [r, -r]]
    half = Fraction(1, 2)
    v = [[(one + i) * half, (one - i) * half], [(one - i) * half, (one + i) * half]]
    swap = [[one if (a, b) in ((0, 0), (1, 2), (2, 1), (3, 3)) else zero for b in range(4)] for a in range(4)]
    return {
        1: [
            ("x", (), x),
            ("y", (), y),
            ("z", (), z),
            ("h", (), h),
            ("s", (), s),
            ("sdg", (), sdg),
            ("t", (), t),
            ("tdg", (), tdg),
            ("rx", ("pi/2",), v),
            ("rx", ("-pi/2",), m_dagger(v, k)),
        ],
        2: [
            ("cx", (), ctrl(x)),
            ("cy", (), ctrl(y)),
            ("cz", (), ctrl(z)),
            ("ch", (), ctrl(h)),
            ("swap", (), swap),
            ("cu1", ("pi/2",), ctrl(s)),
            ("cu1", ("-pi/2",), ctrl(sdg)),
            ("cu1", ("pi/4",), ctrl(t)),
            ("cu1", ("-pi/4",), ctrl(tdg)),
        ],
        3: [("ccx", (), ctrl(ctrl(x)))],
    }


# -- dyadic phases.  A "turn" t means the scalar e^(2 pi i t), with t a fraction whose denominator is 2^d. --
_ANGLE = re.compile(r"(-)?(?:(\d+)\*)?pi(?:/(\d+))?")
_NAMED_PHASE = {Fraction(1, 2): "z", Fraction(1, 4): "s", Fraction(3, 4): "sdg", Fraction(1, 8): "t", Fraction(7, 8): "tdg"}


def angle_text(turn: Fraction) -> str:
    """The angle 2 pi t in (-pi, pi] as an OpenQASM 2.0 expression."""
    half = 2 * (turn % 1)  # angle / pi, in [0, 2)
    if half > 1:
        half -= 2
    n, d = abs(half.numerator), half.denominator
    return ("-" if half < 0 else "") + (f"{n}*" if n != 1 else "") + "pi" + (f"/{d}" if d != 1 else "")


def angle_turn(text: str) -> Fraction:
    sign, n, d = _ANGLE.fullmatch(text).groups()
    return Fraction((-1 if sign else 1) * int(n or 1), 2 * int(d or 1))


def turn_of(value: Elt) -> Optional[Fraction]:
    """The turn of a root of unity zeta_k^e (stored as one coefficient +-1), or None."""
    if len(value.c) != 1:
        return None
    (j, a), = value.c.items()
    if a not in (1, -1):
        return None
    return Fraction(j if a == 1 else j + (1 << (value.k - 1)), 1 << value.k)


def phase_op(turn: Fraction, qubits: Tuple[int, ...]) -> GateOp:
    """diag(1, .., 1, e^(2 pi i t)) on one or two qubits."""
    turn %= 1
    if len(qubits) == 1:
        name = _NAMED_PHASE.get(turn)
        return GateOp(name, (), qubits) if name else GateOp("u1", (angle_text(turn),), qubits)
    if turn == Fraction(1, 2):
        return GateOp("cz", (), qubits)
    return GateOp("cu1", (angle_text(turn),), qubits)


def gate_matrix(name: str, params: Tuple[str, ...], arity: int, k: int) -> Matrix:
    for nm, ps, m in gates(k)[arity] if arity in gates(k) else []:
        if (nm, ps) == (name, params):
            return m
    if name in ("u1", "cu1"):
        e = angle_turn(params[0]) * (1 << k)
        if e.denominator != 1:
            raise ValueError(f"{name}({params[0]}) needs a level above {k}")
        m = m_identity(k, 1 << arity)
        m[-1][-1] = Elt.zeta_pow(k, int(e))
        return m
    raise ValueError(f"no exact matrix for {name}({','.join(params)})")


def ops_exact(ops: List[GateOp], n: int, k: int) -> Matrix:
    """Exact matrix of an op list without numeric gates (rx only up to a global phase)."""
    total = m_identity(k, 1 << n)
    for op in ops:
        arity = len(op.qubits)
        g = gate_matrix(op.name, op.params, arity, k)
        full = m_identity(k, 1 << n)
        for col in range(1 << n):
            sub = 0
            for q in op.qubits:
                sub = (sub << 1) | ((col >> (n - 1 - q)) & 1)
            for out in range(1 << arity):
                row = col
                for pos, q in enumerate(op.qubits):
                    bit = (out >> (arity - 1 - pos)) & 1
                    row = (row & ~(1 << (n - 1 - q))) | (bit << (n - 1 - q))
                full[row][col] = g[out][sub]
        total = m_mul(full, total, k)
    return total
