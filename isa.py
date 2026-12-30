#!/usr/bin/env python
"""Command-line driver:  Source -> ANTLR frontend -> AST -> semantic analysis -> IR -> (interpreter | OpenQASM 2.0 -> Qiskit/Aer).

  python isa.py check    FILE
  python isa.py ast      FILE
  python isa.py ir       FILE [--depth M]         (--depth shows the backend-ready IR: for/while unrolled)
  python isa.py run      FILE [--state S] [--ref N] [--arg x=1] [--max-iter K] [--tol 1e-12]
  python isa.py compile  FILE [-o out.qasm] [--depth M] [--ref N] [--arg x=1] [--deferred]
  python isa.py simulate FILE [--state S] [--ref N] [--depth M] [--shots N]   (compile, run on Aer, compare with interpreter)

--simplify (ir, run, compile, simulate): first apply exact, meaning-preserving rewrites such as H;H -> nothing.

--deferred (compile, simulate): emit the literal reversible form, with every measurement at the end.

--state: product state of the qubit parameters, one character per qubit from {0,1,+,-}, or 'bell'
         (one parameter qubit entangled with one reference qubit).  Default |0...0>.
"""
from __future__ import annotations

import argparse
import sys

for _s in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page; messages contain section signs etc.
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import numpy as np

from frontend.ast_printer import dump
from frontend.parser import SyntaxDiagnostic, parse_file
from interpreter import states
from interpreter.interpreter import Interpreter, InterpreterError
from ir import nodes as N
from ir.builder import build_ir
from semantic.analyzer import SemanticError, analyze

from reversible.translate import DEFAULT_DEPTH


def frontend(path):
    prog = parse_file(path)
    info = analyze(prog)
    return prog, info, build_ir(prog, info)


def parse_state(spec, n_params, n_ref):
    if spec is None:
        return None
    if spec == "bell":
        if n_params != 1 or n_ref != 1:
            raise SystemExit("--state bell needs exactly one qubit parameter and --ref 1")
        return np.array([1, 0, 0, 1], dtype=complex) / np.sqrt(2)
    if len(spec) != n_params + n_ref:
        raise SystemExit(f"--state needs {n_params + n_ref} characters (parameter qubits then reference qubits)")
    return states.ket(spec)


def kv_args(items):
    out = {}
    for it in items or []:
        k, v = it.split("=")
        out[k] = int(v)
    return out


def n_param_qubits(ir):
    p = ir.entry_proc()
    def count(ty):
        from semantic import types as T
        if isinstance(ty, T.QubitTy):
            return 1
        if isinstance(ty, T.ProdTy):
            return count(ty.left) + count(ty.right)
        return 0
    return sum(count(t) for _, t in p.params)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "ast", "ir", "run", "compile", "simulate"])
    ap.add_argument("file")
    ap.add_argument("-o", "--output")
    ap.add_argument("--depth", type=int, default=None, help=f"while-unrolling depth m (compiler default {DEFAULT_DEPTH})")
    ap.add_argument("--max-iter", type=int, default=10000, help="interpreter: safety cap on guard evaluations per while-loop")
    ap.add_argument("--tol", type=float, default=1e-12, help="interpreter: stop a while-loop when the continuing mass is below this")
    ap.add_argument("--state")
    ap.add_argument("--ref", type=int, default=0)
    ap.add_argument("--arg", action="append")
    ap.add_argument("--simplify", action="store_true", help="apply the exact equational rewrites of ir/optimize.py before ir/run/compile/simulate")
    ap.add_argument("--exact-only", action="store_true", help="refuse regions that need the double-precision fallback (by default the fallback is allowed and always reported)")
    ap.add_argument("--deferred", action="store_true", help="compile/simulate: keep every measurement at the end (quantum controls instead of classical ifs)")
    ap.add_argument("--shots", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=1234)
    a = ap.parse_args(argv)
    try:
        prog, info, ir = frontend(a.file)
    except SyntaxDiagnostic as e:
        print(f"{a.file}:{e}", file=sys.stderr)
        return 2
    except SemanticError as e:
        for d in e.diagnostics:
            print(f"{a.file}:{d}", file=sys.stderr)
        return 2
    for w in info.warnings:
        print(f"{a.file}:{w}", file=sys.stderr)
    if a.cmd == "check":
        print(f"{a.file}: ok ({len(prog.procs)} procedure(s), entry '{info.entry}')")
        return 0
    if a.cmd == "ast":
        print(dump(prog))
        return 0
    if a.simplify:
        from ir.optimize import simplify

        ir, rewrites = simplify(ir)
        for line in rewrites:
            print(f"simplify: {line}", file=sys.stderr)
    if a.cmd == "ir":
        if a.depth is not None:
            from ir.passes import lower_ir
            ir = lower_ir(ir, a.depth)
        print(N.show_program(ir))
        return 0
    state = parse_state(a.state, n_param_qubits(ir), a.ref)
    args = kv_args(a.arg)
    if a.cmd == "run":
        it = Interpreter(ir, tol=a.tol, max_iter=a.depth if a.depth is not None else a.max_iter)
        try:
            res = it.run(args=args, state=state, n_reference=a.ref)
        except InterpreterError as e:
            print(f"run error: {e} (pass --arg NAME=0 or --arg NAME=1)" if "bit parameter" in str(e) else f"run error: {e}", file=sys.stderr)
            return 3
        print(f"total probability mass: {res.total_mass:.12f}")
        for o, p in sorted(res.distribution().items()):
            print(f"  classical outcome {o}: p = {p:.12f}")
            print(np.array2string(res.conditional_state(o), precision=4, suppress_small=True))
        for L in res.loops:
            print(f"while loop #{L.loop_id}: {L.iterations} guard evaluations, tail mass {L.tail_mass:.3e}, converged={L.converged}, E[guard evaluations]={L.expected_guard_evaluations:.6f}")
        if res.dropped_mass:
            print(f"mass dropped as numerically zero: {res.dropped_mass:.3e}")
        return 0
    from compiler.openqasm2_generator import CompileError, compile_to_openqasm2
    depth = DEFAULT_DEPTH if a.depth is None else a.depth
    try:
        q = compile_to_openqasm2(ir, depth=depth, bit_args=args, n_reference=a.ref, allow_numeric=not a.exact_only, deferred=a.deferred)
    except CompileError as e:
        print(f"compile error: {e}", file=sys.stderr)
        return 3
    if not q.exact:
        print("note: some FQC regions were lowered numerically (double-precision angles, error < 1e-12); use --exact-only to refuse them", file=sys.stderr)
    if a.cmd == "compile":
        if a.output:
            open(a.output, "w", encoding="utf-8", newline="\n").write(q.text)
            print(f"wrote {a.output} ({q.n_slots} qubit slot(s), depth {depth}, exact lowering: {q.exact})")
        else:
            print(q.text)
        return 0
    from qiskit_integration.equivalence import compare
    try:
        rep = compare(ir, state, a.ref, depth=depth, shots=a.shots, seed=a.seed, bit_args=args, prog=q)
    except Exception as e:
        if type(e).__name__ != "CircuitTooWideForTarget":
            raise
        hint = "lower --depth or drop --deferred" if a.deferred else "lower --depth"
        print(f"simulate error: the circuit has {q.n_slots + q.n_reference} qubits, too many for Aer; {hint}", file=sys.stderr)
        return 3
    print(rep.summary())
    return 0 if rep.ok else 1


if __name__ == "__main__":
    from tools.static_size import run  # adds size parameters: proc f[n](...) with --arg n=4
    sys.exit(run(sys.modules[__name__]))
