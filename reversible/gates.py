"""Controlled generators: the flat form of a reversible program.

A program is a list of gates, applied left to right.  Each gate is a generator of Free Quantum
Computing (Carette, Heunen, Kaarsgaard, Ross, Sabry) under the positive/negative control operators
C1/C0 of One Rig (Heunen, Kaarsgaard, Lemonnier):

    V      the square root of NOT                        (FQC generator)
    X      sigma_+ on 1 + 1                              (symmetry)
    SWAP   sigma_x on 2 x 2                              (symmetry)
    P(t)   the scalar e^(2 pi i t), t a dyadic fraction  (power of the FQC generator zeta_k)

A controlled scalar is a phase: C1(zeta) = id_1 + zeta = the gate S, T, ...
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import FrozenSet, List, Tuple

from fqc import terms as F

Controls = FrozenSet[Tuple[int, int]]  # {(wire, value the wire must have)}


@dataclass(frozen=True)
class Gate:
    kind: str  # 'V' | 'X' | 'SWAP' | 'P'
    targets: Tuple[int, ...] = ()
    controls: Controls = frozenset()
    turn: Fraction = Fraction(0)  # P only: the phase, as a fraction of a full turn

    def show(self) -> str:
        ctl = " ".join(f"C{v}[q{w}]" for w, v in sorted(self.controls))
        body = f"phase({self.turn.numerator},{self.turn.denominator.bit_length() - 1})" if self.kind == "P" \
            else f"{self.kind} " + " ".join(f"q{w}" for w in self.targets)
        return f"{ctl} {body}".strip()


def phase(turn, controls: Controls = frozenset()) -> Gate:
    return Gate("P", (), frozenset(controls), Fraction(turn) % 1)


# --------------------------------------------------------------- gate list -> one FQC term
def _register(n: int) -> F.FType:
    """The right-nested tensor 2 x (2 x ... x 2) of n qubits (n >= 1); 1 for n = 0."""
    if n == 0:
        return F.ONE
    t = F.TWO
    for _ in range(n - 1):
        t = F.Tensor(F.TWO, t)
    return t


def _on_front(g: F.Term, width: int, n: int) -> F.Term:
    """g acts on the first `width` (1 or 2) of n qubits."""
    if width == 1:
        return g if n == 1 else F.Times(g, F.Id(_register(n - 1)))
    if n == 2:
        return g
    rest = _register(n - 2)
    assoc = F.AssocTimes(F.TWO, F.TWO, rest)
    return F.compose(assoc, F.Times(g, F.Id(rest)), F.Inv(assoc))


def _shift(g: F.Term, pos: int, n: int) -> F.Term:
    """g (a term on n - pos qubits) acting on qubits pos..n-1 of n."""
    for _ in range(pos):
        g = F.Times(F.Id(F.TWO), g)
    return g


def _adjacent_swap(i: int, n: int) -> F.Term:
    return _shift(_on_front(F.SwapTimes(F.TWO, F.TWO), 2, n - i), i, n)


def gate_term(g: Gate, n: int) -> F.Term:
    """The FQC term (on an n-qubit register) denoting one controlled generator."""
    controls = sorted(g.controls)
    front = [w for w, _ in controls] + list(g.targets)
    order = list(range(n))  # order[position] = wire currently there
    swaps: List[F.Term] = []
    for pos, wire in enumerate(front):
        for j in range(order.index(wire), pos, -1):
            order[j - 1], order[j] = order[j], order[j - 1]
            swaps.append(_adjacent_swap(j - 1, n))
    m = len(controls)
    rest = n - m
    if g.kind == "P":
        a, d = g.turn.numerator, g.turn.denominator.bit_length() - 1
        body = F.scalar(a, d, _register(rest))
    else:
        base = {"V": F.V(), "X": F.X(), "SWAP": F.SwapTimes(F.TWO, F.TWO)}[g.kind]
        body = _on_front(base, len(g.targets), rest)
    innermost = m - 1
    if g.kind == "P" and rest == 0 and m:  # C1(zeta) on the last wire is id_1 + zeta
        wire, val = controls[innermost]
        z = F.Phase(a, d)
        body = F.Plus(F.Id(F.ONE), z) if val else F.Plus(z, F.Id(F.ONE))
        innermost -= 1
    for i in range(innermost, -1, -1):
        wire, val = controls[i]
        body = F.ctrl(body)
        if val == 0:  # C0 f = (X x id) C1 f (X x id)   (One Rig, colour change)
            flip = _on_front(F.X(), 1, n - i)
            body = F.compose(flip, body, flip)
    term = body
    for s in reversed(swaps):  # move the wires to the front first (swaps[0] acts first)
        term = F.Comp(term, s)
    for s in reversed(swaps):  # then restore them, undoing the last swap first
        term = F.Comp(F.Inv(s), term)
    return term


def program_term(gates: List[Gate], n: int) -> F.Term:
    term: F.Term = F.Id(_register(n))
    for g in gates:
        term = F.Comp(gate_term(g, n), term)
    return term
