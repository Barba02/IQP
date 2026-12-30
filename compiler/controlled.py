"""Exact lowering of FQC regions built from coherent sums, by the control equations of the One Rig paper
(Heunen, Kaarsgaard, Lemonnier, "One rig to control them all", arXiv:2510.05032).

C1^c(u) below means "u when every wire in c is |1>, identity otherwise".  The recursion on u is

    C(id), C(structural iso)  = id                         (b)
    C(g o f)                  = C(g) o C(f)                (a)
    C(f x g)                  = C(f) then C(g) on their own wires   (c)
    C(l + r)                  = C0(l) then C1(r) on the sum tag,  C0(l) = X C1(l) X   (d), (e)
    C(u^-1)                   = C(u)^-1
    C(scalar lambda)          = a phase gate on the controls
    C(V)                      = h ; cu1(pi/2) ; h              (V = H S H)

and stops at a gate that qelib1 has exactly.  Nothing is approximated and nothing is synthesised: if a
controlled gate is not in the table below the result is None and the caller reports the region.
Under a control a global phase becomes a relative phase, so matching there is exact, not "up to phase".

Controls on two or more wires are lowered only where no auxiliary qubit is needed (phases on two controls,
ccx, and doubly controlled Z); anything else is refused.
"""
from __future__ import annotations

import itertools
from fractions import Fraction
from typing import List, Optional

from fqc import exact as E
from fqc import terms as F
from fqc.ring import Elt, m_equal

from .gateset import GateOp, gates, ops_exact, phase_op, turn_of

_INVERSE = {"s": "sdg", "sdg": "s", "t": "tdg", "tdg": "t"}


class _Refuse(Exception):
    pass


def _log2(d: int) -> int:
    if d <= 0 or d & (d - 1):
        raise _Refuse()
    return d.bit_length() - 1


def _matrix(term: F.Term, level: int):
    return E.lift(term.matrix(level), max(level, 3))


def _inverse(op: GateOp) -> GateOp:
    if op.params:
        angle = op.params[0]
        angle = angle[1:] if angle.startswith("-") else "-" + angle
        return GateOp(op.name, (angle,), op.qubits)
    return GateOp(_INVERSE.get(op.name, op.name), (), op.qubits)


def _phase(value: Elt, controls, k, ops):
    if value == Elt.one(k):
        return
    if not controls:  # global phase: cancels under rho -> U rho U^dag
        return
    turn = turn_of(value)
    if turn is None:
        raise _Refuse()
    if len(controls) <= 2:
        ops.append(phase_op(turn, tuple(controls)))
    elif len(controls) == 3 and turn == Fraction(1, 2):
        a, b, c = controls
        ops += [GateOp("h", (), (c,)), GateOp("ccx", (), (a, b, c)), GateOp("h", (), (c,))]
    else:
        raise _Refuse()


def _direct(m, wires, controls, k, ops) -> bool:
    """Emit a gate (or a fixed short identity) if the node's own matrix is one we have exactly."""
    n, c = len(wires), len(controls)
    if c == 0:
        for name, params, g in gates(k).get(n, []):
            for perm in itertools.permutations(range(n)):
                if name == "swap" and perm != (0, 1):
                    continue
                if E.equal_up_to_phase(m, E.permute(g, perm)):
                    ops.append(GateOp(name, params, tuple(wires[p] for p in perm)))
                    return True
        return False

    def is_gate(name):
        return any(nm == name and m_equal(m, g) for nm, _, g in gates(k).get(n, []))

    if n == 1 and c == 1:
        for name, angle in (("x", None), ("y", None), ("z", None), ("h", None),
                            ("s", "pi/2"), ("sdg", "-pi/2"), ("t", "pi/4"), ("tdg", "-pi/4")):
            if is_gate(name):
                gate = GateOp("cu1", (angle,), (controls[0], wires[0])) if angle else GateOp("c" + name, (), (controls[0], wires[0]))
                ops.append(gate)
                return True
        for name, params, g in gates(k)[1]:
            if name == "rx" and m_equal(m, g):  # g is V or V^-1 exactly (rx itself differs by a phase)
                ctrl, t = controls[0], wires[0]
                ops += [GateOp("h", (), (t,)), GateOp("cu1", (params[0],), (ctrl, t)), GateOp("h", (), (t,))]
                return True
    if n == 1 and c == 2:
        a, b, t = controls[0], controls[1], wires[0]
        ccx = GateOp("ccx", (), (a, b, t))
        if is_gate("x"):
            ops.append(ccx)
            return True
        if is_gate("z"):  # Z = H X H
            ops += [GateOp("h", (), (t,)), ccx, GateOp("h", (), (t,))]
            return True
        if is_gate("y"):  # Y = S X S^dag
            ops += [GateOp("sdg", (), (t,)), ccx, GateOp("s", (), (t,))]
            return True
    if n == 2 and c == 1 and is_gate("swap"):
        a, (x, y) = controls[0], wires
        ops += [GateOp("cx", (), (y, x)), GateOp("ccx", (), (a, x, y)), GateOp("cx", (), (y, x))]
        return True
    return False


def _walk(term: F.Term, wires: List[int], controls: List[int], level: int, ops: List[GateOp]):
    k = max(level, 3)
    if isinstance(term, (F.Id, F._Perm)):  # identity matrices in the chosen basis order
        return
    m = _matrix(term, level)
    if E.is_identity(m):
        return
    if not wires:
        _phase(m[0][0], controls, k, ops)
        return
    if E.is_scalar(m):
        _phase(m[0][0], controls, k, ops)
        return
    if _direct(m, wires, controls, k, ops):
        return
    if isinstance(term, F.Comp):
        _walk(term.f, wires, controls, level, ops)
        _walk(term.g, wires, controls, level, ops)
    elif isinstance(term, F.Times):
        n1 = _log2(F.dim(term.left.src))
        _walk(term.left, wires[:n1], controls, level, ops)
        _walk(term.right, wires[n1:], controls, level, ops)
    elif isinstance(term, F.Plus):
        half = 1 << (len(wires) - 1)
        if F.dim(term.left.src) != half or F.dim(term.right.src) != half:
            raise _Refuse()
        tag, rest = wires[0], wires[1:]
        if not E.is_identity(_matrix(term.left, level)):
            flip = []
            _direct(gates(k)[1][0][2], [tag], [], k, flip)
            ops += flip
            _walk(term.left, rest, controls + [tag], level, ops)
            ops += flip
        _walk(term.right, rest, controls + [tag], level, ops)
    elif isinstance(term, F.Inv):
        inner: List[GateOp] = []
        _walk(term.u, wires, controls, level, inner)
        ops += [_inverse(op) for op in reversed(inner)]
    else:
        raise _Refuse()  # e.g. V under a control, or a permutation that is not a wire operation


def lower_exact(term: F.Term, wires: List[int], level: int) -> Optional[List[GateOp]]:
    """Ops on `wires` that implement R_level(term) exactly up to one global phase, or None.

    The result is re-multiplied in the exact ring and compared with R_level(term) before it is returned.
    """
    local = list(range(len(wires)))
    ops: List[GateOp] = []
    try:
        _walk(term, local, [], level, ops)
    except _Refuse:
        return None
    k = max(level, 3)
    if not E.equal_up_to_phase(ops_exact(ops, len(local), k), _matrix(term, level)):
        raise AssertionError(f"internal error: exact lowering of {F.show_term(term)} does not reproduce its matrix")
    return [GateOp(op.name, op.params, tuple(wires[q] for q in op.qubits)) for op in ops]
