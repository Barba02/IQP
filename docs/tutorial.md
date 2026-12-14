# Learning the compiler by playing with it

A hands-on course in 13 short lessons (about 4 to 6 hours in total, each lesson stands alone after Lesson 0).  Every lesson has the same shape:

- **Idea**: what the stage does and why it is designed that way.
- **Try it**: commands to run and read.
- **Exercise**: something to change or break.
- **Check yourself**: what you should have seen, and why (open it after you tried).

Commands work on Linux, macOS and Windows (PowerShell or cmd), run from the project folder.  Files for the exercises are in `playground/`.  Make mistakes freely: nothing here can damage the project, and `python -m pytest tests -q` tells you if you broke something real.

Notation: `python` means the Python from your virtual environment.

| Part | Lessons |
|---|---|
| A. Understand the pipeline | 0 map, 1 language, 2 frontend, 3 semantic analysis, 4 IR |
| B. Execute | 5 interpreter, 6 loops, 7 FQC gates |
| C. Compile | 8 OpenQASM, 9 Qiskit and equivalence |
| D. Test and debug | 10 reading tests, 11 writing tests, 12 debugging playbook |
| E. Go further | project ideas |

---

# Part A. Understand

## Lesson 0. The map

**Idea.** The program you write is never executed directly.  It is turned into successively simpler representations, and only the last two stages run anything:

```
 source text
    |  lexer + parser (ANTLR, grammar/Isa.g4)            frontend/
 parse tree                                              (ANTLR's own tree; used only briefly)
    |  AstBuilder (a visitor)                            frontend/ast_builder.py
 AST   (plain dataclasses, no ANTLR types)               frontend/ast_nodes.py
    |  semantic analysis                                 semantic/analyzer.py
 AST + type information (or error messages with positions)
    |  IR builder                                        ir/builder.py
 IR    (let-bound, SSA-like, `case` for `if`)            ir/nodes.py
    +------------------------------+
    |                              |
 interpreter                 backend passes: unroll for / while   ir/passes.py
 (the reference)             lowering of gates                    compiler/lowering.py
 interpreter/interpreter.py  OpenQASM 2.0 text                    compiler/openqasm2_generator.py
                                   |
                             Qiskit + Aer simulation              qiskit_integration/simulator.py
                                   |
                             statistical comparison with the interpreter
                                                                  qiskit_integration/equivalence.py
```

Why an IR in the middle?  The interpreter and the compiler must agree on what a program means.  If both read the same IR, a disagreement between them points at one of the two backends, not at the frontend.  The interpreter is the reference: when the compiled circuit disagrees with it, the compiled circuit is wrong until proven otherwise.

Why is the semantic analyser a separate stage?  The paper's typing rules (linearity of qubits, the loop rules R1 to R4) decide which programs have a meaning at all.  Everything after the analyser may assume those rules hold.

Folders at a glance: `grammar/` (the ANTLR file only), `frontend/`, `semantic/`, `fqc/` (the exact algebra for gates), `ir/`, `interpreter/`, `compiler/`, `qiskit_integration/`, `examples/`, `tests/`, `tools/` (report generator and the lab used below), `docs/`.

**Try it.**
```
python isa.py check examples/dephase.isa
python tools/lab.py stages examples/dephase.isa
```
The second command prints the AST, the IR and the OpenQASM of one program in one go.  Scroll through it once without trying to understand everything.

**Exercise.** Find, in the output, the line where the program measures a qubit, and then the line in the OpenQASM that does the corresponding thing.  Then find the `if` of the source in the IR and in the OpenQASM.  Use the table above to say in which file each translation happens.

<details><summary>Check yourself</summary>

The source `b := measure(a)` becomes `let b = measure a.1` in the IR and `measure q[1] -> m0[0];` in OpenQASM.  The source `if b then {Z} else {skip}` becomes `case b of 0 => ... 1 => ...` in the IR (file `ir/builder.py`) and `if(m0==1) z q[0];` in OpenQASM (file `compiler/openqasm2_generator.py`).  Note how the `else skip` branch has vanished in the circuit: doing nothing needs no instruction.
</details>

## Lesson 1. The language in ten minutes

**Idea.** The language is the one of the paper: types `unit`, `qubit`, `bit`, products; a handful of constructs.  Three rules shape everything:

1. **Qubits are linear.**  Every qubit variable must be used exactly once: no copying (no-cloning) and no silent dropping.  You either return a qubit, `measure` it, or `discard` it.
2. **Measurement is destructive and returns a bit.**  A bit can be used as often as you like.
3. **`if` only looks at bits.**  There is no quantum `if`; the paper calls the classical one `case`.

The full grammar is in `docs/syntax.md`.  The shortest interesting program:

```
proc coin() -> bit {
    q := new();           // a fresh qubit in |0>
    q := apply[H](q);     // Hadamard: now (|0> + |1>)/sqrt(2)
    b := measure(q);      // destructive: q is gone, b is a bit
    return b;
}
```
Note `q := apply[H](q)`: this does not "modify q in place"; it consumes the old q and binds a new qubit to the same name.

