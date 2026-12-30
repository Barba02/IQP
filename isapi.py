"""Compile an ISA program to a reversible program in Free Quantum Computing form.

  python isapi.py FILE [--depth M] [--arg n=4] [--no-simplify] [--term] [--check]

The output is  new ; u ; measure/discard  where u is reversible (see reversible/translate.py).
No matrices, Qiskit or OpenQASM are involved in producing it.
  --term    also print u as one FQC term
  --check   compare the output against the reference interpreter on random input states
  --equiv OTHER   decide exactly whether FILE and OTHER denote the same quantum channel
                  (exit code 0: equivalent, 1: not equivalent; loops are compared at --depth)
"""
from __future__ import annotations

import argparse
import re
import sys

from frontend.parser import SyntaxDiagnostic, parse_file
from frontend.static_parser import parse_static
from ir.builder import build_ir
from semantic.analyzer import SemanticError, analyze
from semantic.static_elab import expand

from ir.passes import deep_recursion, lower_ir
from reversible.translate import DEFAULT_DEPTH
from fqc import terms as F
from reversible.gates import program_term
from reversible.rewrite import simplify
from reversible.translate import C, Q, TranslationError, translate

_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_SIZED_PROC = re.compile(r"\bproc\s+[A-Za-z_]\w*\s*\[")


for _s in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def load(path: str, sizes: dict):
    with open(path, encoding="utf-8") as f:
        source = f.read()
    sized = _SIZED_PROC.search(_COMMENT.sub(" ", source))
    prog = expand(parse_static(source), sizes) if sized else parse_file(path)
    info = analyze(prog)
    return build_ir(prog, info)


def show_value(v) -> str:
    if isinstance(v, Q):
        return f"q{v.wire}"
    if isinstance(v, C):
        return str(v.const) if v.wire is None else f"measure q{v.wire}"
    return "(" + ", ".join(show_value(x) for x in v) + ")"


def report(p, gates_before: int, stats) -> str:
    fresh = [w for w in range(p.n_wires) if w not in p.inputs]
    kept = {q.wire for q in p.leaves(Q)} | {c.wire for c in p.leaves(C) if c.wire is not None} | set(p.cut_flags)
    lines = [
        f"inputs : {' '.join(f'q{w}' for w in p.inputs) or '-'}",
        f"new    : {' '.join(f'q{w}' for w in fresh) or '-'}",
        f"reversible program ({len(p.gates)} gates, {gates_before} before simplification):",
        *(f"  {g.show()}" for g in p.gates),
        f"result : {show_value(p.result)}",
        f"discard: {' '.join(f'q{w}' for w in range(p.n_wires) if w not in kept) or '-'}",
    ]
    if p.cut_flags:
        lines.append(f"cut off: runs with any of {' '.join(f'q{w}' for w in p.cut_flags)} set exceeded the while depth")
    if stats:
        lines.append("equations used: " + ", ".join(f"{k} x{v}" for k, v in sorted(stats.items())))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--depth", type=int, default=DEFAULT_DEPTH, help="while-unrolling depth")
    ap.add_argument("--arg", action="append", default=[])
    ap.add_argument("--no-simplify", action="store_true")
    ap.add_argument("--term", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--equiv", metavar="OTHER")
    a = ap.parse_args(argv)
    try:
        args = {k: int(v) for k, v in (item.split("=") for item in a.arg)}
        ir = load(a.file, args)
        if a.equiv:
            from reversible.equivalence import equivalent

            same = equivalent(ir, load(a.equiv, args), a.depth, args)
            print(f"{a.file} and {a.equiv}: {'equivalent' if same else 'NOT equivalent'} (exact, while depth {a.depth})")
            return 0 if same else 1
        p = translate(ir, a.depth, args)
    except SyntaxDiagnostic as e:
        print(f"{a.file}:{e}", file=sys.stderr)
        return 2
    except SemanticError as e:
        for d in e.diagnostics:
            print(f"{a.file}:{d}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except TranslationError as e:
        print(f"compile error: {e}", file=sys.stderr)
        return 3
    before, stats = len(p.gates), None
    if not a.no_simplify:
        p, stats = simplify(p)
    print(report(p, before, stats))
    if a.term:
        print("term   : " + deep_recursion(lambda: F.show_term(program_term(p.gates, p.n_wires)))())
    if a.check:
        from reversible.check import max_difference

        err = max_difference(ir, p, a.depth, args)
        print(f"check  : largest difference from the reference interpreter = {err:.1e}")
        return 0 if err < 1e-9 else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
