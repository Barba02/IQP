"""Generate docs/examples.md: for every example the source, semantics, AST, IR, OpenQASM 2.0, Qiskit circuit,
simulation results and the interpreter-vs-Aer comparison.   Run from the project root:  python tools/make_examples_report.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

from compiler.openqasm2_generator import compile_to_openqasm2
from ir.passes import lower_ir
from frontend.ast_printer import dump
from frontend.parser import parse_file
from interpreter import states
from interpreter.interpreter import Interpreter
from ir import nodes as N
from ir.builder import build_ir
from qiskit_integration.equivalence import compare
from qiskit_integration.simulator import simulate
from semantic.analyzer import analyze

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BELL = np.array([1, 0, 0, 1]) / np.sqrt(2)
rng = np.random.default_rng(5)
psi = np.array([0.6, 0.8j])

# name, input state, n_reference, depth, semantics paragraph, paper reference
EXAMPLES = [
    ("dephase", states.ket("+"), 0, 4, "Measurement-controlled dephasing.  A fresh qubit is put in |+>, measured, and the result controls a Z on the input.  Denotation: rho -> 1/2 rho + 1/2 Z rho Z.  Run on |+> it yields I/2; run with an entangled reference qubit it destroys the off-diagonal terms of the joint state.", "§10"),
    ("bell", None, 0, 4, "Pure unitary program with a two-qubit FQC region (CX, defined from V, zeta and the structural combinators).", "§8"),
    ("for_hadamard", states.ket("0"), 0, 4, "Counted loop f^3 with f = H.  Exactly unrolled by the compiler (§14.3); the interpreter iterates it.", "§14.1"),
    ("classical_result", states.ket("+"), 0, 4, "Classical constants joined from the two branches of a case and returned next to a qubit.", "§6.3"),
    ("nested_if", np.kron(states.ket("+"), states.ket("+")), 0, 4, "Case inside a case.  OpenQASM 2.0 tests one register against an integer, so the compiler materialises a flag register for the conjunction.", "§6.3"),
    ("teleport", psi, 0, 4, "Teleportation with measurement feed-forward; denotes the identity channel.", "§6.3, §10"),
    ("fair_coin_while", None, 0, 3, "Example 21.3: while (measure(H|0>)) { }.  L_m = (1 - 2^-m) * id on unit; the cut-off mass is 2^-m.  The interpreter's loop controller runs to tail mass < 1e-12; the compiler emits the approximant L_m.", "§21.3, §17"),
    ("rus_hadamard", states.ket("0"), 0, 5, "Measured loop carrying a data qubit: each guard evaluation flips a fair coin; outcome 1 applies H and loops.  The output is the mixture 2/3 |0><0| + 1/3 |+><+|.  Shows the loop-carried state of the loop formalism.", "§15"),
    ("exit_now", None, 0, 3, "Example 21.2: the guard prepares |0>, the loop exits immediately, L = id.", "§21.2"),
    ("diverge", None, 0, 3, "Example 21.1: the guard prepares |1>, the loop never exits, L = 0.  The interpreter reports tail mass 1 (it needs its safety cap); the compiled circuit sets the cut-off register on every shot.", "§21.1"),
    ("loop_in_for", None, 0, 3, "A measured loop inside a counted loop (the two loops run in sequence).", "§14, §15"),
]


def fence(text, lang=""):
    return f"```{lang}\n{text.rstrip()}\n```\n"


def fmt_dm(m):
    return np.array2string(np.round(m, 4), precision=4, suppress_small=True)


out = ["# Example report\n", "For each core example this report shows the source, the AST, the IR, the generated OpenQASM 2.0, the circuit, the results of the reference interpreter and of Qiskit Aer, and their comparison.  The output formats are explained in the README; the constructs in [language-reference.md](language-reference.md), [semantics.md](semantics.md) and [openqasm-translation.md](openqasm-translation.md).\n", "This file is generated.  To regenerate it, run `python tools/make_examples_report.py`.  Simulation settings: Qiskit Aer, 20000 shots, seed 1234.\n"]
for name, state, nref, depth, sem, ref in EXAMPLES:
    path = os.path.join(ROOT, "examples", name + ".isa")
    src = open(path, encoding="utf-8").read()
    prog = parse_file(path)
    ir = build_ir(prog, analyze(prog))
    out += [f"\n## {name}\n", f"Paper reference: {ref}.  Unrolling depth m = {depth} (relevant to `while` loops only).\n", f"**Semantics.** {sem}\n", "### Source\n", fence(src), "### AST\n", fence(dump(prog)), "### IR\n", fence(N.show_program(ir))]
    lowered = lower_ir(ir, depth)
    if any(k in N.show_program(ir) for k in ("for[", "while ")):
        out += [f"### Backend IR (for unrolled, while unrolled to m = {depth})\n", fence(N.show_program(lowered)[:6000] + ("\n... (truncated)" if len(N.show_program(lowered)) > 6000 else ""))]
    q = compile_to_openqasm2(ir, depth=depth, n_reference=nref)
    out += ["### OpenQASM 2.0\n", fence(q.text, "qasm"), f"Gate lowering exact: {q.exact}.  Qubit slots: {q.n_slots}.  Cut-off registers: {q.cutoff_regs or 'none'}.\n"]
    res = simulate(q, state, shots=20000)
    out += ["### Qiskit circuit\n", fence(str(res.circuit.draw(output="text", fold=150)).split("\nrho")[0][:7000])]
    ref_res = Interpreter(ir, max_iter=depth).run(state=state, n_reference=nref)
    lines = [f"interpreter (loop controller capped at m = {depth}):", f"  total mass {ref_res.total_mass:.6f}"]
    for o, p in sorted(ref_res.distribution().items()):
        lines.append(f"  outcome {o}: p = {p:.6f}")
    for L in ref_res.loops:
        lines.append(f"  while #{L.loop_id}: guard evaluations {L.iterations}, tail mass s_m = {L.tail_mass:.6f}, cut-off at guard = {L.guard_cutoff_mass:.6f}")
    if ref_res.blocks and ref_res.n_returned + ref_res.n_reference:
        lines.append("  unconditional state of the returned qubits:\n" + fmt_dm(ref_res.unconditional_state()))
    lines += ["", f"Aer ({res.shots} shots):", f"  cut-off fraction {res.cutoff_mass:.4f}"]
    for o, p in sorted(res.distribution().items()):
        lines.append(f"  outcome {o}: frequency {p:.4f}")
    if res.blocks:
        lines.append("  estimated unconditional state of the returned qubits:\n" + fmt_dm(res.unconditional_state()))
    rep = compare(ir, state, nref, depth=depth, shots=20000, prog=q, compiled=res)
    out += ["### Results\n", fence("\n".join(lines)), "### Equivalence check\n", fence(rep.summary())]

from reversible.translate import DEFAULT_DEPTH
rows = ["| example | qubit slots | QASM lines | classical registers | TV distance | chi2 p | equivalent |", "|---|---|---|---|---|---|---|"]
for name, state, nref, _d, _s, _r in EXAMPLES:
    path = os.path.join(ROOT, "examples", name + ".isa")
    prog = parse_file(path)
    ir = build_ir(prog, analyze(prog))
    if "while" not in open(path, encoding="utf-8").read():
        continue
    q = compile_to_openqasm2(ir, depth=DEFAULT_DEPTH, n_reference=nref)
    res = simulate(q, state, shots=20000, seed=1234)
    rep = compare(ir, state, nref, depth=DEFAULT_DEPTH, shots=20000, prog=q, compiled=res)
    rows.append(f"| {name} | {q.n_slots} | {len(q.text.splitlines())} | {len(q.cregs)} | {rep.tv_distance:.4f} | {rep.chi2_pvalue:.3f} | {rep.ok} |")
out += [f"\n## Loop examples at the default depth m = {DEFAULT_DEPTH}\n", "The loop examples compiled at the default unrolling depth and compared with the reference interpreter.\n", "\n".join(rows) + "\n"]
dest = os.path.join(ROOT, "docs", "examples.md")
open(dest, "w", encoding="utf-8").write("\n".join(out))
print("wrote", dest, sum(len(x) for x in out), "characters")