**Try it.**
```
python isa.py run playground/coin.isa
python isa.py run examples/dephase.isa --state +
python isa.py run examples/dephase.isa --state 0
python isa.py run examples/teleport.isa --state -
```
`--state` gives the quantum input as one character per qubit parameter: `0 1 + -`.  The output lists each classical outcome with its probability and, for each outcome, the state of the returned qubits.

**Exercises.**
1. Copy `playground/mine.isa` and write a program that applies `X` to `|0>` and measures it.  Predict the output before running.
2. Change `dephase` so it applies `H` instead of `Z` when the coin comes up 1.  Predict the final state for input `0`, then run it.
3. Write a program with two qubit parameters that applies `CX` (`apply[CX]((a, b))`) and run it with `--state 10`.  Predict.

<details><summary>Check yourself</summary>

1. `x := new(); x := apply[X](x); b := measure(x); return b;` gives outcome 1 with probability 1.
2. With probability 1/2 nothing happens (state `|0><0|`), with probability 1/2 `H` is applied (`|+><+|`), so the output is the mixture `[[0.75, 0.25],[0.25, 0.25]]`.  This is a mixed state: the program is a probabilistic mixture of two unitaries, and since the coin's result is not returned, you see the average.
3. `CX` with control 1 flips the target, so `|10>` becomes `|11>`.  The returned state is a 4x4 density matrix with a single 1 at position (3,3), counting from 0.
</details>

## Lesson 2. The frontend: tokens, parse tree, AST

**Idea.** The frontend has three jobs: cut the text into tokens (lexer), recognise the structure (parser), and build a tidy tree the rest of the compiler can use (AST).  ANTLR generates the lexer and parser from `grammar/Isa.g4`.  The AST is built by `frontend/ast_builder.py`, a visitor walking ANTLR's parse tree, and is made of plain Python dataclasses (`frontend/ast_nodes.py`) so that nothing after this stage depends on ANTLR.  The parse tree mirrors every grammar rule and every punctuation mark; the AST keeps only meaning.

**Try it.**
```
python tools/lab.py tokens playground/coin.isa
python tools/lab.py tree   playground/coin.isa
python isa.py ast          playground/coin.isa
```
Compare the `tree` output with the `ast` output for the same file.

**Exercises.**
1. In the parse tree, find where the parentheses of `measure(q)` appear.  Where are they in the AST?
2. Break the syntax on purpose: delete a `;` in `playground/mine.isa`, or open `playground/broken/b8_syntax.isa`.  Read the message and the position.
3. Open `grammar/Isa.g4`.  Find the rule that parses `if ... then ... else ...`.  Which label (the name after `#`) does it have, and which method of `ast_builder.py` handles that label?
4. (Needs Java; optional) Add a new keyword rule to the grammar, regenerate the parser with the command in the README, and see that the parser accepts it.  You will then also need a method in `AstBuilder`, or the new form will not reach the AST.

<details><summary>Check yourself</summary>

1. The parse tree contains literal `'('` and `')'` leaves under `MeasureTerm`.  The AST has `MeasureTerm(arg=Var('q'))`; punctuation carries no meaning, so it is gone.
2. The syntax error message names the position and what ANTLR expected; for the missing semicolon it says `missing ';' at 'return'`, pointing at the token after the gap, not at the gap.  That is normal for parsers: the error is detected at the first token that cannot continue the program.
3. `stmt: ... | 'if' value 'then' block 'else' block # IfStmt`, handled by `visitIfStmt` in `frontend/ast_builder.py`.
4. The grammar lives apart from the code on purpose (the brief asked for it): the generated files are in `frontend/generated/` and are the only place that changes when you regenerate.
</details>

## Lesson 3. Semantic analysis: the rules of the paper, enforced

**Idea.** Parsing accepts anything with the right shape.  The analyser (`semantic/analyzer.py`) decides whether the program obeys the paper's rules, and reports each violation with a source position and a code such as `linearity`, `type`, `R1`.  Typical rules:

- every variable is defined before use (`undefined`);
- a qubit is consumed exactly once (`linearity`), also across the two branches of an `if` (`branch-linearity`);
- types agree: `apply[H]` wants a `qubit`, an `if` condition wants a `bit` (`type`);
- gate names exist, and a gate's level is inferred from its FQC term (`fqc`);
- the loop rules of the paper §15.3 (`R1`, `R3`, `R4`, `loop-guard`);
- constructs outside the supported fragment are reported as `unsupported` instead of being ignored.

Why check linearity before running anything?  The interpreter and the generated circuit assume it.  A program that uses a qubit twice has no meaning in the paper's semantics, so the analyser, not the backends, is the place to refuse it.

**Try it.** Each file in `playground/broken/` has exactly one mistake:
```
python isa.py check playground/broken/b1_reuse.isa
python isa.py check playground/broken/b2_forgotten.isa
python isa.py check playground/broken/b3_copy.isa
python isa.py check playground/broken/b4_wrong_type.isa
python isa.py check playground/broken/b5_quantum_condition.isa
python isa.py check playground/broken/b6_unknown_gate.isa
python isa.py check playground/broken/b7_loop_types.isa
python isa.py check playground/broken/b8_syntax.isa
```
Before each run, say what you expect the error to be.

