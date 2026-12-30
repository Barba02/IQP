"""Simplification of a reversible program by equations from the papers -- no matrices involved.

  name              equation                                   source
  vv                V V = X                                    FQC (1)
  involution        X X = id,  SWAP SWAP = id                  symmetry
  phase-sum         zeta^a zeta^b = zeta^(a+b),  zeta^(2^k)=1  FQC (3)
  complementarity   C0 f ; C1 f = id + f                       One Rig (e)
  colour-change     X ; C_v f ; X = C_(1-v) f                  One Rig (d), naturality of sigma_+
  vzv               V Z V = i Z                                derived in Pi_2 (complete for D[i], FQC Thm. 2)
  discard           discard o u = discard                      FQC measurement axioms (C), (B)
  commutation       C0 f, C1 g commute (One Rig (f)); bifunctoriality; diagonal phases commute

Every rule is checked in the exact ring by tests/test_reversible.py.
This rewrite system is terminating (each step lowers the gate count) but NOT complete: two
equal programs need not reach the same gate list.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
from typing import List, Optional

from .gates import Gate, phase
from .translate import C, Program, Q

HALF, QUARTER = Fraction(1, 2), Fraction(1, 4)


def commute(g: Gate, h: Gate) -> bool:
    gc, hc = dict(g.controls), dict(h.controls)
    if any(hc.get(w, v) != v and w not in g.targets and w not in h.targets for w, v in gc.items()):
        return True  # orthogonal controls
    if g.kind == "P" and h.kind == "P":
        return True
    if g.targets == h.targets and {g.kind, h.kind} <= {"V", "X"} and not set(g.targets) & (set(gc) | set(hc)):
        return True  # X = V^2 commutes with V
    return not (set(g.targets) & (set(h.targets) | set(hc))) and not (set(h.targets) & set(gc))


def combine(g: Gate, h: Gate):
    """Replace two (commutable-to-adjacent) gates by fewer; returns (gates, rule) or None."""
    if g.kind != h.kind or g.targets != h.targets or (g.kind == "SWAP" and set(g.targets) != set(h.targets)):
        return None
    if g.controls == h.controls:
        if g.kind == "V":
            return [Gate("X", g.targets, g.controls)], "vv"
        if g.kind == "P":
            total = (g.turn + h.turn) % 1
            return ([phase(total, g.controls)] if total else []), "phase-sum"
        return [], "involution"
    diff = g.controls ^ h.controls
    if len(diff) == 2 and len({w for w, _ in diff}) == 1 and g.turn == h.turn:
        return [Gate(g.kind, g.targets, g.controls & h.controls, g.turn)], "complementarity"
    return None


def _reach(gates: List[Gate], i: int, j: int) -> bool:
    """Can gate j be moved left until it is adjacent to gate i?"""
    return all(commute(gates[m], gates[j]) for m in range(i + 1, j))


def _pairs(gates: List[Gate], stats: Counter) -> bool:
    for i, g in enumerate(gates):
        for j in range(i + 1, len(gates)):
            r = combine(g, gates[j])
            if r and _reach(gates, i, j):
                new, rule = r
                del gates[j]
                gates[i : i + 1] = new
                stats[rule] += 1
                return True
    return False


def _colour_change(gates: List[Gate], stats: Counter) -> bool:
    for i, x in enumerate(gates):
        if x.kind != "X":
            continue
        t = x.targets[0]
        for j in range(i + 1, len(gates)):
            if gates[j] != x:
                continue
            block = gates[i + 1 : j]
            moved = []
            for g in block:
                if commute(x, g):
                    moved.append(g)
                    continue
                c = dict(g.controls)
                if t in c and t not in g.targets and x.controls <= {p for p in g.controls if p[0] != t}:
                    moved.append(Gate(g.kind, g.targets, frozenset({(w, 1 - v if w == t else v) for w, v in g.controls}), g.turn))
                    continue
                break
            else:
                gates[i : j + 1] = moved
                stats["colour-change"] += 1
                return True
    return False


def _vzv(gates: List[Gate], stats: Counter) -> bool:
    for i, v in enumerate(gates):
        if v.kind != "V":
            continue
        z = phase(HALF, v.controls | {(v.targets[0], 1)})
        for j in range(i + 1, len(gates) - 1):
            if gates[j] == z and all(commute(gates[m], v) for m in range(i + 1, j)):
                for k in range(j + 1, len(gates)):
                    if gates[k] == v and all(commute(gates[m], v) for m in range(j + 1, k)):
                        gates[i : k + 1] = gates[i + 1 : j] + [z, phase(QUARTER, v.controls)] + gates[j + 1 : k]
                        stats["vzv"] += 1
                        return True
    return False


def _discard(p: Program, gates: List[Gate], origin: List[int], stats: Counter) -> bool:
    """A gate acting only inside the traced-out wires cannot be observed."""
    outputs_q = {q.wire for q in p.leaves(Q)}
    read = outputs_q | {c.wire for c in p.leaves(C) if c.wire is not None} | set(p.cut_flags)
    used = set()  # wires touched by later gates that we keep
    for i in range(len(gates) - 1, -1, -1):
        g = gates[i]
        ctl = {w for w, _ in g.controls}
        dead = not set(g.targets) & (read | used) and g.targets
        for w in ctl:
            m = p.measured.get(w)
            dephased = m is not None and m[0] <= origin[i] and m[1] <= g.controls
            dead = dead and (dephased or (w not in outputs_q and w not in used))
        if dead:
            del gates[i], origin[i]
            stats["discard"] += 1
            return True
        used |= set(g.targets) | ctl
    return False


def simplify(p: Program):
    """Returns (simplified program, how often each rule was used)."""
    stats: Counter = Counter()
    gates = list(p.gates)
    # discard first, while gate positions still line up with the measurement positions
    origin = list(range(len(gates)))
    while _discard(p, gates, origin, stats):
        pass
    while _pairs(gates, stats) or _colour_change(gates, stats) or _vzv(gates, stats):
        pass
    return Program(p.n_wires, p.inputs, gates, p.result, p.cut_flags, p.measured), stats
