"""IR -> backend-ready IR.  The same IR the interpreter runs is transformed by semantics-preserving
passes (for-unrolling is exact; while-unrolling denotes the approximant L_m, §17) so that only
let / new / unitary / measure / discard / case / bottom remain."""
from __future__ import annotations

import functools
import sys
import threading

from ir import nodes as N
from ir.passes import fold_constants, unroll_for, unroll_while

DEFAULT_DEPTH = 32  # D2/D9: default unrolling depth (user asked for a much deeper default than the initial 8); cut-off mass of the fair-coin loop is 2^-32 ~ 2.3e-10


def deep_recursion(fn):
    """The passes and the code generator recurse once per nested `let`; unrolled programs on many
    qubits nest far deeper than Python's default limit, so run them in a thread with a big stack."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if threading.current_thread().name == "deep":
            return fn(*args, **kwargs)
        box = {}

        def work():
            try:
                box["value"] = fn(*args, **kwargs)
            except BaseException as e:  # re-raised in the caller
                box["error"] = e

        old_limit, old_stack = sys.getrecursionlimit(), threading.stack_size()
        sys.setrecursionlimit(200_000)
        threading.stack_size(255 * 1024 * 1024)  # Windows rejects 256 MiB and above
        try:
            t = threading.Thread(target=work, name="deep")
            t.start()
            t.join()
        finally:
            threading.stack_size(old_stack)
            sys.setrecursionlimit(old_limit)
        if "error" in box:
            raise box["error"]
        return box["value"]

    return wrapper


@deep_recursion
def lower_ir(ir: N.IRProgram, depth: int = DEFAULT_DEPTH) -> N.IRProgram:
    if depth < 1:
        raise ValueError("while-unrolling depth must be >= 1")
    procs = [N.IRProc(p.name, p.params, p.ret, fold_constants(unroll_while(unroll_for(p.body), depth))) for p in ir.procs]
    return N.IRProgram(procs, ir.entry)