**Exercises.**
1. Fix every broken file so that `check` says `ok`.
2. Write a program that passes `check` although you expect it to fail, and find out why it passes.  (Hint: try declaring a qubit inside one branch of an `if` and discarding it there.)
3. Find the code that produces the `linearity` error in `semantic/analyzer.py`.  Which data structure tracks "consumed"?
4. Add a negative test for one of your programs (see Lesson 11).

<details><summary>Check yourself</summary>

- b1: using `q` twice gives two errors: the second use of `q`, and `s` never consumed.  The second error is a consequence of the first, which is typical: one mistake can produce a cascade, read from the top.  Fix: `s := apply[Z](r); return s;`.
- b2: `r` is created and never used.  Fix by `discard(r);` before the return.
- b3: `(q, q)` copies a qubit.  There is no fix that keeps the meaning: that is the no-cloning theorem.
- b4: `H` is a one-qubit gate; applying it to a pair is a type error.  Apply it to each qubit separately.
- b5: a qubit is not a bit.  Measure it first: `b := measure(q); if b then ...`.
- b6: the message lists the available gates.
- b7: the loop body must return the same type as the loop-carried state (R1): here the carried state is a qubit but the body returns `y`, a unit.
- b8: a syntax error, found by ANTLR before the analyser ever runs.
- Exercise 2: a variable declared in only one branch is local to that branch, so creating and discarding a qubit inside one branch is legal.  The analyser only joins variables assigned in a branch that already existed before it.
- Exercise 3: the analyser keeps a table of qubit variables with a `consumed` flag per variable; using a variable marks it, and the end of the procedure checks that none is unmarked.
</details>

## Lesson 4. The IR: what the rest of the compiler sees

**Idea.** The IR (`ir/nodes.py`) is a small term language in which every intermediate value is named once (`let x = ...`).  It is not a list of instructions: the paper's semantics is built from composable processes, and a measured loop is a feedback wiring rather than a jump, so a tree of lets, `case`s and loops preserves the structure of the paper better than a flat list with labels would.  The nodes are `Let`, `Return`, `New`, `Unitary`, `Measure`, `Discard`, `Case`, `For`, `While`, and `Bottom` (used only after unrolling, to mark "the computation was cut off here").

Variable names get a suffix when re-bound (`q`, `q.1`, `q.2`...) so that every name is defined once.  This is what makes `q := apply[H](q)` unambiguous.

Two backend passes work on the IR (file `ir/passes.py`): `unroll_for` replaces a counted loop by N copies of its body (exact), and `unroll_while` replaces a measured loop by a finite chain of stages (an approximation: Lesson 6).

**Try it.**
```
python isa.py ir playground/coin.isa
python isa.py ir examples/for_hadamard.isa
python isa.py ir examples/for_hadamard.isa --depth 3
python isa.py ir examples/nested_if.isa
```
In `for_hadamard`, the first output keeps the `for[3]` node; the second shows what the compiler sees after unrolling.

**Exercises.**
1. In the IR of `dephase`, find the `case`.  What does branch 0 do, and why?
2. Write a program with a `for[4]` loop and confirm the unrolled IR contains four `unitary` nodes.
3. Write a short function (Python) that walks an IR term and counts `Unitary` nodes.  Use `from tools.lab import ir_of` and the classes in `ir/nodes.py`.  Run it before and after unrolling.

<details><summary>Check yourself</summary>

1. Branch 0 (bit = 0, the `else`) returns `q` unchanged, branch 1 applies `Z`.  The paper's `case` is on the sum type `1 + 1`: outcome 0 is the left injection, which is why the `else` branch comes first.
2. Yes, with fresh names (`x#1`, `x#3`, ...), and `return` nodes that connect each copy to the next.
3. A possible solution:

```python
from tools.lab import ir_of
from ir import nodes as N
from compiler.pipeline import lower_ir

def count(t):
    if isinstance(t, N.Unitary): return 1
    if isinstance(t, N.Let):   return count(t.rhs) + count(t.body)
    if isinstance(t, N.Case):  return count(t.zero) + count(t.one)
    if isinstance(t, N.For):   return t.count * count(t.body)
    if isinstance(t, N.While): return count(t.predicate) + count(t.cont) + count(t.exit)
    return 0

ir = ir_of(open("examples/for_hadamard.isa", encoding="utf-8").read())
print(count(ir.entry_proc().body))                # 3, counting inside the for
print(count(lower_ir(ir).entry_proc().body))      # 3, now as three separate nodes
```
For a `while`, the first count is a count of the source, the second one depends on the depth.  Notice that `count` has to know every node type: that is the cost of a tree IR, and the reason `ir/passes.py` has a recursive traversal for every pass.
</details>

---

# Part B. Execute

## Lesson 5. The reference interpreter

**Idea.** The interpreter (`interpreter/interpreter.py`) executes the IR with exact quantum semantics, so that you can trust it as a reference.  Its state is a family of branches.  Each branch has a classical record (the bits measured so far, the variables), and an unnormalised density matrix over the qubits alive in that branch.  Its trace is the probability of that classical history.

