# Language, IR and interpreter semantics

Source of truth: F. Barbieri, *A Unified Programming Language for Quantum Computation* (paper/; the PDF file name carries an earlier title; section numbers are the paper's).  The paper defines abstract syntax and denotations; it gives no concrete syntax.  Classification used below: **D** = defined in the paper, **I** = inferred from it, **U** = unspecified, a design decision (listed in "Decisions").

## 1. What is defined, inferred and unspecified

| Concept | Status | Where / how it is implemented |
|---|---|---|
| Types 1, qubit, bit = 1+1, tensor | D (§4, §7.1) | `semantic/types.py`.  `A+B` in general, `fin(n)`, registers: parsed, reported "unsupported" (D6). |
| Linear use of qubits, classical copying/dropping | D (§4.3) | `semantic/analyzer.py`, code `linearity`. |
| Primitives: new, measure, discard, unitary, case | D (§5.1, §6.3) | IR nodes `New`, `Measure`, `Discard`, `Unitary`, `Case`. |
| `measure` is destructive, returns a bit | D (§5.1) | Interpreter removes the qubit; generator resets the slot. |
| `if b then c1 else c0` = case, outcome 0 = inl, 1 = inr | D (§1.3, §7.1) | `Case.zero` / `Case.one`. |
| `for[N]` with loop-carried state, no counter variable | D (§14.1) | `For` node; N literal. |
| Measured `while`: guard = measure of a qubit; typing rules R1 to R6 | D (§15.2, §15.3, §1.3) | `While` node + analyzer (`R1`, `R3`, `R4`, `loop-guard`). |
| Denotation of `while` as supremum of approximants; tail mass | D (§17, §18) | Interpreter loop controller; compiler unrolling. |
| FQC unitary terms, level k, exact ring Z[1/2][zeta_k] | D (§8) | `fqc/`. |
| Examples 21.1, 21.2, 21.3, 10 (dephasing) | D | Examples and test oracles. |
| Concrete syntax of everything above | **U** | Proposal (approved D1) in `grammar/Isa.g4`; FQC expression syntax approved (D7). |
| Imperative statements (`x := t; ...`) as sugar for let | I (§10 uses them) | Elaboration in `ir/builder.py`. |
| Join rule for `if` (which variables flow out of branches) | **U** | Only variables assigned in a branch are joined (approved with D1). |
| Definitions of H, S, T, Y, CX, CY, CZ, CH, CCX, SWAP as FQC terms | I (the paper fixes the generators V, zeta and the structural combinators; the named gates are derived) | `fqc/terms.py`, verified exactly (V² = X, VSV = SVS, unitarity). |
| Meaning of non-terminating loops | D (§18.6: mass lost) | Reported as tail mass, never renormalised. |
| Input states for entry procedure parameters | **U** | Supplied by the driver (N1). |
| Safety cap on guard evaluations in the interpreter | **U** | Needed so that Example 21.1 terminates: `max_iter` (default 10000), always reported. |

## 2. Concrete syntax (summary; grammar in `grammar/Isa.g4`)

```
proc NAME(x : type, ...) -> type { stmt* }
stmt  ::= pattern := term ;  |  if value then {..} else {..}  |  discard(value) ;  |  skip ;  |  return value ;
term  ::= value | { block } | new() | apply[fqc](value) | measure(value)
        | for[N] x := term { block }
        | while x := term { measure term ; continue y => { block } exit y => { block } }
value ::= x | () | 0 | 1 | (value, value)
fqc   ::= NAME | id[T] | swap_plus[A,B] | swap_times[A,B] | assoc_plus/assoc_times/dist[A,B,C] | unit_plus/unit_times/absorb[A]
        | phase(a,d) | inv(u) | ctrl(u) | u @ v (v first) | u + v | u * v      (precedence: * > + > @)
```
Multi-qubit gates take right-nested tuples: `CCX` takes `(a, (b, c))`.

## 3. AST to IR

The AST (`frontend/ast_nodes.py`, dataclasses with source spans) has no ANTLR types; `frontend/ast_builder.py` is the only module that sees the parse tree.  The IR (`ir/nodes.py`) is a typed, let-bound term language in A-normal form with unique (SSA) names; it is not an instruction list because the paper's semantics is compositional over morphisms and a measured loop is a cyclic wiring, not a jump.

| AST | IR |
|---|---|
| `x := new()` | `Let(x, New)` |
| `x := apply[u](v)` | `Let(x, Unitary(fqc u, level k, label, v))`, k from §8.4 |
| `b := measure(q)` | `Let(b, Measure(q))` |
| `discard(v)` | `Let((), Discard(v))` |
| `if b then B1 else B0` | `Let(join_vars, Case(b, zero = B0 ; return join_vars, one = B1 ; return join_vars), rest)` |
| `for[N] x := t { B }` | `Let(r, For(N, x, init, B), rest)` |
| `while x := t { measure p; continue y => C exit y => E }` | `Let(r, While(x, init, predicate p, C, E, roles U/W/B), rest)` |
| blocks / statement sequences | flattened lets |

Backend passes (`ir/passes.py`, `compiler/pipeline.py`) rewrite the same IR: `unroll_for` (exact, §14.3), `unroll_while(m)` (denotes L_m; stage j = predicate, `measure`, `Case(exit | continue)`, continue branch of stage m = `Bottom`), `fold_constants`.  Semantic preservation is tested by running the interpreter on the IR before and after each pass (`tests/test_ir.py`) and by the circuit-level comparison.

## 4. Interpreter (`interpreter/interpreter.py`)

* **State.** A finite family of branches (classical environment, unnormalised density matrix over the live qubits).  The trace of a branch is the probability of its classical history; nothing is renormalised.  This is the classical-quantum state of §2.5.
* **When measurements happen.** At the `Measure` node, destructively: the branch splits into outcome 0 and outcome 1 with blocks `<b|rho|b>` over the remaining qubits.  Branches of numerically zero trace (<= 1e-14) are dropped and counted in `dropped_mass`.
* **Outcome storage.** In the branch's classical environment under the bound variable.  Branches with equal environments and values are merged (their density matrices add) after relabelling qubits canonically.
* **Conditions.** `Case` partitions branches by the scrutinee bit; no quantum state is inspected.
* **Unitaries.** `R_k(u)` is computed exactly in the ring and converted to floating point only when applied to the density matrix.
* **Counted loops.** N sequential body runs, carried value threaded through.
* **Measured loops (loop controller, D2/D5).** Host-Python loop: evaluate the predicate, measure the guard qubit, route outcome 0 to the exit block and outcome 1 to the continue block (which yields the new carried value), repeat.  Only the carried value survives an iteration (R4: the classical context is immutable).  Termination: stops when the continuing mass drops below `tol` (default 1e-12), or after `max_iter` guard evaluations (default 10000; setting it to m yields exactly the approximant L_m).  Reported per loop: iterations, tail mass `s_m`, mass at the last guard, `converged`, per-iteration exit/continue masses, expected number of guard evaluations.  Mass that never exits is lost, as in the paper.
* **Compile time vs run time.** Compile time: parsing, typing, level inference, FQC matrix evaluation of regions, `for` unrolling, `while` unrolling to depth m, constant folding of bit parameters and literal bits, slot allocation.  Run time: everything that depends on measurement outcomes.
* **Known limitation.** The loop controller approximates the supremum from below by finitely many iterations; the error is the reported tail mass.  A loop that diverges (Example 21.1) is stopped by the cap and reported with `converged = False`.

## 5. Decisions

| # | Decision | Status |
|---|---|---|
| D1 | Concrete syntax as in section 7 of `phase0_analysis.md`, applied consistently | Approved |
| D2 | Compiler unrolls `while` to a default depth with a cut-off flag; interpreter uses an external loop controller | Approved; default depth first 8, raised to 32 (D9) |
| D3 | No classical expression sugar | Approved |
| D4 | FQC terms are in scope | Approved |
| D5 | Interpreter runs until continuing mass < 1e-12 | Approved; safety cap 10000 added (needed for Example 21.1) |
| D6 | v1 scope: measured while only, one entry proc, no calls, no registers | Approved (default) |
| D7 | Concrete syntax of FQC expressions inside `apply[...]` (section 2) | **Approved** |
| D8 | Numeric (double-precision) synthesis of 1-qubit / controlled-1-qubit regions outside the gate library | **Approved**: allowed by default, always flagged; `--exact-only` refuses |
| D9 | Default unrolling depth raised to 32 ("much deeper"); interpreter cap 10000 | Approved / set; both configurable |
