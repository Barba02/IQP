# ISA: a compiler and reference interpreter for an imperative quantum language

ISA is a small imperative quantum programming language together with

- a **reference interpreter** that executes programs on classical-quantum states using floating-point density
  matrices and bounds measured loops by a continuation-mass tolerance and an iteration cap;
- a **compiler to OpenQASM 2.0**, whose output is run on Qiskit Aer and checked against the interpreter;
- a **reversible backend** that turns a whole program into the form `new ; u ; measure/discard`, where `u` is a
  term of Free Quantum Computing (FQC), simplifies it with equations, and decides exact channel equivalence
  for the resulting reversible forms (at the chosen unfolding depth for programs with measured loops).

The language is defined in F. Barbieri, *A Unified Programming Language for Quantum Computation*, included in
`paper/`; section numbers (§) in this repository refer to that paper. The reversible backend follows *Free
Quantum Computing* ([arXiv:2602.16927](https://arxiv.org/abs/2602.16927)) and the control equations of *One
rig to control them all* ([arXiv:2510.05032](https://arxiv.org/abs/2510.05032)).

## Features

- Linear type checking: qubits cannot be copied or dropped, and every error is reported with its position.
- Measurement, classical control, counted loops and measured `while` loops.
- Unitaries written as FQC terms and evaluated with exact arithmetic.
- Size-parameterised procedures such as `qft[n]`, expanded at compile time.
- OpenQASM 2.0 output restricted to `qelib1.inc`, with exact gate lowering.
- Automatic comparison of every compiled circuit with the reference interpreter.
- Exact decision of channel equivalence between two programs.

## Contents

1. [Architecture](#architecture)
2. [Prerequisites](#prerequisites)
3. [Installation](#installation)
4. [Quick start](#quick-start)
5. [Command reference](#command-reference)
   - [Configuration](#configuration)
6. [Input format: the ISA language](#input-format-the-isa-language)
7. [Output formats](#output-formats)
8. [Examples](#examples)
9. [Tests](#tests)
10. [Troubleshooting](#troubleshooting)
11. [Limitations](#limitations)
12. [Further documentation](#further-documentation)

## Architecture

```
 source (.isa)
    |  ANTLR lexer + parser                 grammar/, frontend/
 AST (plain dataclasses)
    |  size-parameter expansion (optional)  semantic/static_elab.py
    |  semantic analysis                    semantic/analyzer.py      types, linearity, loop rules
    |  IR builder                           ir/builder.py
 IR (typed, let-bound, `case` for `if`)
    |
 REVERSIBLE BACKEND                         reversible/translate.py
    the program as one sequence of steps: new, apply, measure, discard, record, route, cut
    |
    +--------------------------+-------------------------------+
    |                          |                               |
 engine                     OpenQASM 2.0 generator          controlled FQC generators
 reversible/engine.py       compiler/                       reversible/gates.py
    |                       gate lowering, qelib1              |
 reference interpreter         |                            simplification, exact equivalence
 interpreter/               Qiskit Aer                      reversible/rewrite.py, equivalence.py
 (loop controller)          qiskit_integration/                |
    |                          |                            isapi.py
    +---- statistical ---------+
          equivalence check
       isa.py
```

The reversible backend is the single definition of what a program does. It translates the IR into one
reversible program, expressed as a sequence of steps, and every other component consumes those steps:

- the **engine** executes them on a classical-quantum state; the reference interpreter is this engine
  together with a loop controller that decides when a `while` loop stops;
- the **compiler** prints the same steps as OpenQASM 2.0;
- the **exact tools** read them as controlled FQC generators, to simplify programs and to decide equivalence.

The interpreter and the compiler therefore contain no execution rules of their own, and a program interpreted
with `--max-iter m` goes through exactly the steps that the compiler emits at `--depth m`.

| Path | Content |
|---|---|
| `isa.py` | Command line of the main pipeline: `check`, `ast`, `ir`, `run`, `compile`, `simulate`. |
| `isapi.py` | Command line of the reversible backend: reversible form, FQC term, exact equivalence. |
| `grammar/` | ANTLR grammars: `Isa.g4` (the language) and `IsaStatic.g4` (size-parameterised procedures). |
| `frontend/` | Parser drivers, parse tree to AST visitor, AST dataclasses and printer. The generated parsers are in `generated/` and `generated_static/`. |
| `semantic/` | Types, semantic analyser (linearity, typing, loop rules), elaboration of FQC terms, expansion of size parameters. |
| `fqc/` | Exact arithmetic in Z[1/2][ζ], FQC terms and their interpretation, the named gates defined as FQC terms, exact equality of terms, the equations of the two source theories. |
| `ir/` | IR nodes, AST to IR builder, the definition of a loop iteration and the unrolling passes built on it, the optional simplifier behind `--simplify`. |
| `reversible/` | The core: translation of the IR to one reversible program (`translate.py`), the engine that executes it (`engine.py`), controlled FQC generators, equational rewriting, exact channel equivalence, numerical self-check. |
| `interpreter/` | Reference interpreter: the engine driven by a loop controller (tolerance, cap, tail mass), and input-state helpers. |
| `compiler/` | OpenQASM 2.0 generator for the reversible program, and exact lowering of FQC regions to `qelib1` gates. |
| `qiskit_integration/` | Aer simulation and the statistical comparison with the interpreter. The only package that imports Qiskit. |
| `tools/` | `lab.py` (stage inspector), `plot_qasm.py` (circuit diagram and histogram of a `.qasm` file), `make_examples_report.py` (regenerates `docs/examples.md`), `static_size.py` (internal: lets `isa.py` load size-parameterised files). |
| `examples/` | The demonstration programs described [below](#examples). |
| `docs/` | Language reference, semantics, OpenQASM 2.0 translation, example report. |
| `tests/` | The pytest suite (625 tests). |
| `paper/` | The paper that defines the language. |

## Prerequisites

- Python 3.12 or newer, 64-bit.
- `pip`, and network access to install the packages below.
- No C compiler and no Java are required: the ANTLR-generated parsers are part of the repository.

Dependencies (`requirements.txt`):

| Package | Version | Used for |
|---|---|---|
| `antlr4-python3-runtime` | 4.13.2 | parser runtime |
| `numpy` | >= 2.0 | interpreter state, numerical checks |
| `scipy` | >= 1.11 | chi-square test of the equivalence check |
| `qiskit` | 2.6.3 | loading OpenQASM 2.0 |
| `qiskit-aer` | 0.18.4 | circuit simulation |
| `pytest` | >= 8 | test suite |

Optional, only for `tools/plot_qasm.py`: `matplotlib` and `pylatexenc`.

## Installation

Linux and macOS:

```
git clone -b prod https://github.com/Barba02/IQP.git
cd IQP
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):

```
git clone -b prod https://github.com/Barba02/IQP.git
cd IQP
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks the activation script, run `Set-ExecutionPolicy -Scope Process RemoteSigned` first; in
`cmd.exe` use `.venv\Scripts\activate.bat`.

There is no build step. All commands below are run from the repository root, with the virtual environment
active; `python` means the interpreter of that environment. Check the installation with:

```
python -m pytest tests -q
```

Expected: `625 passed` (one to two minutes).

## Quick start

```
python isa.py check    examples/teleport.isa
python isa.py run      examples/teleport.isa --state 1
python isa.py compile  examples/teleport.isa -o teleport.qasm
python isa.py simulate examples/teleport.isa --state +
python isapi.py        examples/teleport.isa --equiv examples/identity.isa
```

The five commands check the program, execute it on the reference interpreter, compile it to OpenQASM 2.0,
verify on Aer that the compiled circuit agrees with the interpreter, and prove exactly that teleportation is
the identity channel.

## Command reference

### `isa.py`: main pipeline

```
python isa.py COMMAND FILE [options]
```

| Command | What it does |
|---|---|
| `check` | Parses and analyses `FILE`; prints `FILE: ok (...)` or the diagnostics. |
| `ast` | Prints the abstract syntax tree. |
| `ir` | Prints the IR. With `--depth M`, prints the backend IR (`for` unrolled, `while` unrolled to depth M). |
| `run` | Executes the program on the reference interpreter and prints the exact result. |
| `compile` | Translates the program to OpenQASM 2.0, to standard output or to `-o FILE`. |
| `simulate` | Compiles, runs the circuit on Aer, runs the interpreter, and compares the two. |

| Option | Applies to | Default | Meaning |
|---|---|---|---|
| `--arg NAME=INT` | all | none | Repeatable. Value of the size parameter of a `proc f[n]` procedure (`--arg n=4`), or value 0/1 of a `bit` parameter of the entry procedure. Both kinds are required when the program declares them. |
| `--state S` | `run`, `simulate` | all qubits in \|0> | Input state of the qubit parameters: one character per qubit from `0`, `1`, `+`, `-`, in declaration order (parameter qubits first, then reference qubits). `bell` entangles a single parameter qubit with one reference qubit and needs `--ref 1`. |
| `--ref N` | `run`, `compile`, `simulate` | 0 | Number of extra reference qubits that the program does not touch; used to observe the action on entangled inputs. |
| `--max-iter K` | `run` | 10000 | Safety cap on guard evaluations of each `while` loop. |
| `--tol T` | `run` | 1e-12 | A `while` loop stops when the probability mass still inside the loop is below `T`. |
| `--depth M` | `ir`, `run`, `compile`, `simulate` | 32 | Unrolling depth of `while` loops. For `run` it replaces `--max-iter`, so the interpreter computes the same approximant as the compiler. |
| `-o, --output FILE` | `compile` | standard output | Destination of the OpenQASM text. |
| `--deferred` | `compile`, `simulate` | off | Emit the literal reversible form: quantum controls instead of classical `if`, one qubit per wire, every measurement at the end. |
| `--exact-only` | `compile`, `simulate` | off | Refuse gates that would need the double-precision fallback instead of flagging them. |
| `--simplify` | `ir`, `run`, `compile`, `simulate` | off | First apply exact, meaning-preserving rewrites to the IR (for example `H; H` disappears, `V; V` becomes `X`). Each rewrite is reported on standard error. |
| `--shots N` | `simulate` | 20000 | Number of Aer shots. |
| `--seed N` | `simulate` | 1234 | Simulator seed; results are reproducible for a fixed seed. |

Exit codes: `0` success (`simulate`: equivalent); `1` `simulate` found a difference; `2` syntax or semantic
error, reported as `FILE:line:column: ...`; `3` the program cannot be run or compiled with the given options.

### `isapi.py`: reversible backend

```
python isapi.py FILE [options]
```

Without options it prints the reversible form of the program. No matrices, Qiskit or OpenQASM are involved.

| Option | Default | Meaning |
|---|---|---|
| `--arg NAME=INT` | none | As for `isa.py`. |
| `--depth M` | 32 | Unrolling depth of `while` loops. |
| `--no-simplify` | off | Print the program before equational simplification. |
| `--term` | off | Also print the reversible part as a single FQC term. |
| `--check` | off | Compare the reversible program with the reference interpreter on random inputs; prints the largest difference. Exit code 1 if it exceeds 1e-9. |
| `--equiv OTHER` | none | Decide exactly, without floating point, whether `FILE` and `OTHER` denote the same quantum channel (loops are compared at `--depth`). Exit code 0 if equivalent, 1 if not. The cost grows as 2^(number of wires). |

Exit codes: `0` success; `1` `--check` or `--equiv` failed; `2` syntax, semantic or argument error; `3` the
program cannot be translated.

### Configuration

The application does not use configuration files or environment variables. All configuration parameters and runtime settings are provided exclusively through command-line arguments.
The defaults are:

| Setting | Default | Option |
|---|---|---|
| Unrolling depth of `while` loops (compiler, reversible backend) | 32 | `--depth` |
| Loop tolerance of the interpreter | 1e-12 | `--tol` |
| Cap on guard evaluations of the interpreter | 10000 | `--max-iter` |
| Input state | all qubits in \|0> | `--state` |
| Reference qubits | 0 | `--ref` |
| Simulation shots | 20000 | `--shots` |
| Simulation seed | 1234 | `--seed` |
| Double-precision fallback for unsupported unitaries | allowed and reported | `--exact-only` disables it |

### `tools/lab.py`: stage inspector

```
python tools/lab.py COMMAND (FILE | -e "SOURCE") [--state S] [--depth M] [--max-iter K]
```

| Command | Output |
|---|---|
| `tokens` | Lexer output: position, token kind, text. |
| `tree` | ANTLR parse tree. |
| `stages` | AST, IR, backend IR and OpenQASM, one after the other (`--depth`, default 3). |
| `trace` | Interpreter trace: every step of the reversible program with its condition, and the number of branches and the probability mass it acts on, before and after (`--state`, `--max-iter`). |

`-e "SOURCE"` takes the program text from the command line instead of a file. The inspector handles the core
language only, not size-parameterised procedures.

### `tools/plot_qasm.py`: circuit diagram and histogram

```
pip install matplotlib pylatexenc
python tools/plot_qasm.py FILE.qasm [--shots N] [--seed S] [--outdir DIR]
```

Writes `<name>_circuit.jpg` and, if the circuit has classical registers, simulates it on Aer (default 4096
shots, seed 1234), prints the counts and writes `<name>_histogram.jpg`. Images go to `DIR`, by default the
folder of `FILE`.

### `tools/make_examples_report.py`

`python tools/make_examples_report.py` regenerates `docs/examples.md` (under a minute).

## Input format: the ISA language

A program is a UTF-8 text file (`.isa`) with one procedure. The entry procedure is the only
procedure of the file.
Qubits are linear: each must be used exactly once, and consumed by `measure`, `discard`, `apply` or `return`.
The complete syntax is specified in [docs/language-reference.md](docs/language-reference.md).

```
// teleportation: denotes the identity channel
proc teleport(psi : qubit) -> qubit {
    a := new();                               // fresh qubit in |0>
    b := new();
    a := apply[H](a);                         // unitary, written as an FQC term
    (a, b) := apply[CX]((a, b));
    (psi, a) := apply[CX]((psi, a));
    psi := apply[H](psi);
    m1 := measure(psi);                       // destructive, returns a bit
    m2 := measure(a);
    if m2 then { b := apply[X](b); } else { skip; }
    if m1 then { b := apply[Z](b); } else { skip; }
    return b;
}
```

| Construct | Meaning |
|---|---|
| types | `unit`, `qubit`, `bit`, products `A * B` |
| `x := new();` | fresh qubit in \|0> |
| `x := apply[U](v);` | unitary `U`: a named gate (`X Y Z H S Sdg T Tdg V Vdg CX CY CZ CH SWAP CCX`) or an FQC expression built with `@` (composition, right operand first), `+` (direct sum), `*` (tensor), `ctrl(..)`, `inv(..)`, `phase(a,d)` = e^(2πi·a/2^d), and the structural combinators |
| `b := measure(q);` | destructive measurement |
| `discard(q);` | trace out a qubit |
| `if b then {..} else {..}` | classical control on a bit |
| `for[N] x := t {..}` | counted loop with carried state `x` |
| `while x := t { measure g; continue y => {..} exit y => {..} }` | measured loop: the guard qubit is measured; outcome 1 continues, outcome 0 exits |
| `proc f[n](q : qubit[n]) -> ..` | size-parameterised procedure: registers `qubit[n]`, `bit[n]`, indexing `q[i]`, and `for i in a..b {..}`, all expanded at compile time for the value given by `--arg n=..` |

Multi-qubit gates take right-nested tuples, for example `apply[CCX]((a, (b, c)))`. Comments are `// ...` and
`/* ... */`.

## Output formats

**`isa.py check`** prints `FILE: ok (N procedure(s), entry 'NAME')`. Diagnostics go to standard error as
`FILE:line:column: error[code]: message`.

**`isa.py run`** prints the exact denotation of the program on the given input:

```
total probability mass: 1.000000000000
  classical outcome (0, 0, 0): p = 0.500000000000
[[1.+0.j]]
```

- *total probability mass* is the probability that the program terminates; it is below 1 only when a `while`
  loop has not finished (the missing mass is never renormalised).
- One block per *classical outcome* (the tuple of returned bits; `()` if none): its probability and the
  normalised density matrix of the returned qubits followed by the reference qubits, first qubit most
  significant. With no qubits returned the matrix is `[[1]]`.
- One line per `while` loop: guard evaluations performed, tail mass (probability still inside the loop),
  whether the loop converged within `--tol`, and the expected number of guard evaluations.

**`isa.py compile`** produces OpenQASM 2.0 using only `qelib1.inc` gates. The header comments record what a
harness needs: which slots of `q` hold the parameter qubits, the slots of the returned qubits, the registers of
the returned bits, the unrolling depth and the cut-off registers. Each measurement writes its own 1-bit register
`mK`; a register `cutK` is 1 exactly on the runs that would have needed more than `--depth` iterations of a
loop; registers `fK` are flags for nested conditions. With `-o` the command prints
`wrote FILE (N qubit slot(s), depth M, exact lowering: True|False)`.

**`isa.py simulate`** prints the comparison report:

```
equivalent: True
  classical distribution: TV = 0.0020, chi2 p = 0.572
  cut-off mass: interpreter 0.00000  compiled 0.00000
  outcome (): state distance 0.0000 (tolerance 0.0354, 20000 shots)
```

The classical outcome distributions are compared by total-variation distance and a chi-square test; for each
outcome the estimated state of the returned qubits is compared with the interpreter's in Frobenius distance
against a tolerance derived from the number of shots; the cut-off mass is the fraction of runs cut by loop
unrolling. Sampled figures vary with `--seed` and `--shots`.

**`isapi.py`** prints the reversible form:

```
inputs : q0                 wires holding the qubit parameters
new    : q1 q2              wires allocated in |0>
reversible program (11 gates, 13 before simplification):
  C1[q1] phase(1,2)         one gate per line, applied top to bottom
  ...
result : q2                 returned value; `measure qK` marks a returned bit
discard: q0 q1              wires traced out at the end
equations used: phase-sum x2
```

Gates are the FQC generators `V`, `X`, `SWAP` and `phase(a,d)`, under positive controls `C1[q]` and negative
controls `C0[q]`. A controlled scalar is a phase gate: `C1[q] phase(1,2)` is `S` on `q`, and
`C1[q] phase(1,2) ; V q ; C1[q] phase(1,2)` together with a global phase is `H`. For programs with loops a
line `cut off:` names the wires that flag runs exceeding the depth.

## Examples

All examples are in `examples/`: the core-language programs at the top level, the size-parameterised programs
in `examples/parametric/`, and two invalid programs in `examples/invalid/`.
[docs/examples.md](docs/examples.md) contains, for eleven core programs, the source, AST, IR, OpenQASM,
circuit drawing, results and equivalence check.

| File | Demonstrates | Paper |
|---|---|---|
| `parametric/ghz.isa` | size-parameterised GHZ state preparation and measurement | |
| `parametric/qft.isa` | size-parameterised Quantum Fourier Transform with exact controlled phases | §7.4, Fig. 3 |
| `bell.isa` | pure unitary program, two-qubit gate | §8 |
| `teleport.isa` | measurement and classical feed-forward | §6.3, §25.5, Fig. 10 |
| `identity.isa` | reference program for the exact equivalence check | §25.5 |
| `dephase.isa` | measurement-controlled channel | §10 |
| `classical_result.isa` | classical values joined from two branches | §6.3 |
| `nested_if.isa` | nested classical control (flag registers in OpenQASM) | §6.3 |
| `swap_join.isa` | branches returning qubits in different orders | §6.3 |
| `for_hadamard.isa` | counted loop | §14 |
| `fair_coin_while.isa` | measured loop that terminates with probability 1 | §21.3 |
| `rus_hadamard.isa` | measured loop carrying a data qubit | §15 |
| `exit_now.isa`, `diverge.isa` | loops that exit at once and never | §21.2, §21.1 |
| `loop_in_for.isa` | a measured loop inside a counted loop | §14, §15 |
| `invalid/linearity.isa`, `invalid/syntax.isa` | invalid programs and their diagnostics | §4.3 |

### GHZ

`examples/parametric/ghz.isa` prepares (|0…0> + |1…1>)/√2 on `n` qubits and measures every qubit.

```
proc ghz[n](q: qubit[n]) -> bit[n] {
    q[0] := apply[H](q[0]);
    for i in 0..n-1 {
        (q[i], q[i+1]) := apply[CX]((q[i], q[i+1]));
    }
    for i in 0..n {
        m := measure(q[i]);
        q[i] := m;
    }
    return q;
}
```

1. Check the program for `n = 3`:

   ```
   python isa.py check examples/parametric/ghz.isa --arg n=3
   ```
   ```
   examples/parametric/ghz.isa: ok (1 procedure(s), entry 'ghz')
   ```

2. Run it on the reference interpreter. Only the outcomes 000 and 111 occur, each with probability 1/2:

   ```
   python isa.py run examples/parametric/ghz.isa --arg n=3
   ```
   ```
   total probability mass: 1.000000000000
     classical outcome (0, 0, 0): p = 0.500000000000
   [[1.+0.j]]
     classical outcome (1, 1, 1): p = 0.500000000000
   [[1.+0.j]]
   ```

3. Compile it to OpenQASM 2.0. The output is also provided as `examples/parametric/ghz.qasm`:

   ```
   python isa.py compile examples/parametric/ghz.isa --arg n=3 -o examples/parametric/ghz.qasm
   ```
   ```
   wrote examples/parametric/ghz.qasm (3 qubit slot(s), depth 32, exact lowering: True)
   ```
   The body of the file is
   ```
   h q[0];
   cx q[0],q[1];
   cx q[1],q[2];
   measure q[0] -> m0[0];
   reset q[0];
   measure q[1] -> m1[0];
   reset q[1];
   measure q[2] -> m2[0];
   reset q[2];
   ```

4. Check that the compiled circuit and the interpreter agree:

   ```
   python isa.py simulate examples/parametric/ghz.isa --arg n=3
   ```
   ```
   equivalent: True
     classical distribution: TV = 0.0020, chi2 p = 0.572
     cut-off mass: interpreter 0.00000  compiled 0.00000
   ```

5. Print the reversible form and verify it against the interpreter:

   ```
   python isapi.py examples/parametric/ghz.isa --arg n=3 --check
   ```
   ```
   inputs : q0 q1 q2
   new    : -
   reversible program (6 gates, 6 before simplification):
     C1[q0] phase(1,2)
     V q0
     C1[q0] phase(1,2)
     phase(7,3)
     C1[q0] X q1
     C1[q1] X q2
   result : (measure q0, (measure q1, measure q2))
   discard: -
   check  : largest difference from the reference interpreter = 1.1e-16
   ```

6. Optionally draw the circuit and the histogram (needs `matplotlib` and `pylatexenc`):

   ```
   python tools/plot_qasm.py examples/parametric/ghz.qasm --outdir docs/images
   ```
   ```
   circuit:   docs/images/ghz_circuit.jpg
   results (4096 shots):
     000: 2072 (50.6%)
     111: 2024 (49.4%)
   histogram: docs/images/ghz_histogram.jpg
   ```

   ![GHZ circuit](docs/images/ghz_circuit.jpg)
   ![GHZ histogram](docs/images/ghz_histogram.jpg)

Any other size works the same way, for example `--arg n=5`.

### Quantum Fourier Transform

`examples/parametric/qft.isa` implements |x> → 2^(-n/2) Σ_y e^(2πi·xy/2^n) |y> on `n` qubits, `q[0]` most significant.
The controlled phases are written directly as FQC terms, `ctrl(id[1] + phase(1, d))`, and are compiled exactly.

```
proc qft[n](q: qubit[n]) -> qubit[n] {
    for i in 0..n {
        q[i] := apply[H](q[i]);
        for j in i+1..n {
            (q[j], q[i]) := apply[ctrl(id[1] + phase(1, j-i+1))]((q[j], q[i]));
        }
    }
    for i in 0..n/2 {
        (q[i], q[n-1-i]) := apply[SWAP]((q[i], q[n-1-i]));
    }
    return q;
}
```

1. Run it for `n = 2` on the basis state |01> (x = 1). The output state is (1, i, −1, −i)/2, so the density
   matrix has entries i^(j−k)/4:

   ```
   python isa.py run examples/parametric/qft.isa --arg n=2 --state 01
   ```
   ```
   total probability mass: 1.000000000000
     classical outcome (): p = 1.000000000000
   [[ 0.25+0.j    0.  -0.25j -0.25+0.j   -0.  +0.25j]
    [ 0.  +0.25j  0.25+0.j   -0.  -0.25j -0.25+0.j  ]
    [-0.25+0.j   -0.  +0.25j  0.25+0.j    0.  -0.25j]
    [-0.  -0.25j -0.25+0.j    0.  +0.25j  0.25+0.j  ]]
   ```

2. Compile it for `n = 4`. The output is also provided as `examples/parametric/qft.qasm`:

   ```
   python isa.py compile examples/parametric/qft.isa --arg n=4 -o examples/parametric/qft.qasm
   ```
   ```
   wrote examples/parametric/qft.qasm (4 qubit slot(s), depth 32, exact lowering: True)
   ```
   For `n = 3` the circuit printed by `python isa.py compile examples/parametric/qft.isa --arg n=3` is
   ```
   h q[0];
   cu1(pi/2) q[1],q[0];
   cu1(pi/4) q[2],q[0];
   h q[1];
   cu1(pi/2) q[2],q[1];
   h q[2];
   cx q[0],q[2];
   cx q[2],q[0];
   cx q[0],q[2];
   ```

3. Check the compiled circuit against the interpreter on the input |101>:

   ```
   python isa.py simulate examples/parametric/qft.isa --arg n=3 --state 101
   ```
   ```
   equivalent: True
     classical distribution: TV = 0.0000, chi2 p = 1.000
     cut-off mass: interpreter 0.00000  compiled 0.00000
     outcome (): state distance 0.0000 (tolerance 0.0354, 20000 shots)
   ```

4. Print the reversible form (add `--term` to see it as one FQC term):

   ```
   python isapi.py examples/parametric/qft.isa --arg n=3 --check
   ```
   ```
   inputs : q0 q1 q2
   new    : -
   reversible program (14 gates, 16 before simplification):
     C1[q0] phase(1,2)
     V q0
     C1[q0] phase(1,2)
     phase(5,3)
     C1[q0] C1[q1] phase(1,2)
     C1[q0] C1[q2] phase(1,3)
     C1[q1] phase(1,2)
     V q1
     C1[q1] phase(1,2)
     C1[q1] C1[q2] phase(1,2)
     C1[q2] phase(1,2)
     V q2
     C1[q2] phase(1,2)
     SWAP q0 q2
   result : (q0, (q1, q2))
   discard: -
   equations used: phase-sum x2
   check  : largest difference from the reference interpreter = 5.0e-16
   ```

5. Optionally draw the circuit:

   ```
   python tools/plot_qasm.py examples/parametric/qft.qasm --outdir docs/images
   ```

   ![QFT circuit](docs/images/qft_circuit.jpg)

### Teleportation: feed-forward and exact equivalence

1. Teleport |1>; the returned qubit is |1>:

   ```
   python isa.py run examples/teleport.isa --state 1
   ```
   ```
   total probability mass: 1.000000000000
     classical outcome (): p = 1.000000000000
   [[0.+0.j 0.+0.j]
    [0.+0.j 1.+0.j]]
   ```

2. Compile. The corrections become classically controlled gates:

   ```
   python isa.py compile examples/teleport.isa
   ```
   ```
   h q[1];
   cx q[1],q[2];
   cx q[0],q[1];
   h q[0];
   measure q[0] -> m0[0];
   reset q[0];
   measure q[1] -> m1[0];
   reset q[1];
   if(m1==1) x q[2];
   if(m0==1) z q[2];
   ```
   With `--deferred` the same program is emitted with quantum controls and no mid-circuit measurement: the
   last six lines become `cx q[1],q[2];` and `cz q[0],q[2];`.

3. Compare the circuit with the interpreter on |+>:

   ```
   python isa.py simulate examples/teleport.isa --state +
   ```
   The report starts with `equivalent: True`.

4. Prove exactly that teleportation is the identity channel, and that it differs from dephasing:

   ```
   python isapi.py examples/teleport.isa --equiv examples/identity.isa
   python isapi.py examples/teleport.isa --equiv examples/dephase.isa
   ```
   ```
   examples/teleport.isa and examples/identity.isa: equivalent (exact, while depth 32)
   examples/teleport.isa and examples/dephase.isa: NOT equivalent (exact, while depth 32)
   ```

### Dephasing: a channel observed on an entangled input

```
python isa.py run examples/dephase.isa --state +
python isa.py run examples/dephase.isa --state bell --ref 1
```

The first command returns the maximally mixed state `[[0.5, 0], [0, 0.5]]`. The second applies the program to
half of a Bell pair and shows that the off-diagonal terms of the joint state are destroyed: the result is
`diag(0.5, 0, 0, 0.5)`.

To follow the execution step by step:

```
python tools/lab.py trace examples/dephase.isa --state +
```

### Measured loops

`examples/fair_coin_while.isa` repeats a fair coin flip until it shows 0.

1. The interpreter runs the loop until the remaining mass is below 1e-12:

   ```
   python isa.py run examples/fair_coin_while.isa
   ```
   ```
   total probability mass: 0.999999999999
     classical outcome (): p = 0.999999999999
   [[1.+0.j]]
   while loop #1: 40 guard evaluations, tail mass 9.095e-13, converged=True, E[guard evaluations]=2.000000
   ```

2. Capped at three iterations, the mass is 1 − 2⁻³:

   ```
   python isa.py run examples/fair_coin_while.isa --max-iter 3
   ```
   ```
   total probability mass: 0.875000000000
     classical outcome (): p = 0.875000000000
   [[1.+0.j]]
   while loop #1: 3 guard evaluations, tail mass 1.250e-01, converged=False, E[guard evaluations]=1.375000
   ```

3. The compiler unrolls the loop to a finite depth and records the cut runs in the register `cut0`. At depth 3
   the cut-off fraction measured on Aer matches the tail mass 0.125:

   ```
   python isa.py simulate examples/fair_coin_while.isa --depth 3
   ```
   ```
   equivalent: True
     classical distribution: TV = 0.0035, chi2 p = 0.134
     cut-off mass: interpreter 0.12500  compiled 0.12150
   ```

4. A loop that carries data: the output of `rus_hadamard` on |0> is the mixture 2/3 |0><0| + 1/3 |+><+|:

   ```
   python isa.py run examples/rus_hadamard.isa --state 0
   ```
   ```
   total probability mass: 0.999999999999
     classical outcome (): p = 0.999999999999
   [[0.8333+0.j 0.1667+0.j]
    [0.1667-0.j 0.1667+0.j]]
   while loop #1: 40 guard evaluations, tail mass 9.095e-13, converged=True, E[guard evaluations]=2.000000
   ```

5. A loop that never exits loses all its mass, and the interpreter stops at the cap:

   ```
   python isa.py run examples/diverge.isa --max-iter 50
   ```
   ```
   total probability mass: 0.000000000000
   while loop #1: 50 guard evaluations, tail mass 1.000e+00, converged=False, E[guard evaluations]=0.000000
   ```

### Equational simplification

`examples/for_hadamard.isa` applies `H` three times. The reversible backend reduces the twelve generators to
four using equations only:

```
python isapi.py examples/for_hadamard.isa
```
```
inputs : q0
new    : -
reversible program (4 gates, 12 before simplification):
  C1[q0] phase(1,2)
  phase(7,3)
  V q0
  C1[q0] phase(1,2)
result : q0
discard: -
equations used: phase-sum x7, vzv x1
```

`python isapi.py examples/for_hadamard.isa --no-simplify` prints the twelve gates.

### Diagnostics

```
python isa.py check examples/invalid/linearity.isa
python isa.py check examples/invalid/syntax.isa
```
```
examples/invalid/linearity.isa:3:19: error[linearity]: qubit variable 'q' (type qubit) was already consumed; qubits cannot be copied or reused (no-cloning, §4.3)
examples/invalid/linearity.isa:3:5: error[linearity]: qubit variable 's' (type qubit) is never consumed in procedure 'f': qubits cannot be dropped implicitly; use discard(...), measure(...) or return it (§4.3)
examples/invalid/syntax.isa:3:5: syntax error: missing ';' at 'return'
```

Both commands exit with code 2.

## Tests

```
python -m pytest tests -q
```

The 625 tests cover the frontend, the semantic analyser (including negative cases), the exact FQC algebra and
the equations of the two source theories, the IR passes, the interpreter against the closed-form denotations of §10 and §21, exact
gate lowering, the reversible backend and its engine, the architecture (the interpreter and the compiler
execute the same steps), randomly generated programs (interpreter against compiled circuit), the
command line, and the statistical equivalence check with negative controls.

## Troubleshooting

| Symptom | Cause and remedy |
|---|---|
| `error[static]: procedure 'f' needs a value for its size parameter 'n'` | The program is size-parameterised. Pass `--arg n=<integer>`. |
| `run error: missing value for bit parameter 'b'` or `compile error: bit parameter 'b' needs a compile-time value` | The entry procedure has a `bit` parameter. Pass `--arg b=0` or `--arg b=1`. |
| `--state needs N characters` | `--state` takes one character per parameter qubit, followed by one per reference qubit. |
| `compile error: cannot lower the FQC region ...` | The unitary is outside the supported gate set; see [docs/openqasm-translation.md](docs/openqasm-translation.md#gate-lowering). |
| `note: some FQC regions were lowered numerically` | A unitary was emitted with double-precision angles. The output is valid but not exact; `--exact-only` turns the note into an error. |
| `simulate error: the circuit has N qubits, too many for Aer` | Lower `--depth`, or omit `--deferred`. |
| `equivalent: False` from `simulate` on a correct program | Statistical fluctuation is possible at low shot counts. Increase `--shots` or change `--seed`. |
| PowerShell refuses to run `Activate.ps1` | Run `Set-ExecutionPolicy -Scope Process RemoteSigned`, then activate again. |

## Limitations

- **Loops.** A compiled circuit computes the approximant of each `while` loop at depth `--depth` (default 32),
  with an explicit cut-off register; mass beyond the depth is reported, never renormalised. The interpreter
  stops a non-terminating loop at `--max-iter` and reports it with `converged=False`.
- **Language scope.** One entry procedure and no procedure calls; no sum types other than `bit`. These
  constructs are rejected with a diagnostic.
- **Size parameters.** One size parameter per procedure, fixed at compile time with `--arg`; `bit[n]` only as
  a return type. `tools/lab.py` and `tools/make_examples_report.py` accept core-language files only.
- **Gate lowering.** Unitaries that match `qelib1` gates, their compositions, their controls, and dyadic
  phases are compiled exactly. Other one-qubit and controlled one-qubit unitaries use double-precision angles
  (error below 1e-12); they are flagged in the output and refused by `--exact-only`. Other unitaries on more
  than two qubits are a compile error.
- **Global phase.** The global phase of a unitary is not emitted in OpenQASM, where it is unobservable; a
  phase under a control is always kept.
- **Simulation.** Aer results are statistical and are compared with tolerances derived from the shot count.
  Input states are pure. Execution on hardware is out of scope.
- **Exact equivalence.** The cost of `isapi.py --equiv` grows as 2^(number of wires); loops are compared at
  the given depth.
- **Tuples.** Multi-qubit gates take right-nested tuples: `CCX` takes `(a, (b, c))`.

## Further documentation

| Document | Content |
|---|---|
| [docs/language-reference.md](docs/language-reference.md) | Complete concrete syntax, typing rules, size-parameterised procedures, diagnostics. |
| [docs/semantics.md](docs/semantics.md) | Meaning of every construct, measured loops, the IR, the reference interpreter, the reversible form. |
| [docs/openqasm-translation.md](docs/openqasm-translation.md) | Translation of every construct to OpenQASM 2.0, gate lowering, output modes, verification. |
| [docs/examples.md](docs/examples.md) | Generated report of eleven core examples. |

### Regenerating the parsers

The parsers in `frontend/generated/` and `frontend/generated_static/` need to be regenerated only when a
grammar changes. This requires Java and `antlr-4.13.2-complete.jar` in `grammar/`:

```
cd grammar
java -jar antlr-4.13.2-complete.jar -Dlanguage=Python3 -visitor -no-listener -o ../frontend/generated Isa.g4
java -jar antlr-4.13.2-complete.jar -Dlanguage=Python3 -visitor -no-listener -o ../frontend/generated_static IsaStatic.g4
```