- `new`: adds a qubit in `|0>`.
- `unitary`: conjugates the density matrix, `rho -> U rho U^dagger`.
- `measure`: removes the qubit and splits the branch in two, one per outcome.  Branch probabilities are the traces of the two blocks.
- `case`: sends each branch to the arm chosen by its own bit.  No quantum state is looked at.
- `discard`: the partial trace.
- At the end, branches with the same returned bits are summed.

Why density matrices and not state vectors?  Discarding and measuring-and-forgetting turn pure states into mixed ones; the density matrix is the natural object for the paper's completely positive maps, and branch probabilities fall out as traces.  The price: memory grows as 4^n, fine for tutorial programs.

**Try it.** The trace command shows every node, the number of branches coming in, and the total probability:
```
python tools/lab.py trace examples/dephase.isa --state +
python tools/lab.py trace playground/coin.isa
python tools/lab.py trace examples/teleport.isa --state +
```
In the `dephase` trace watch the `Measure` node (1 branch in, 2 out) and then the two arms of the `Case` (each carries mass 0.5).

**Exercises.**
1. Run `dephase` on `--state +`, `0` and `-`.  Explain the three outputs from the channel `rho -> (rho + Z rho Z)/2`.
2. Write a program that measures both halves of a Bell pair.  (Use `H` then `CX` to build it.)  Check that the outcomes are perfectly correlated.
3. Use the Python API to look at the same thing from code:
```python
from tools.lab import *
r = run(open("examples/dephase.isa", encoding="utf-8").read(), "+")
show(r)
print(r.distribution())                  # {(): 0.9999999999999997}: probability 1 up to rounding
print(r.total_mass, r.missing_mass)
```
4. Test the interpreter with a bell-pair input: `python isa.py run examples/teleport.isa --state bell --ref 1`.  What is the reference qubit, and why is it a better test than `--state +`?

<details><summary>Check yourself</summary>

1. `+` becomes the maximally mixed state (off-diagonals killed), `0` stays `|0><0|` (Z does nothing to it) and `-` also becomes the maximally mixed state.  Phase information is what the coin measurement destroys.
2. (A solution is in `playground/bell_measure.isa`.)  After `H` on `a` and `CX` from `a` to `b`, measure both: the outcomes are `(0,0)` and `(1,1)`, each with probability 1/2.  In the interpreter: two branches, one per first outcome; in each, the second measurement has only one possible outcome (the other branch has zero mass and is dropped).
4. `--ref 1` adds an extra qubit entangled with the program's input and never touched by the program.  If the output is again the same Bell pair, the program acted as the identity on the whole input space, not just on one test state.  This is how channels are tested: entanglement with a reference detects errors that a single input would hide.
</details>

## Lesson 6. Loops: the distinctive part of the paper

**Idea.** The `while` of the paper is a measured loop: each iteration evaluates a guard by measuring a qubit; outcome 0 exits, outcome 1 runs the body and repeats.  Its meaning is the limit of the finite approximants `L_1, L_2, ...`: the probability mass that exits within m guard evaluations.  The mass that is still looping after m steps is the tail `s_m`.  If the loop terminates with probability 1 the tail tends to 0; if it never terminates (Example 21.1), all the mass is lost and the denotation is the zero map.  Trace loss is part of the semantics, not an error.

The two backends treat this limit differently, which is the main design decision of the project:

- **Interpreter**: a host-Python loop controller.  It runs guard evaluations until the continuing mass drops below 1e-12, with a safety cap of 10000, and reports the tail mass and whether it converged.
- **Compiler**: OpenQASM has no loops, so the compiler unrolls m stages (default 32) and adds an explicit cut-off register that records "the loop wanted to continue after stage m".  The circuit denotes `L_m` plus a measurement of the tail.

**Try it.**
```
python isa.py run examples/fair_coin_while.isa --max-iter 1
python isa.py run examples/fair_coin_while.isa --max-iter 2
python isa.py run examples/fair_coin_while.isa --max-iter 3
python isa.py run examples/fair_coin_while.isa
python isa.py run examples/diverge.isa --max-iter 50
python isa.py run examples/exit_now.isa
python tools/lab.py trace examples/fair_coin_while.isa --max-iter 3
```
`--max-iter m` gives the approximant `L_m`.  Look at the total mass and the tail mass.  Then look at what the compiler makes of the loop:
```
python tools/lab.py stages examples/fair_coin_while.isa --depth 2
```

**Exercises.**
1. Fill in the table: m, total mass of `L_m`, tail mass.  Guess the formula for m = 4 before running it.
2. In the `trace`, at which node does the mass "leak" out of the loop at each guard evaluation, and how much?
3. In the OpenQASM at depth 2, find the cut-off register `cut0`.  Which two outcomes must have happened for `cut0` to be 1?
4. Read `examples/rus_hadamard.isa`.  This loop carries a qubit between iterations.  Run it with `--max-iter` 1, 2, 5 and the default.  What does the result converge to?
5. Make your own loop that never terminates.  Which number tells you so?
6. `python isa.py simulate examples/fair_coin_while.isa --depth 4 --shots 20000` compares the interpreter and Aer.  Explain what the "cut-off mass" lines mean and why both say about 0.0625.

<details><summary>Check yourself</summary>

