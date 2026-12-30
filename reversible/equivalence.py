"""Do two programs denote the same quantum channel?  Decided exactly, with no floating point.

For each classical outcome o the Choi matrix J_o of the reversible form  new ; u ; measure/discard  is computed
in Z[1/2][zeta_k]: u is run on every basis input, and the wires that are not returned are traced out.  Two
programs are equivalent iff their J_o agree for every o.  This is the semantic side of FQC Theorem 5
(equality in Split(LR(Pi_k)) is equality of channels): it decides equality, it does not produce a derivation.

Loops are compared as their approximants at the given depth.  Cost grows as 2^(number of wires).
"""
from __future__ import annotations

from fractions import Fraction
from typing import Dict, Tuple

from ir.passes import deep_recursion
from fqc.ring import Elt
from ir import nodes as N

from .translate import C, Program, Q

HALF = Fraction(1, 2)


def level_of(*programs: Program) -> int:
    return max([3] + [g.turn.denominator.bit_length() - 1 for p in programs for g in p.gates if g.kind == "P"])


def _apply(state: dict, g, k: int) -> dict:
    out: dict = {}

    def add(basis, amp):
        total = out[basis] + amp if basis in out else amp
        if total.is_zero():
            out.pop(basis, None)
        else:
            out[basis] = total

    one, i = Elt.one(k), Elt.zeta_pow(k, 1 << (k - 2))
    stay, flip = (one + i) * HALF, (one - i) * HALF
    factor = Elt.zeta_pow(k, int(g.turn * (1 << k))) if g.kind == "P" else None
    for basis, amp in state.items():
        if any((basis >> w) & 1 != v for w, v in g.controls):
            add(basis, amp)
        elif g.kind == "P":
            add(basis, amp * factor)
        elif g.kind == "X":
            add(basis ^ (1 << g.targets[0]), amp)
        elif g.kind == "V":
            add(basis, amp * stay)
            add(basis ^ (1 << g.targets[0]), amp * flip)
        else:  # SWAP
            a, b = g.targets
            if (basis >> a) & 1 != (basis >> b) & 1:
                basis ^= (1 << a) | (1 << b)
            add(basis, amp)
    return out


def choi(p: Program, k: int) -> Dict[tuple, Dict[Tuple, Elt]]:
    """outcome -> {((out, in), (out', in')): entry}, zero entries omitted."""
    outputs = [q.wire for q in p.leaves(Q)]
    keep = sum(1 << w for w in outputs)
    vectors: dict = {}  # (outcome, environment) -> {(out, in): amplitude}
    for index in range(1 << len(p.inputs)):
        n_in = len(p.inputs)
        state = {sum(((index >> (n_in - 1 - i)) & 1) << w for i, w in enumerate(p.inputs)): Elt.one(k)}
        for g in p.gates:
            state = _apply(state, g, k)
        for basis, amp in state.items():
            if any((basis >> f) & 1 for f in p.cut_flags):
                continue
            outcome = tuple(c.const if c.wire is None else (basis >> c.wire) & 1 for c in p.leaves(C))
            out = 0
            for w in outputs:
                out = 2 * out + ((basis >> w) & 1)
            vec = vectors.setdefault((outcome, basis & ~keep), {})
            vec[out, index] = vec[out, index] + amp if (out, index) in vec else amp
    result: dict = {}
    for (outcome, _), vec in vectors.items():
        block = result.setdefault(outcome, {})
        for a, x in vec.items():
            for b, y in vec.items():
                entry = x * y.conj()
                if (a, b) in block:
                    entry = block[a, b] + entry
                block[a, b] = entry
    cleaned = {o: {key: v for key, v in block.items() if not v.is_zero()} for o, block in result.items()}
    return {o: block for o, block in cleaned.items() if block}


def interface(ir: N.IRProgram):
    proc = ir.entry_proc()
    return [ty for _, ty in proc.params], proc.ret


@deep_recursion
def equivalent(ir_a: N.IRProgram, ir_b: N.IRProgram, depth: int = 8, bit_args=None) -> bool:
    from .translate import translate

    if interface(ir_a) != interface(ir_b):
        return False
    p, q = translate(ir_a, depth, bit_args), translate(ir_b, depth, bit_args)
    k = level_of(p, q)
    return choi(p, k) == choi(q, k)
