# ISA compiler and reference interpreter

Prototype for "Design and Implementation of a Compiler and Interpreter for a Quantum Programming Language", realising the language of F. Barbieri, *A Unified Programming Language for Quantum Computation* (paper/; the PDF file is named after an earlier title).

```
Source -> ANTLR frontend -> AST -> semantic analysis -> IR -+-> reference interpreter
                                                            +-> OpenQASM 2.0 -> Qiskit -> Aer
```

## Layout

| Path | Content |
|---|---|
| `grammar/Isa.g4` | ANTLR grammar (separate from code) |
| `frontend/` | parser driver, visitor (`ast_builder.py`), dataclass AST (`ast_nodes.py`, no ANTLR types), printer, committed generated parser |
| `semantic/` | types, FQC level elaboration, analyzer (linearity, types, R1/R3/R4, loop guards, unsupported constructs) |
| `fqc/` | exact ring Z[1/2][zeta_{2^k}], FQC terms, gate prelude |
| `ir/` | IR nodes, AST to IR builder, passes (`unroll_for`, `unroll_while`, `fold_constants`) |
| `interpreter/` | reference interpreter (branching classical-quantum state, loop controller) |
| `compiler/` | IR lowering and OpenQASM 2.0 generator |
| `qiskit_integration/` | Aer simulation and statistical equivalence (only place importing Qiskit) |
| `examples/`, `docs/examples.md` | 11 programs and the generated report (source, AST, IR, QASM, results) |
| `docs/tutorial.md`, `docs/syntax.md` | learning course and concrete syntax reference |
| `playground/`, `tools/lab.py` | starter and broken programs; stage inspector and interpreter trace |
| `docs/semantics.md`, `docs/compatibility.md`, `docs/phase0_analysis.md` | semantics, compatibility table, original paper analysis |
| `tests/` | pytest suite |
| `isa.py` | command line (named `isa.py` rather than `main.py`) |

## Learn by playing
Start with `docs/tutorial.md`: 13 hands-on lessons with exercises and answers (frontend, semantic analysis, IR, interpreter, loops, OpenQASM, Qiskit, testing, debugging).  `python tools/lab.py tokens|tree|stages|trace FILE` shows every stage, and `playground/` holds starter and deliberately broken programs.

## Install and use

```
pip install -r requirements.txt
python -m pytest tests -q
python isa.py check examples/fair_coin_while.isa
python isa.py ast|ir examples/teleport.isa
python isa.py run examples/fair_coin_while.isa --max-iter 40
python isa.py compile examples/fair_coin_while.isa -o out.qasm      # default depth 32; --depth N to change
python isa.py simulate examples/teleport.isa --shots 20000
python tools/make_examples_report.py        # regenerates docs/examples.md
```

The generated ANTLR parser is committed; Java is only needed to regenerate it, from `grammar/`:
`java -jar antlr-4.13.2-complete.jar -Dlanguage=Python3 -visitor -no-listener -o ../frontend/generated Isa.g4`

## Status ledger

### Completed
- Grammar, AST, visitor-based AST construction, semantic analysis (19 negative tests).
- Exact FQC term evaluation; named gates derived from V, zeta and structural combinators.
- IR, `for` and `while` unrolling, constant folding.
- Reference interpreter with exact classical-quantum semantics, loop controller, tail-mass reporting; tested against paper oracles (dephasing channel, teleportation, tr L_m = 1 - 2^-m, Examples 21.1 to 21.3).
- OpenQASM 2.0 generator (nested case, join, loops with cut-off registers, slot recycling).
- Qiskit/Aer simulation and statistical equivalence with negative controls (wrong gate, depth, feed-forward, routing all detected).
- 166 tests; 11 examples with all interpreter/Aer comparisons equivalent.

### Decisions (all approved)
D1 syntax; D2 loop strategy; D3 no sugar; D4 FQC in scope; D5 1e-12 stop; D6 defaults; D7 FQC expression syntax; D8 double-precision lowering of regions outside the gate library allowed (always flagged, `--exact-only` refuses); D9 default unrolling depth 32.

### Outstanding
- Exact synthesis of arbitrary FQC regions (paper §12.2) is not implemented; regions on more than two qubits outside the library give a compile error.
- Procedure calls, registers, `A+B` beyond bit, other loop forms (D6).
- Optional: configurable per-loop depth.

### Known limitations
- Compiled circuits denote the approximant L_m (default m = 32) plus an explicit cut-off register (2^-32 for the fair coin); the interpreter reports tail mass, never renormalises.
- Interpreter loop cap (default 10000) is needed for diverging loops; reported as `converged=False`.
- Regions lowered numerically (D8) are exact only to about 1e-12 and flagged in the report and the `.qasm` header.
- Region global phase is dropped (unobservable under conjugation); never under a control.
- Aer results are statistical; comparisons use shot-derived tolerances.
- Qiskit input states must be pure (reference qubits purify mixed inputs); hardware execution out of scope.
- Cut-off comparison for programs with several loops uses the unrolled IR.
- Out of scope (D6): `while` forms other than measured, procedure calls, registers/`A+B` beyond bit, surface reset, exact synthesis (§12.2).
- Right-nested tuples for multi-qubit gates (`CCX` takes `(a,(b,c))`).

## Windows notes
- Use Python 3.12 or 3.13 (64-bit) from python.org; Qiskit Aer ships Windows wheels for these.  No compiler or Java is needed.
- PowerShell: `py -3.12 -m venv .venv`, `.venv\Scripts\Activate.ps1` (if scripts are blocked: `Set-ExecutionPolicy -Scope Process RemoteSigned`), then `pip install -r requirements.txt`.  In cmd.exe use `.venv\Scripts\activate.bat`.
- All commands are the same as on Linux (`python isa.py ...`), run from the project folder; paths with `\` work.  Source files may use LF or CRLF.
- Files are read and written as UTF-8 and the CLI forces UTF-8 output, so no `PYTHONUTF8` setting is needed.