1. For the fair coin, `L_m` has mass `1 - 2^-m` and the tail is `2^-m`: 0.5, 0.75, 0.875 for m = 1, 2, 3, and 0.9375 and 0.0625 for m = 4.  Each guard evaluation is a fair coin flip: half the remaining mass exits, the other half goes round again.
2. At each guard measurement the mass splits in two: in the trace, the `Return ()` of the exit arm receives half of the mass that arrived (0.5, then 0.25, ...), and the body (`New`, `Unitary`, `Return`) receives the other half.  The mass that has exited is what accumulates in the result; the mass that is still going round is the tail.
3. Both guard measurements `m0` and `m1` must have been 1; the circuit accumulates this conjunction in the flag qubits (`x q[1]`, `cx q[1],q[2]`) because OpenQASM 2 `if` can test only one register.
4. The total mass tends to 1 (0.5, 0.75, 0.97 for m = 1, 2, 5) and the conditional state tends to the mixture of `|0>` and `|+>` with weights 2/3 and 1/3, the matrix `[[0.8333, 0.1667],[0.1667, 0.1667]]` (`tests/test_interpreter.py` checks this).  At m = 2 the state is already that matrix; at m = 5 it is `[[0.8387, 0.1613],[0.1613, 0.1613]]`, because the longer paths, which are not yet exhausted, weigh differently.  The loop terminates with probability 1 even though the number of iterations is unbounded.
5. `diverge.isa` is the example: mass 0 and tail mass 1, `converged=False`.  The interpreter stops at the safety cap and says so; it never pretends the loop finished.
6. The tail mass is the probability that the loop was still running at depth 4: 1/16 = 0.0625.  The interpreter computes it exactly, Aer estimates it from 20000 shots, so the two agree only approximately (about 0.06 plus or minus 0.002).
</details>

## Lesson 7. Gates are terms: the FQC layer

**Idea.** In the paper, a gate is not a matrix but a term of Free Quantum Computing: built from generators (`V`, a phase `zeta`) and structural combinators by composition `@`, direct sum `+`, tensor `*`, `ctrl`, `inv`.  The compiler evaluates such terms exactly in a ring of numbers `Z[1/2][zeta]`, i.e. with integers and powers of a root of unity, with no floating point (`fqc/ring.py`).  `H`, `X`, `Z`, `S`, `T`, `CX` and the others are defined this way in `fqc/prelude.py`.  Floating point appears only when the matrix is applied to a state in the interpreter.

This matters for compilation: the compiler asks "which OpenQASM gate has this matrix, up to a global phase?" by comparing exact matrices, not approximate ones.

**Try it.**
```
python isa.py run playground/vv.isa --state 0
python isa.py compile playground/vv.isa
```
`vv.isa` applies `V @ V`: `V` is a square root of `X`, so two of them make `X`.  The interpreter flips `|0>` to `|1>`, and the compiler emits a single `x`.

Now look at the matrices:
```python
from fqc.prelude import lookup
from interpreter.interpreter import region_matrix
import numpy as np
V = lookup("V")
print(np.round(region_matrix(V, 2), 3))
print(np.round(region_matrix(V, 2) @ region_matrix(V, 2), 3))
```
(The second argument is the level `k` of the ring, 2 for `V`, 3 for `H`; the analyser computes it.)

**Exercises.**
1. Which of these does the compiler turn into a single OpenQASM gate: `S @ S`, `H @ H`, `H @ X @ H`, `T @ T @ T @ T`?  Predict, then compile.
2. Try `apply[ctrl(V)]` on a pair of qubits.  The compiler has no `cv` gate.  What does it do, and how do you know the result is flagged?  Try `--exact-only`.
3. Try `apply[ctrl(CH)]` on three qubits.  What happens, and why is that a better outcome than guessing?
4. (Advanced) Add a new named gate to `fqc/prelude.py` built from existing terms (say `Sx = V`), recompile `check`, and use it in a program.

<details><summary>Check yourself</summary>

1. `S @ S` gives `z`, `H @ X @ H` gives `z` (conjugating X by H gives Z), `T @ T @ T @ T` gives `z`, and `H @ H` is the identity: nothing is emitted.  The compiler matches the whole region's matrix against its gate library, so it finds the simplest equivalent, not a gate-by-gate transcription.
2. It is allowed (decision D8): the region is lowered with double-precision rotation angles (`cu3`, `u1`), the CLI prints a note on stderr, and the `.qasm` header contains a `NOTE` line.  `--exact-only` turns this into a compile error.  The point: an approximation is never silent.
3. A compile error that says no exact lowering exists.  Guessing would silently change the program.
4. The prelude is a dictionary from names to constructor functions.  Add the line `"Sx": t.Vterm,` below the `"V"` entry, and `apply[Sx @ Sx](q)` compiles to a single `x`, just like `V @ V`.  Remove the line afterwards, or keep it if you want the alias.
</details>

---

# Part C. Compile

## Lesson 8. Reading the OpenQASM

**Idea.** OpenQASM 2.0 is much weaker than the language: no loops, no `if` with blocks (only `if(creg==n) gate`), no way to test two registers at once, no reusing a measured qubit without `reset`.  `docs/compatibility.md` lists every gap and how it is bridged.  Four mechanisms are worth knowing:

