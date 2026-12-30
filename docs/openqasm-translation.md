# OpenQASM 2.0 translation

This document describes how the compiler translates ISA programs to OpenQASM 2.0, how to read the generated
files, and how the translation is verified. The language is specified in
[language-reference.md](language-reference.md) and its meaning in [semantics.md](semantics.md).

## Overview

`python isa.py compile FILE` produces an OpenQASM 2.0 program that uses only the gates of `qelib1.inc`.
OpenQASM 2.0 has no loops, no blocks, no dynamic allocation and a fixed gate library, so each language
construct is mapped to a combination of gates, measurements, `reset` and single-gate `if` statements.

The translation is exact with two documented exceptions:

- a measured `while` loop is compiled as its approximant at the unrolling depth, with the remaining mass
  recorded in a cut-off register ([Loops](#loops));
- a unitary outside the supported gate set may be emitted with double-precision angles, in which case the
  output is marked as not exact ([Gate lowering](#gate-lowering)).

No construct is dropped silently: a program that cannot be translated produces a compile error.

The compiler does not translate the IR directly. Its input is the reversible program computed by the
reversible backend ([semantics.md](semantics.md#reversible-form)), the same sequence of steps that the
reference interpreter executes; the compiler decides only how each step is written in OpenQASM 2.0.

## Structure of the generated file

```
OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
creg m0[1];
creg m1[1];
// proc teleport: qubit parameters occupy q[0..0]
// returned qubits (in order): [2]
// returned bits (in order): []
// while-unrolling depth m = 32; cut-off registers: []
h q[1];
...
```

| Element | Meaning |
|---|---|
| `qreg q[N]` | The qubit slots. The qubit parameters of the entry procedure occupy the first slots, in declaration order. |
| `qreg ref[R]` | Reference qubits, present when `--ref R` is given. |
| `creg mK[1]` | The result of the K-th measurement. |
| `creg rK[1]` | A bit that is assigned different values in the two branches of an `if`. |
| `creg fK[1]` | A flag that holds the conjunction of two conditions, used by nested `if` statements. |
| `creg cutK[1]` | The cut-off register of a `while` loop: 1 on the runs that exceed the unrolling depth. |
| header comments | The slots of the returned qubits, the registers or constants of the returned bits, the unrolling depth and the cut-off registers. |
| `// NOTE: ...` | Present only when a unitary was emitted with double-precision angles. |

A run of the circuit is a valid run of the program only if every cut-off register is 0.

## Translation of constructs

| Construct | OpenQASM 2.0 limitation | Translation |
|---|---|---|
| `new()` | Qubits are static and start in \|0>. | A free slot is allocated. Slots are recycled: a slot that is released is `reset` and can be allocated again. |
| `apply[U](v)` | Fixed gate library; a global phase cannot be written. | See [Gate lowering](#gate-lowering). |
| `measure(q)` | Measurement does not consume the qubit. | `measure q[i] -> mK[0];` into a new 1-bit register, followed by `reset q[i];`. |
| `discard(q)` | None. | `reset q[i];`. |
| `if` on a bit | `if (creg == int)` guards a single operation; there is no `else` and no block. | Every operation of a branch is emitted under the condition of that branch, `if(mK==1)` or `if(mK==0)`. |
| Nested `if` | A condition cannot combine two registers. | The conjunction is computed into a flag register `fK` with two auxiliary qubits, and only where a guarded operation needs it. |
| `if` whose branches return qubits | There is no merge of control flow. | The qubits of the second branch are moved to the slots of the first with conditional swaps (three `cx` each). Nothing is emitted when the slots already agree. |
| `if` whose branches return bits | There is no classical assignment. | Equal constants and identical registers are shared. Otherwise the bit is copied into a new register through an auxiliary qubit. |
| Literal bits and `bit` parameters | | Evaluated at compile time; a `case` on a known bit is replaced by its branch. |
| `for[N]` | No loops. | The body is repeated N times. |
| Measured `while` | No loops or jumps. | See [Loops](#loops). |
| Returned qubits and bits | No return value. | Their slots and registers are listed in the header comments. |
| Input state | All qubits start in \|0>. | The parameter qubits occupy the first slots; the simulation harness prepares the input state on them. |

## Gate lowering

Each `apply[U]` is an FQC term whose matrix is computed exactly in the ring Z[1/2][ζ_k]. The term is lowered
by the first rule that applies (`compiler/lowering.py`, `compiler/controlled.py`):

| Rule | Applies to | Output | Exact |
|---|---|---|---|
| 1 | a term that is a scalar | no gate | yes |
| 2 | a term whose matrix equals a library gate up to a global phase, in any qubit order | that gate | yes |
| 3 | compositions, tensor products and swaps of terms | the lowered components | yes |
| 4 | direct sums: controlled gates and multiplexers over library gates | controlled library gates | yes |
| 5 | any other one-qubit unitary, or controlled one-qubit unitary | `u3` / `cu3` with double-precision angles | no |

Library gates: `x y z h s sdg t tdg u1 rx(±π/2) cx cy cz ch swap cu1 ccx`.

- **Phase gates.** A phase gate with a dyadic angle is exact and is written symbolically, for example
  `u1(pi/16)` or `cu1(-3*pi/8)`.
- **Controlled V.** `ctrl(V)` is emitted exactly as `h; cu1(pi/2); h`.
- **Global phase.** The global phase of a term applied to qubits is unobservable and is dropped. A phase under
  a control is a relative phase and is always kept.
- **Gate recognition.** Whether a term equals a library gate is decided by exact arithmetic, never by a
  floating-point tolerance.
- **Rule 5.** The reconstruction error of the emitted angles against the exact matrix is checked to be below
  1e-12. The compiler prints a note, reports `exact lowering: False` and adds a `// NOTE` comment to the file.
  With `--exact-only`, rule 5 is disabled and such a term is a compile error.
- **Unsupported terms.** A term on more than two qubits that is covered by none of the rules, for example
  `ctrl(CH)`, is a compile error.

## Loops

A measured `while` loop is unrolled to the depth m given by `--depth` (default 32). Each stage evaluates the
guard, measures it, and guards the rest of the loop with the outcome. Runs that would continue after stage m
set the cut-off register of the loop.

The circuit therefore computes the approximant L_m of the loop together with a measurement of its tail mass
s_m ([semantics.md](semantics.md#measured-loops)): the fraction of shots with a cut-off register set estimates
s_m.

| Program | Circuit at depth m |
|---|---|
| `examples/fair_coin_while.isa` | cut-off fraction 2^-m (2.3e-10 at the default depth) |
| `examples/exit_now.isa` | cut-off fraction 0 |
| `examples/diverge.isa` | cut-off fraction 1 |

Nested loops and loops inside `for` are unrolled from the inside out; the depth applies to every loop. The
number of qubit slots does not grow with the depth, because slots are recycled: `fair_coin_while` needs three
slots at any depth.

## Output modes

The generator works from the reversible form of the program
([semantics.md](semantics.md#reversible-form)) and can emit it in two ways.

| Mode | Option | Measurements | Conditions | Qubits |
|---|---|---|---|---|
| Default | none | where the bit is produced | classical `if` | slots are recycled |
| Deferred | `--deferred` | all at the end | quantum controls | one qubit per wire |

Both modes denote the same channel, because measurement commutes with control. Deferred output contains no
`if` and no `reset`, at the cost of more qubits; with deep unrolling it can exceed what a simulator handles.

## Verification

`python isa.py simulate FILE` compiles the program, runs the circuit on Qiskit Aer, runs the reference
interpreter at the same unrolling depth, and compares the two results (`qiskit_integration/`):

1. **Classical distribution.** The distribution of the returned bits, with the cut-off runs as an additional
   category, is compared by a chi-square test and by total-variation distance.
2. **Quantum state.** For every classical outcome with enough shots, the estimated density matrix of the
   returned qubits and the reference qubits is compared with the interpreter's in Frobenius distance, against
   the tolerance 5/√n for n shots in that outcome.

The simulation harness loads the OpenQASM text, prepares the input state on the parameter and reference
qubits, and saves the density matrix conditioned on the classical registers. Results are statistical and
reproducible for a fixed `--seed`.

## Limitations

- Circuits use mid-circuit measurement, `reset` and classically controlled gates in the default mode; these
  are not available on every hardware backend. The project targets simulation.
- Input states prepared by the harness are pure; mixed inputs are represented with reference qubits.
- Exact lowering is limited to the supported rules (§24.4); general approximate synthesis (§12.2) is not implemented.
