"""Learning lab: look inside every stage of the pipeline.

    python tools/lab.py tokens  FILE            lexer output (token type, text, position)
    python tools/lab.py tree    FILE            ANTLR parse tree (concrete syntax tree)
    python tools/lab.py stages  FILE            AST -> IR -> backend IR -> OpenQASM, one after the other
    python tools/lab.py trace   FILE [--state +] [--max-iter N]
                                                step-by-step interpreter trace: branches and probability mass after every IR node

Instead of FILE you can pass  -e "proc f(q : qubit) -> qubit { ... }"  to try a snippet without creating a file.

From a Python prompt:   >>> from tools.lab import *     (see the helper functions at the bottom)
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import numpy as np

from antlr4 import CommonTokenStream, InputStream
from compiler.openqasm2_generator import compile_to_openqasm2
from compiler.pipeline import DEFAULT_DEPTH, lower_ir
from frontend.ast_printer import dump
from frontend.generated.IsaLexer import IsaLexer
from frontend.generated.IsaParser import IsaParser
from frontend.parser import parse
from interpreter import states
from interpreter.interpreter import Interpreter
from ir import nodes as N
from ir.builder import build_ir
from semantic.analyzer import analyze


# ---------------------------------------------------------------- helper functions for a Python prompt
def ir_of(src: str) -> N.IRProgram:
    """source text -> IR (parse, analyse, build)."""
    p = parse(src)
    return build_ir(p, analyze(p))


def run(src: str, state: str | None = None, max_iter: int = 10000, n_reference: int = 0, **kw):
    """Interpret a program.  state: e.g. '+' or '01' (see interpreter.states.ket), or None for |0..0>."""
    ir = ir_of(src)
    st = None if state is None else states.ket(state)
    return Interpreter(ir, max_iter=max_iter).run(state=st, n_reference=n_reference, **kw)


def qasm(src: str, depth: int = DEFAULT_DEPTH) -> str:
    return compile_to_openqasm2(ir_of(src), depth=depth).text


def show(res) -> None:
    """Pretty-print an interpreter Result."""
    print(f"total mass {res.total_mass:.12f}")
    for o, p in sorted(res.distribution().items()):
        print(f"  classical outcome {o}: p = {p:.6f}")
        if res.n_returned + res.n_reference:
            print(np.array2string(np.round(res.conditional_state(o), 4), suppress_small=True))
    for L in res.loops:
        print(f"  while #{L.loop_id}: {L.iterations} guard evaluations, tail mass {L.tail_mass:.3e}, converged={L.converged}")


# ---------------------------------------------------------------- tokens / tree
def tokens(src: str) -> None:
    lx = IsaLexer(InputStream(src))
    for t in lx.getAllTokens():
        rule = lx.ruleNames[t.type - 1]  # token type n is lexer rule n-1
        name = "keyword/punct" if rule.startswith("T__") else rule
        print(f"{t.line}:{t.column + 1:<3} {name:<12} {t.text!r}")


def tree(src: str) -> None:
    parser = IsaParser(CommonTokenStream(IsaLexer(InputStream(src))))
    t = parser.program()

    def walk(n, ind=0):
        if hasattr(n, "getRuleIndex"):
            label = type(n).__name__.replace("Context", "")
            kids = list(n.getChildren()) if n.getChildCount() else []
            if len(kids) == 1 and not hasattr(kids[0], "getRuleIndex"):
                print("  " * ind + f"{label}  {kids[0].getText()!r}")
                return
            print("  " * ind + label)
            for c in kids:
                walk(c, ind + 1)
        else:
            print("  " * ind + repr(n.getText()))
    walk(t)


# ---------------------------------------------------------------- stages
def stages(src: str, depth: int = 3) -> None:
    prog = parse(src)
    print("=== 1. AST (frontend/ast_nodes.py; independent of ANTLR) ===")
    print(dump(prog))
    info = analyze(prog)
    print("\n=== 2. semantic analysis: passed (types, linearity, loop rules) ===")
    ir = build_ir(prog, info)
    print("\n=== 3. IR (ir/nodes.py): let-bound, one fresh name per binding, `case` instead of if ===")
    print(N.show_program(ir))
    lowered = lower_ir(ir, depth)
    if "while" in src or "for[" in src:
        print(f"\n=== 4. backend IR: for unrolled exactly, while unrolled to depth m={depth} ===")
        print(N.show_program(lowered))
    q = compile_to_openqasm2(ir, depth=depth)
    print(f"\n=== 5. OpenQASM 2.0 ({q.n_slots} qubit slots, depth m={depth}) ===")
    print(q.text)


# ---------------------------------------------------------------- interpreter trace
def trace(src: str, state: str | None = None, max_iter: int = 10000) -> None:
    ir = ir_of(src)
    it = Interpreter(ir, max_iter=max_iter)
    orig = it.exec
    depth = [0]

    def label(t):
        text = N.show_term(t).strip().splitlines()[0]
        return type(t).__name__ + ("" if isinstance(t, N.Let) else "  " + text)

    def wrapped(t, bs, live):
        if isinstance(t, N.Let):  # a Let is just sequencing; its parts are traced as they run
            return orig(t, bs, live)
        before = sum(b.mass for b in bs)
        print("  " * depth[0] + f"> {label(t)}    in: {len(bs)} branch(es), mass {before:.6f}")
        depth[0] += 1
        out = orig(t, bs, live)
        depth[0] -= 1
        after = sum(b.mass for b in out)
        if not isinstance(t, N.Return):
            print("  " * depth[0] + f"< out: {len(out)} branch(es), mass {after:.6f}")
        return out

    it.exec = wrapped
    st = None if state is None else states.ket(state)
    res = it.run(state=st)
    print()
    show(res)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["tokens", "tree", "stages", "trace"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("-e", "--expr", help="source text instead of a file")
    ap.add_argument("--state")
    ap.add_argument("--depth", type=int, default=3)
    ap.add_argument("--max-iter", type=int, default=10000)
    a = ap.parse_args(argv)
    if a.expr is not None:
        src = a.expr
    elif a.file:
        src = open(a.file, encoding="utf-8").read()
    else:
        ap.error("give FILE or -e SOURCE")
    if a.cmd == "tokens":
        tokens(src)
    elif a.cmd == "tree":
        tree(src)
    elif a.cmd == "stages":
        stages(src, a.depth)
    else:
        trace(src, a.state, a.max_iter)


if __name__ == "__main__":
    main()