1. **Slot recycling**: `new` takes a free qubit slot; after a `measure` or `discard` the slot is `reset` and freed.  The fair-coin loop uses 3 qubits at depth 2 and at depth 64 alike.
2. **One classical register per measurement** (`m0`, `m1`, ...), so that a later condition can name it: `if(m0==1)`.
3. **Flag registers for nested conditions**: `if(a) { if(b) ... }` needs "a and b".  The compiler computes this into two ancilla qubits and measures the result into a register (`f0`); see `nested_if`.
4. **Cut-off registers** for unrolled loops (Lesson 6).

**Try it.**
```
python isa.py compile examples/dephase.isa
python isa.py compile examples/nested_if.isa
python isa.py compile examples/teleport.isa
python isa.py compile examples/swap_join.isa
```
Read each line, and map it back to the source.

**Exercises.**
1. In `nested_if`, find the lines that compute the flag `f0`.  Which inputs does it combine?
2. In `teleport`, find the two classically controlled corrections.
3. In `swap_join`, an `if` returns different qubits from its two branches, and the compiler has to bring them into the same slot.  Find the conditional swap (three `cx` gates).
4. Edit a source program, recompile, and use a diff tool to see exactly which output lines changed.
5. Compile at different depths: `python isa.py compile examples/fair_coin_while.isa --depth 4 -o d4.qasm`, then `--depth 8`.  How does the file length grow?  How many qubits?

<details><summary>Check yourself</summary>

1. The flag combines `m0==1` (outer condition) and `m1==0` (inner condition): `if(m0==1) x q[2]; if(m1==0) cx q[2],q[3]; measure q[3] -> f0[0];`.  The ancilla `q[3]` ends as 1 exactly when both hold; measuring it gives a register the next `if` can test.
2. `if(m1==1) x q[2];` and `if(m0==1) z q[2];`: the two measured bits of Alice's qubits steer an X and a Z correction on Bob's qubit.
3. `if(m0==1) cx q[1],q[0]; if(m0==1) cx q[0],q[1]; if(m0==1) cx q[1],q[0];`: a swap built from three CNOTs, applied only when the coin came up 1.
5. Length grows linearly in the depth (about ten lines per stage), the qubit count does not grow.
</details>

## Lesson 9. Running the circuit: Qiskit, Aer, and the equivalence check

**Idea.** `compile` stops at text.  `simulate` goes on: it loads the OpenQASM text into Qiskit as a circuit, prepares the same input state, runs it on the Aer simulator, and compares with the interpreter.  Two things make this nontrivial:

- Aer samples.  With 20000 shots each probability has a statistical error of about 0.003, so the comparison is statistical: a chi-square test on the joint distribution of classical outcomes (including the cut-off outcome), total variation distance, and, for the returned qubits, the distance between the conditional states against a shot-derived tolerance.
- Syntactically valid OpenQASM is not necessarily correct compilation.  The check exists to catch exactly the cases where the generator produces a legal but wrong circuit.

Only `qiskit_integration/simulator.py` imports Qiskit.

**Try it.**
```
python isa.py simulate examples/dephase.isa --state +
python isa.py simulate examples/teleport.isa --state bell --ref 1
python isa.py simulate examples/fair_coin_while.isa --depth 4
python isa.py simulate examples/rus_hadamard.isa --depth 8 --shots 50000
```
Read `equivalent`, the TV distance, the chi-square p-value, and the state distances.

**Exercises.**
1. Run the same `simulate` with `--seed 1`, `--seed 2` and `--shots 200`.  What changes?  Does `equivalent` stay true?
2. Sabotage the compiler on purpose: in `compiler/openqasm2_generator.py`, the method that produces a guard (it returns a string like `if(m0==1) `) is around line 173.  Change `{v}` to `{1 - v}` to invert every condition.  Run `python isa.py simulate FILE` on `examples/dephase.isa --state +`, then on `examples/teleport.isa --state +`, then on `examples/nested_if.isa --state 00`, and finally `python -m pytest tests -q`.  Then undo your change.
3. Read `tests/test_equivalence.py`'s "negative controls".  Why does a good test suite need tests that are supposed to fail?

<details><summary>Check yourself</summary>

1. The frequencies and p-values move slightly; with 200 shots the tolerance is wider, and `equivalent` should stay true: the test is designed so that a correct compiler passes with high probability and a wrong one fails.
2. With the inverted condition, `dephase` still reports `equivalent: True`: it applies Z on a fair coin, and a fair coin has no preferred side, so inverting it gives the same channel.  `teleport` and `nested_if` report `equivalent: False`: they depend on which outcome triggers a correction.  `pytest` reports 13 failures: one in the text-comparison tests, and twelve in the Aer-based equivalence tests and the CLI.  The lesson is twofold: a bug can be invisible on one example, so test with many, and textual tests of the generator catch far fewer mistakes than the statistical comparison.  The lesson: textual tests of the generator are not enough; the statistical comparison catches mistakes the generated text alone cannot.
3. A check that has never been seen to fail proves nothing.  Negative controls (wrong gate, wrong depth, missing feed-forward, wrong swap routing) show that the equivalence check can see bugs of the kind it is supposed to detect.
</details>

---

# Part D. Test and debug

## Lesson 10. Reading the test suite

