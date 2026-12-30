# Semantics

This document describes what ISA programs mean and how the intermediate representation, the reversible
backend and the reference interpreter realise that meaning. The concrete syntax is specified in
[language-reference.md](language-reference.md); the translation to OpenQASM 2.0 in
[openqasm-translation.md](openqasm-translation.md).

The language is defined in F. Barbieri, *A Unified Programming Language for Quantum Computation* (`paper/`).
Section numbers (§) refer to that paper.

## Semantic model

A program denotes a completely positive, trace-non-increasing map from the state of its parameters to the
state of its result.

- A state is a **classical-quantum state**: a finite family of unnormalised density matrices, one per
  classical alternative (§2.5). The trace of a block is the probability mass of that alternative.
- Nothing is renormalised. The trace of the output, the **total probability mass**, is the probability that
  the program returns a result under the operational assumptions of §18.5. Missing mass can come from
  partial components or persistent continuation (§18.1–§18.3); intermediate states are not renormalised (§18.6).

## Constructs

| Construct | Denotation | Paper |
|---|---|---|
| `new()` | ρ ↦ ρ ⊗ \|0><0\| | §5.1 |
| `apply[U](v)` | ρ ↦ UρU†, where U is the interpretation of the FQC term | §5.1, §8.3 |
| `measure(q)` | Destructive measurement in the computational basis: the state splits into the blocks <b\|ρ\|b>, b = 0, 1, and the bit b is returned | §5.1 |
| `discard(v)` | Partial trace over the qubits of `v` | §5.1 |
| `if b then c1 else c0` | Case analysis on a bit: outcome 0 selects `c0`, outcome 1 selects `c1` | §1.3, §6.3, §7.1 |
| `for[N] x := t { body }` | The body composed with itself N times, threading the carried state | §14.1 |
| `while` (measured) | The supremum of the approximants described under [Measured loops](#measured-loops) | §15, §17, §18 |

### Typing and linearity

The implemented fragment uses `unit`, `qubit`, `bit` and products (§7.4). Qubit-bearing variables are linear: each is used exactly
once between rebindings, and every execution path consumes or returns every qubit it owns (§4.3). Bits and
units are classical and can be copied and dropped.

A variable assigned in at least one branch of an `if` is joined: both branches return it, and it is rebound
after the `if`. A classical variable assigned in only one branch keeps its previous value in the other. A name
first introduced in one branch is local to it.

In a loop, the type of the carried state is the same before and after every iteration (rule R1), and the
classical context outside the loop cannot be assigned to from inside it (rule R4) (§14.1, §15.3).

### Unitaries

The expression in `apply[...]` is a term of Free Quantum Computing (§8). Terms are built from structural
combinators, sequential composition, direct sum and tensor product, and two generators: the scalar ζ_k, a
primitive 2^k-th root of unity, and `V`, the square root of `X`.

- Each term is interpreted at a level k, the smallest level at which all its phases exist (§8.4). At level k
  the entries of its matrix lie in the ring Z[1/2][ζ_k], and the interpretation is computed in that ring with
  exact arithmetic (§8.3).
- `phase(a, d)` is the scalar e^(2πi·a/2^d); it requires k ≥ d.
- A qubit is the type `1 + 1`, with |0> the left and |1> the right summand; n qubits form a right-nested
  tensor product.
- The named gates (`H`, `S`, `T`, `CX`, `CCX`, ...) are defined as terms over the generators, not as opaque
  matrices.

### Measured loops

```
while x := init { measure guard; continue y => body exit y => done }
```

One iteration evaluates `guard` on the carried state, measures the resulting qubit, and routes outcome 0 to
`done`, which produces the result of the loop, and outcome 1 to `body`, which produces the next carried state.

The loop denotes the limit of its **approximants** L_m, m = 1, 2, ..., where L_m is the map that performs at
most m guard evaluations and discards the runs that would continue after the m-th (§17). The mass of the
runs still on the continuing path is the **tail mass** s_m. In the paper’s fixed-point semantics this is the
trace of the carried state after m applications of the continuation map. Totality on a given input requires
zero entry and component loss as well as s_m tending to 0 (§18.1–§18.3).

| Program | Loop | L_m | Tail mass s_m |
|---|---|---|---|
| `examples/exit_now.isa` | exits at the first guard evaluation (§21.2) | identity | 0 |
| `examples/fair_coin_while.isa` | continues with probability 1/2 (§21.3) | (1 − 2^-m) · identity | 2^-m |
| `examples/diverge.isa` | never exits (§21.1) | 0 | 1 |

## Intermediate representation

The IR (`ir/nodes.py`) is a typed, linear, let-bound term language in A-normal form with a unique name for
every binding. It is a term language rather than an instruction list because the semantics is compositional
and a measured loop is a cyclic wiring, not a jump.

| Source | IR |
|---|---|
| `x := new();` | `let x = new` |
| `x := apply[u](v);` | `let x = unitary[u, k] v`, with k the level of `u` |
| `b := measure(q);` | `let b = measure q` |
| `discard(v);` | `let () = discard v` |
| `if b then B1 else B0` | `let joined = case b of ...`, with one branch per outcome; each branch ends by returning the joined variables |
| `for[N] x := t { B }` | `let r = for[N] x = t { B }` |
| `while x := t { measure p; continue y => C exit y => E }` | a `while` node holding the initial value, the guard, and the two branches |
| blocks and statement sequences | nested `let` bindings |

Rebinding a name creates a fresh IR name: `q`, `q.1`, `q.2`, ....

A measured loop is defined one iteration at a time: `while_stage` (`ir/passes.py`) builds one guard
evaluation, with the exit branch on outcome 0, and `while_continue` builds the body that follows outcome 1.
The reversible backend unfolds loops with these two functions. The same functions give three passes that
write an approximant as IR (`lower_ir` applies them in order):

| Pass | Effect | Meaning preserved |
|---|---|---|
| `unroll_for` | Replaces `for[N]` by N copies of its body (§14.3). | Exactly. |
| `unroll_while(m)` | Replaces a `while` by m stages of guard, measurement and case; the `continue` branch of the last stage becomes `bottom`, the zero map. | The result denotes the approximant L_m. |
| `fold_constants` | Selects the branch of a `case` on a literal bit. | Exactly. |

`python isa.py ir FILE` prints the IR; with `--depth M` it prints the IR after these passes. The backends do
not depend on the passes: translating a program at depth m and translating its unrolled IR give the same
reversible program.

## Reversible form

Every program, with its loops unfolded to a finite depth, is equivalent to a program of the form

```
new ; u ; measure / discard
```

in which all qubits are allocated first, a single reversible FQC term `u` is applied, and all measurements and
discards happen at the end. The reversible backend (`reversible/translate.py`) computes this form. It is the
canonical execution model: the interpreter, the compiler and the exact tools are all defined on it.

| Construct | Reversible form |
|---|---|
| `new()` | a fresh wire in \|0> |
| `apply[u]` | the term `u`, read structurally |
| `measure(q)` | the wire is no longer acted on; it becomes a classical record, read at the end |
| `if b then c1 else c0` | `c0` under a negative control and `c1` under a positive control on the record of `b` |
| `discard(q)` | the wire is traced out at the end |
| `for[N]` | N copies of the body |
| `while` | one guard evaluation after another; where the loop is stopped, a flag wire marks the runs that would have continued |

### Steps

The backend produces the reversible program as a sequence of steps. Each step carries a **path**: the
conjunction of record values under which it happens. In the reversible reading a path is a set of positive and
negative controls.

| Step | Meaning |
|---|---|
| `New(wire)` | a fresh wire in \|0> |
| `Apply(term, wires)` | the FQC term on the given wires |
| `Measure(wire)` | the wire becomes a record |
| `Discard(wires)` | the wires are never read again |
| `Record(wire, sources)` | a new record that holds the bit returned by whichever branch of an `if` ran |
| `Route(a, b)` | the wires a and b exchange their contents, so that both branches of an `if` leave a qubit on the same wire |
| `Cut(flag)` | a loop is stopped: the flag wire is set, and runs with a flag set are not results |
| `Live(wires)` | bookkeeping for execution: the records that are still read |

### Unfolding of loops

How far a `while` loop is unfolded is decided by an **unfolding policy**, which the backend consults after
every guard evaluation:

- the fixed-depth policy stops every loop after m guard evaluations; the result is the approximant L_m. The
  compiler and the exact tools use it (`--depth`);
- the loop controller of the interpreter stops a loop when the mass on its continuing path is below a
  tolerance, or at a cap.

Both policies stop a loop with the same `Cut` step, so the mass that leaves a loop is accounted for in the
same way everywhere.

### Consumers

- **Execution** (`reversible/engine.py`), described in the next section.
- **OpenQASM generation** (`compiler/openqasm2_generator.py`), described in
  [openqasm-translation.md](openqasm-translation.md).
- **Controlled generators** (`translate()` and `reversible/gates.py`). Every `Apply` is read structurally as
  the generators V, X, SWAP and dyadic phases under controls, which gives the program as one gate list and
  as one FQC term (`isapi.py --term`). Two functions work on this form:

  - **Simplification** (`reversible/rewrite.py`). The gate list is reduced with equations of the FQC and
    controlled-operation theories, without evaluating matrices:

    | Rule | Equation |
    |---|---|
    | `vv` | V V = X |
    | `involution` | X X = id, SWAP SWAP = id |
    | `phase-sum` | ζ^a ζ^b = ζ^(a+b), ζ^(2^k) = 1 |
    | `complementarity` | C0(f) ; C1(f) = id + f |
    | `colour-change` | X ; C_v(f) ; X = C_(1−v)(f) |
    | `vzv` | V Z V = i Z |
    | `discard` | gates acting only on discarded wires are removed |
    | `commutation` | gates on disjoint wires, opposite controls and diagonal phases commute |

    Every rewrite removes at least one gate, so simplification terminates. It does not compute a normal form:
    two equivalent programs may simplify to different gate lists.

  - **Exact equivalence** (`reversible/equivalence.py`). Two programs denote the same channel if and only if
    their Choi matrices agree for every classical outcome. The matrices are computed in Z[1/2][ζ_k], so the
    answer is exact. Loops are compared as approximants at the given depth.

## Execution engine and reference interpreter

The engine (`reversible/engine.py`) executes the steps of the reversible program on a given input state.
It reads records as soon as they are made instead of at the end, which is the same channel because
measurement commutes with control.

- **State.** A finite set of branches. Each branch holds the values of its records and an unnormalised
  density matrix over its live wires.
- **Paths.** A step acts on the branches whose records satisfy its path; no quantum state is inspected.
- **Apply.** The matrix of the FQC term is computed exactly in Z[1/2][ζ_k] and converted to floating point
  only when it is applied to a density matrix.
- **Measure.** A branch splits into the outcomes 0 and 1. A branch whose trace is at most 1e-14 is dropped
  and its mass is reported as *mass dropped as numerically zero*.
- **Discard.** Partial trace.
- **Record and Route.** A record is copied; two wires are renamed.
- **Cut.** The branches on the path are removed and their mass is reported.
- **Live.** Records that are no longer read are forgotten, and branches that agree on the remaining records
  are merged by adding their density matrices. This keeps the number of branches small in long programs.

The engine executes a program while the backend is unfolding it, or a finished reversible program
(`reversible.engine.execute`).

The reference interpreter (`interpreter/interpreter.py`) is the engine together with the **loop
controller**, an unfolding policy that reads the engine's state. After every guard evaluation the controller
stops the loop if the mass on the continuing path is below the tolerance (`--tol`, default 1e-12) or if the
number of guard evaluations has reached the cap (`--max-iter`, default 10000). With the cap set to m, the
interpreter executes exactly the reversible program that the compiler emits at depth m, and the result is
L_m.

For every measured loop the interpreter reports the number of guard evaluations, the tail mass, whether the
loop converged within the tolerance, and the expected number of guard evaluations. A loop that stops at the cap
is reported with `converged=False`; its remaining mass is not part of the output. A loop on a path that no
branch takes is not executed and not reported.

### Inputs

The input state of the qubit parameters is supplied on the command line (`--state`), not by the program; the
default is |0...0>. Additional reference qubits (`--ref`) are not touched by the program and make its action
on entangled inputs observable. Parameters of type `bit` take their value from `--arg NAME=0|1`.

### Output

The result is a classical-quantum state: for every classical outcome (the tuple of returned bits), its
probability and the density matrix of the returned qubits followed by the reference qubits.

## Compile time and run time

| Compile time | Run time |
|---|---|
| Parsing, expansion of size parameters, typing and linearity | Measurement outcomes |
| Level inference and exact evaluation of FQC terms | Classical control that depends on them |
| Unrolling of `for` and `while` | |
| Folding of `bit` parameters and literal bits | |
| Allocation of qubit slots | |

## Implementation limits

| Limit | Value | Configuration |
|---|---|---|
| Loop tolerance of the interpreter | 1e-12 | `--tol` |
| Cap on guard evaluations in the interpreter | 10000 | `--max-iter` |
| Default unrolling depth of the backends | 32 | `--depth` |
| Trace below which a measurement branch is dropped | 1e-14 | fixed |
