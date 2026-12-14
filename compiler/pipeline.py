"""IR -> backend-ready IR.  The same IR the interpreter runs is transformed by semantics-preserving
passes (for-unrolling is exact; while-unrolling denotes the approximant L_m, §17) so that only
let / new / unitary / measure / discard / case / bottom remain."""
from __future__ import annotations

from ir import nodes as N
from ir.passes import fold_constants, unroll_for, unroll_while

DEFAULT_DEPTH = 32  # D2/D9: default unrolling depth (user asked for a much deeper default than the initial 8); cut-off mass of the fair-coin loop is 2^-32 ~ 2.3e-10


def lower_ir(ir: N.IRProgram, depth: int = DEFAULT_DEPTH) -> N.IRProgram:
    if depth < 1:
        raise ValueError("while-unrolling depth must be >= 1")
    procs = [N.IRProc(p.name, p.params, p.ret, fold_constants(unroll_while(unroll_for(p.body), depth))) for p in ir.procs]
    return N.IRProgram(procs, ir.entry)