**Idea.** There is one test file per component, and tests are written against the paper wherever possible, so that a failing test means the code departs from the paper.  Run everything:
```
python -m pytest tests -q
```
Run only one part:
```
python -m pytest tests/test_semantic.py -q
python -m pytest tests -q -k loop
python -m pytest tests/test_interpreter.py -v
```

| File | What it pins down |
|---|---|
| `test_fqc.py` | exact ring arithmetic, V squared is X, gates are unitary |
| `test_frontend.py` | parsing, AST shape, syntax errors with positions |
| `test_semantic.py` | 19 programs that must be rejected, and with which code |
| `test_ir.py` | unrolling preserves the interpreter's result |
| `test_interpreter.py` | the paper's own numbers: dephasing channel, teleportation is the identity, `tr L_m = 1 - 2^-m`, expected guards 2, Examples 21.1 and 21.2 |
| `test_lowering_and_qasm.py` | gate matching, text of the OpenQASM, slot count, cut-off registers |
| `test_equivalence.py` | interpreter against Aer for 19 cases, and 4 negative controls |
| `test_cli.py` | the command line |

**Exercises.**
1. Open `tests/test_interpreter.py` and find the test of the fair-coin tail mass.  Which value from the paper does it assert?
2. Make a test fail on purpose: change an expected number, run only that test, read the failure.  Then undo.
3. Run `python -m pytest tests -q -x` after the sabotage in Lesson 9: `-x` stops at the first failure.  What does that tell you about where to look first?
4. Run `python -m pytest tests -q --durations=5`.  Which tests are slowest, and why?

<details><summary>Check yourself</summary>

1. The tail after m guard evaluations is `2^-m` and the mass of `L_m` is `1 - 2^-m` (paper §21.3).
3. The first failure usually is the shortest path to the cause, here the CLI test.  Then run the failing test alone with `-v` and read the assertion.
4. The Aer equivalence tests: each compiles a circuit, simulates thousands of shots, and runs the interpreter.
</details>

## Lesson 11. Writing your own tests

**Idea.** A test is a small program with a predicted result.  The helpers in `tests/helpers.py` do the plumbing: `ir_from_source(src)` turns a string into IR, `load_ir(name)` loads an example, `error_codes(src)` returns the set of error codes of a program that should be rejected, `rand_ket(n, seed)` makes a random input state.

The three kinds of tests you will write:

1. **Reject** (semantic): the program must be refused with a specific code.
2. **Oracle** (interpreter): the result must equal a value derived by hand or from the paper.
3. **Equivalence** (compiler): interpreter and Aer must agree.

Put your own tests into a new file, `tests/test_mine.py` (a ready-made copy is `tests/test_tutorial_examples.py`):

```python
import numpy as np
from tests.helpers import error_codes, ir_from_source, rand_ket
from interpreter.interpreter import Interpreter
from interpreter import states
from qiskit_integration.equivalence import compare


# 1. reject
def test_cloning_is_rejected():
    assert "linearity" in error_codes("proc f(q : qubit) -> (qubit * qubit) { return (q, q); }")


# 2. oracle: X flips |0> to |1> with certainty
def test_x_flips_zero():
    ir = ir_from_source("proc f() -> bit { q := new(); q := apply[X](q); b := measure(q); return b; }")
    r = Interpreter(ir).run()
    assert abs(r.distribution()[(1,)] - 1.0) < 1e-12


# 2b. oracle: H applied twice is the identity (state in, same state out)
def test_hh_is_identity():
    ir = ir_from_source("proc f(q : qubit) -> qubit { q := apply[H](q); q := apply[H](q); return q; }")
    psi = rand_ket(1, seed=3)
    r = Interpreter(ir).run(state=psi)
    assert np.allclose(r.unconditional_state(), np.outer(psi, psi.conj()), atol=1e-12)


# 3. equivalence on a random input
def test_cx_pair_matches_aer():
    ir = ir_from_source("proc f(a : qubit, b : qubit) -> qubit * qubit { (a, b) := apply[CX]((a, b)); return (a, b); }")
    rep = compare(ir, rand_ket(2, seed=5), 0, depth=4, shots=20000)
    assert rep.ok, rep.summary()
```
Run it:
```
python -m pytest tests/test_mine.py -v        # or tests/test_tutorial_examples.py
```

**Exercises.**
1. Run the file above.  Then change one expected value so that a test fails, and read pytest's explanation.
2. Add an oracle test for the paper's Example 21.3: with `max_iter=m` the total mass is `1 - 2**-m` (use `examples/fair_coin_while.isa` with `load_ir`).
3. Add a reject test for each of the other error codes in Lesson 3.
4. Property test: for any loop-free program of your choice, `r.total_mass` must be 1.  Write it for three programs.  (Why does this fail to hold for `while`, in general?)
5. A bug hunt: write an equivalence test for a program of your own where you suspect the compiler might be wrong (nested `if` inside a `for`, say).  If it passes, that is a result too.

<details><summary>Check yourself</summary>

2. 
```python
from tests.helpers import load_ir
def test_fair_coin_mass():
    ir = load_ir("fair_coin_while")
    for m in (1, 2, 3, 6):
        assert abs(Interpreter(ir, max_iter=m).run().total_mass - (1 - 2**-m)) < 1e-12
```
4. Without loops, every primitive preserves trace (the language is total), so the mass is 1.  A `while` may lose mass (the tail), which is the paper's trace-nonincreasing semantics.
</details>

## Lesson 12. A debugging playbook

When something looks wrong, first decide at which stage the first wrong thing appears.  Go down the pipeline, and stop at the first stage whose output you cannot explain.

| Symptom | Where to look | How |
|---|---|---|
| "syntax error" | frontend | `python tools/lab.py tokens FILE` shows how the lexer cut the text; the error position is the first token that cannot continue the program, often one token after the real mistake |
| A program is rejected and you think it should not be | semantic analysis | `python isa.py check FILE`; read the first error; open `semantic/analyzer.py` at the code named in brackets |
| The AST has the wrong shape | `frontend/ast_builder.py` | `python isa.py ast FILE`, compare with `python tools/lab.py tree FILE` |
| The IR does not look like the source | `ir/builder.py` | `python isa.py ir FILE`; names with suffixes are re-bindings |
| Interpreter output is not what you expect | interpreter | `python tools/lab.py trace FILE --state S`; look for the node where the mass or the number of branches changes in an unexpected way |
| The compiled circuit is not what you expect | `compiler/` | `python isa.py compile FILE`; `python isa.py ir FILE --depth M` shows the IR the generator received; then read the generator method for the node in question |
| `simulate` says `equivalent: False` | compiler or harness | look at which line fails (TV distance, cut-off mass, state distance); reproduce with a smaller program, `--depth 2`, many shots, and compare the QASM by hand |
| A loop gives `converged=False` | interpreter | expected for non-terminating loops; otherwise increase `--max-iter` and look at the tail |
| A compile error mentions "decision" | `compiler/lowering.py` | the gate region has no exact lowering; see Lesson 7 |

Three habits that save hours:
- **Shrink the program** until the bug is a few lines, then keep that as a test.
- **Trust the interpreter first**, because it is the reference; when it contradicts the paper, fix it first and the compiler second.
- **Never judge a circuit by looking at it alone**: simulate it, with a state that is not an eigenstate of the gates, otherwise many bugs hide (a dephased `|+>` hides a wrong branch, for instance).

---

# Part E. Go further

Projects, roughly in order of difficulty.  For each one, say first which stage(s) it touches.

1. **A new example.**  Write an example of your own (quantum coin flipping, a repeat-until-success loop of your design), compare interpreter and Aer, and add it to `examples/`.  Touches nothing else.
2. **Gate statistics pass.**  A function `count_gates(ir)` that returns a dictionary gate name -> count, and a `python isa.py stats FILE` command that prints it.  Touches `ir/` and `isa.py`.
3. **Constant-pair simplifier.**  An IR pass that removes `H; H` (two adjacent identical self-inverse gates on the same qubit).  Prove with the interpreter, and with a test, that the result is semantically identical.  Touches `ir/passes.py`.
4. **Loop convergence plot.**  Plot total mass of `L_m` against m for `fair_coin_while` and `rus_hadamard` (matplotlib).  A script in `tools/`.
5. **Different depth per loop.**  Today `--depth` applies to every loop.  Allow `--depth loop1=8,loop2=32`.  Touches `ir/passes.py`, `compiler/pipeline.py`, `isa.py`.
6. **Explain the cut-off.**  The compiled circuit measures "the loop wanted to continue after stage m".  Extend the `simulate` report with a one-line interpretation: "estimated probability that the loop needed more than m guard evaluations".
7. **A language question for the paper.**  Section 15 types the loop with four roles (input, loop-carried state, residual, output).  Find a program where the residual is non-trivial (not `()`).  Does the compiler handle it?  If you find a gap, write it down in `docs/semantics.md` under limitations: finding gaps is a legitimate result of the project.

---

# Appendix

## Questions to keep in mind while reading the code
- Why does `measure` return a bit but consume a qubit?  (Linearity, §4.3)
- Why is `if` called `case` in the IR?  (The paper's classical case analysis on `1 + 1`; this is where outcome 0 = left comes from.)
- Where does the compiler lose information, and where does it only change representation?  (Representation: `for`, nested `if`, gates.  Approximation: `while` at finite depth, numeric lowering of unusual gates, global phase of regions.  Each is reported.)
- Why is the interpreter slow for many qubits?  (Density matrices: 4^n.)
- What would have to change to support procedure calls?  (D6 excluded them; the analyser reports "unsupported".  You would touch the analyser, the IR builder and both backends.)

## Cheat sheet
```
python isa.py check|ast|ir|run|compile|simulate FILE [options]
python tools/lab.py tokens|tree|stages|trace FILE [--depth M] [--state S] [--max-iter N]
python tools/make_examples_report.py          # regenerate docs/examples.md
python -m pytest tests -q [-x] [-k WORD] [-v] [--durations=5]
options: --state 0|1|+|-|bell  --ref N  --depth M  --max-iter K  --shots N  --seed S  --exact-only  -o FILE
```
Python prompt:
```python
from tools.lab import *     # ir_of, run, show, qasm, tokens, tree, stages, trace
```
