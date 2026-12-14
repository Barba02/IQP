# ISA compiler and interpreter: Phase 0 analysis

Source: F. Barbieri, "A Unified Programming Language for Quantum Computation" (57 pages, the attached PDF). Section numbers (§) below refer to that paper. The project wiki mentions a 53-page earlier revision; this analysis uses the attached 57-page version as the only primary reference.

Labels used for every concept:

- **[D]** explicitly defined in the paper (section given)
- **[I]** inferred from the paper (the inference is stated, so you can reject it)
- **[U]** unspecified, so a design decision is needed (collected in section 5)

---

## 0. Summary

1. The paper specifies a **semantics**, not a concrete language. It gives an abstract term syntax (§7.1, §15.2), a few imperative fragments (the `proc dephase` example in §10 and the informal `while (measure(p)) { ... }` in §21.3), typing rules (§7.2, §14.1, §15.3), and a denotational semantics in the category F of completely positive trace-nonincreasing (CPTN) maps. There is no lexical syntax, no operator precedence, no gate-name table and no procedure-call syntax. A minimal concrete syntax therefore has to be proposed and approved (section 7).
2. The paper's classical computation is much smaller than the task description assumes. Classical data are bits, finite sums, pairs and units. The only classical operation is **case analysis** (`case`/`if`). There are no integer variables, no arithmetic, no boolean operators and no general classical post-processing [D, §4.1, §7.1]. Anything beyond case analysis would be an invented construct, so it needs your decision (D3).
3. Counted `for[N]` loops are plain finite composition. Unrolling them is exact [D, §14.3]. This is the part of the loop formalism that compiles to OpenQASM 2.0 without loss.
4. Measured `while` loops denote the **least fixed point** `L = sup_m L_m`, `L_m = Σ_{j<m} E∘T^j` [D, §15.4, Thm 17.4]. The paper states explicitly that a finite unrolling denotes only the approximant `L_m ⊑ L` and "cannot be implemented by an unspecified finite unrolling" [D, §11.5, §14.3]. OpenQASM 2.0 has no loops or jumps, so every OpenQASM translation of `while` is such an approximant. I tested one design that keeps the accounting exact: unroll to depth m and record a "cutoff" flag. It reproduces `L_m` and the tail mass `s_m` in Qiskit Aer (section 11.3). Your decision is needed (D2).
5. The paper itself prescribes the test oracles for loops: Examples 21.1 to 21.5 (§25.1 item 9). The interpreter should reproduce those numbers exactly (section 13).
6. The toolchain is feasible in the sandbox: ANTLR 4.13.2 with the Python runtime, Qiskit 2.6.3, Qiskit Aer 0.18.4 and pytest all work. Qiskit imports OpenQASM 2.0 `if`, `reset` and mid-circuit `measure`, and Aer executes them (section 11.3 and the appendix).

---

## 1. Motivation and programming model

| Topic | Status | What the paper says |
|---|---|---|
| Goal | [D §1.1] | A "small, inspectable imperative language and compiler with equationally tractable reversible regions and an explicit effect/control layer". |
| Semantic domain | [D §1.2, §2.2] | Finite-dimensional C\*-algebras. Processes are CPTN maps; channels (CPTP) are the total subclass. Schrödinger picture. |
| Two-level architecture | [D §1.1, §8.5] | F gives process semantics. A reversible FQC/Π core gives phase-sensitive unitary regions. Staton-style effects give allocation, measurement and discard. The surface language gives classical data, conditionals and loops. |
| Implemented fragment | [D §1.1, §25.1] | Finite data types and bounded iteration, denoting morphisms in the total subcategory FTP. Unbounded `while` is a "separately delimited extension". |
| Quantum/classical split | [D §4.1–4.3] | Types `1 \| qubit \| A⊗B \| A+B`, with `bit = 1+1` and `fin(n) = 1+…+1`. A judgment `Γ; Δ ⊢ t : A` separates reusable classical variables (Γ) from linear quantum resources (Δ). |
| Classical state | [D §2.5, §4.2] | A classical-quantum state is a direct sum of blocks `(ρ_0, …, ρ_k)`. The block trace is the probability of that classical outcome. Classical data are never in superposition. |
| Quantum sums vs classical alternatives | [D §3.4, §6] | Hilbert-space direct sums (coherent) and algebra direct sums (classical alternatives) are different. Source-level `case` always means the classical one. |
| Global phase | [D §3.2–3.3] | A unitary enters the semantics as `ρ ↦ UρU†`, which forgets global phase. A source-level conditional cannot inspect the phase representative. |
| No renormalisation | [D §1.3, §18.6] | States are subnormalised and "never renormalised in the middle of a semantic computation". A normalised view is post-processing, reported together with the probability of the conditioning event. |

## 2. Syntax: what is defined and what is not

Abstract syntax [D §7.1, §14.1, §15.2]:

```
v ::= x | () | 0 | 1 | (v,v) | inl v | inr v
t ::= return v | let x = t in t | new() | apply[U](v) | measure(v) | discard(v)
    | case v of inl x => t | inr y => t
    | for[N] x := t { t }
    | while x := t { guard t; continue y => t; exit y => t }
sugar:  measure tp   ≡  guard let (q,y) = tp in case measure(q) of inl z => inl y | inr z => inr y
        if b then c1 else c0  ≡  case b of inl z => c0 | inr z => c1
```

Imperative fragments that appear in the paper:

```
proc dephase(q : qubit) -> qubit {          // §10
    a := new();  a := apply[H](a);  b := measure(a);
    if b then q := apply[Z](q); else skip;
    return q;
}
while (measure(p)) { p := H|0> }            // §21.3 title, informal
```

| Item | Status |
|---|---|
| Values, term forms, `if` as sugar for `case`, polarity `0 = inl = false/exit` and `1 = inr = true/continue` | [D §1.3, §7.1] |
| `proc name(params) -> type { ... return v; }`, `:=` rebinding as sugar for `let`, `skip`, `if … then … else …` | [D §7.1, §10] (one example only) |
| Reusing a variable name is "syntactic sugar, not an implicit copy" | [D §7.1] |
| After an `if`, variables assigned in the branches stay visible (the `dephase` example returns `q`) | [I] a join rule: both branches return the same assigned variables, which are rebound after the `if`. Needs your approval (D1). |
| Lexical syntax, comments, operators, keywords, statement separators | [U] |
| Names and arities of gates for `apply[U]` | [U] (§8.1 only names generators and combinators; examples use `H`, `X`, `Z`) |
| Multi-qubit application `apply[CX]((a,b))` | [I] `apply[U](v)` takes `v : S`, and `S` can be a tensor, so a pair value is the argument. |
| Procedure calls, multiple procedures | [U] ("Procedures are typed program declarations" but no call form is given) |
| Registers / arrays (`qubit[n]`) | [U] only `A^{⊗N}` as a metalevel schema in `map_N`/`reduce_N` (§14.2) |
| Classical expressions (`not`, `&&`, `==`, `+`) | [U] absent from the grammar. `not` appears only as a semantic map in §9. |
| Entry/exit syntax for `for` and `while` in imperative form | [U] only the term forms exist. A proposal is in section 7. |
| Counter/loop index inside `for` | [D, negative] "N is not a variable and there is no counter inside the typing context" (§14.1). |

## 3. Formal semantics needed by the interpreter

### 3.1 Primitives [D §5.1]

| Operation | Denotation |
|---|---|
| `new()` | `z ↦ z\|0⟩⟨0\|`: allocate a fresh qubit in \|0⟩, independent of the rest. |
| `apply[U](q)` | `ρ ↦ UρU†`. |
| `measure(q)` | `ρ ↦ (⟨0\|ρ\|0⟩, ⟨1\|ρ\|1⟩)`. **Destructive**: it consumes the qubit and returns a classical bit. The branches `ρ_i` stay unnormalised, and `tr ρ_i` is the probability of outcome i. This works when q is entangled with the rest. |
| `discard(v)` | Partial trace. |
| `case b of inl => t0 \| inr => t1` | `(ρ_0, ρ_1) ↦ f_0(ρ_0) + f_1(ρ_1)`. The control is consumed (§6.3). |
| `return v`, `skip` | Identity. |

### 3.2 Counted loop [D §14.1, eq. (13)]

`⟦for[N] x := t0 { tc }⟧ = f^N ∘ θ`. N is a literal of the program text. The body type equals the carried-state type U. There is no iteration counter. `Γ` is immutable. Unrolling is exact (§14.3).

### 3.3 Measured loop [D §15–17]

Four interface roles are kept apart: input A, loop-carried state U, residual W, output B. The four maps are:

- entry `θ : A → U`
- guard `G = δ_W ∘ (µ⊗id_W) ∘ π : U → W ⊕ W`, with `G = (G_0, G_1)`
- exit conversion `ξ : W → B`
- body `β : W → U`

From these, `E = ξ∘G_0` and `T = β∘G_1`. The loop is **test-first**. Each guard evaluation computes the predicate into a qubit, measures it destructively, and routes outcome 0 to exit and outcome 1 to continue. The denotation is

```
⟦while …⟧ = L ∘ θ,    L = sup_m L_m,    L_m = Σ_{j<m} E∘T^j,    L = E + L∘T  (least fixed point)
```

The typing constraints R1 to R6 (§15.3) are stable interface, linear carrying, no captured linear resources, immutable Γ, fresh allocations consumed within the iteration, and disjoint exit/continue alternatives.

### 3.4 Mass and termination [D §18]

- The mass of a state is its trace. Mass missing from the output is `s_∞` (persistent continuation) plus component loss plus initializer loss (eq. 28).
- Reading missing mass as nontermination is valid only under the operational assumptions O1 to O3 (§18.5): component adequacy, no abort/assert/postselect, and total components. The prototype fragment (total primitives, total bodies) satisfies O1 to O3. In that setting the missing mass of a loop is exactly the infinite-continuation mass `s_∞(θρ)`. [I]
- The depth-m operational output is `L_m θρ`. The mass still looping after m guard evaluations is `s_m = tr T^m(θρ)`. The error of the m-th approximant is at most `s_m` (Remark 17.5, eq. 24).

### 3.5 Worked examples as test oracles [D §21]

| Example | Program | Expected result |
|---|---|---|
| 21.1 | `while (measure(\|1⟩))`, any body β | `L = 0`. Every `L_m = 0` and all mass keeps looping (`s_m = tr ρ`). |
| 21.2 | `while (measure(\|0⟩))` | `L = id`. The body never runs (`T = 0`). |
| 21.3 | `while (measure(p)) { p := H\|0⟩ }`, p initialised to \|+⟩ | `tr L_m = 1 − 2^{−m}`, `L = tr`, expected guard evaluations 2, `ET^j(ρ) = ρ_11·2^{−j}`. |
| 21.4 | biased coin (guard prepares a classical coin with probability p) | `L_m = 1 − (1−p)^m`. `p = 0` gives `L = 0`. Needs a non-dyadic rotation (outside the exact FQC gate fragment, §12.2). |
| 21.5 | classical bit input, guard reads the bit, exit returns 0, continue returns 1 | Input `(r, 1−r)` gives output `(r, 0)`, with `s_m = 1 − r`. |
| 21.6 | same guard as 21.5 but body = the zero map | Same `L` as 21.5. The mass is lost in the body instead of looping (`ℓ_β ≠ 0`, `s_m = 0`). |
| §10 | `dephase` | `ρ ↦ ½ρ + ½ZρZ`. The input \|+⟩ gives `I/2`. |
| §9 | Staton-style laws | `measure∘new = false`, `measure∘X = not∘measure`, `discard∘U = discard`, and coherent control then measure = measure then classical control (eq. 9). |
| §20 | counter inside the carried state | `L∘θ_N = f^N`. Needs `fin(n)`, which is outside the v1 scope. |

## 4. Constructs to implement

| Construct | Paper | Priority |
|---|---|---|
| Types `unit`, `qubit`, `bit`, pairs | §4.1 | Essential |
| `new`, `apply`, `measure`, `discard`, `return`, `skip`, `:=` | §5, §7 | Essential |
| `if` / `case` on a bit | §6, §7 | Essential |
| `for[N]` (nested too) | §14 | Essential |
| `proc` (single entry procedure) | §10 | Essential |
| `while` in measured form | §15–17 | Important |
| General sums `inl`/`inr` with payload, `fin(n)` | §4.1, §20 | Deferred (flagged unsupported in v1) |
| Procedure calls, registers, `map_N`, `reduce_N` | §14.2 | Deferred (D6) |
| FQC term language, k-level inference | §8 | Deferred (D4) |
| General-guard `while` (guard of type W+W) | §15.2 | Deferred (D6) |

## 5. Ambiguities and decisions needed

**Blocking decisions** (these change what gets built):

| # | Decision | Why it is open | Recommended default |
|---|---|---|---|
| D1 | Concrete syntax and imperative-to-term elaboration (section 7), including the `if` join rule | The paper has no concrete grammar, and the `if` join rule is inferred. | Approve section 7 as written. |
| D2 | OpenQASM 2.0 translation of `while` (section 11.2, row 12) | The paper says finite unrolling denotes only `L_m`, and OpenQASM 2.0 has no loops. | Unroll to a user-given depth m with an explicit cutoff flag; reject the loop if no depth is given. |
| D3 | Classical expressions and post-processing | The paper has only `case` and constants. | Strict paper subset, plus `not`, `&&`, `\|\|`, `^` as **derived sugar** that desugars to nested `case` (no new semantics). |
| D4 | Unitary layer | §25.1 item 3 asks for FQC terms, but no gate table is given. | Named gates (`X Y Z H S Sdg T Tdg V CX CZ SWAP CCX`) with exact matrices. The IR node has an optional slot for an FQC term. |
| D5 | Interpreter execution mode and loop depth | The paper defines the denotation as a supremum, which a program can only approximate from below. | Exact branch-tree semantics on subnormalised density matrices. A `while` runs to depth `m` (default 64) or until the continuing mass is below 1e-12. Missing mass is always reported as tail mass. |
| D6 | Scope restrictions for v1 | The paper does not specify these forms. | Measured-form `while` only; one entry `proc`, with no calls; no registers (use tuples). |

**Non-blocking choices** (I will proceed on these unless you object):

- N1. **Input states.** The entry `proc` parameters get a state from the driver: computational basis, \|±⟩, or a Bell-pair partner for entangled-input tests (§25.1 item 6). OpenQASM 2.0 qubits start in \|0⟩, so the Qiskit harness prepends the preparation gates.
- N2. **Observables compared between interpreter and Qiskit.** (i) The joint distribution of returned classical values, (ii) the conditional density matrices of returned qubits per classical outcome (the classical-quantum blocks of §2.5), and (iii) the cutoff mass of `while`.
- N3. **No `reset` in the surface language.** It is not a paper primitive. The backend emits `reset` only when it reuses a qubit slot after `measure` or `discard`. OpenQASM 2.0 defines reset as a partial trace followed by \|0⟩⟨0|, which equals `discard` followed by `new()` ([Cross et al., OpenQASM 2.0 spec](https://arxiv.org/pdf/1707.03429)).
- N4. **Shadowing.** `q := measure(q)` is legal under `let` semantics but warned about. Dropping a live qubit is a linearity error.

## 6. AST proposal (Python dataclasses, independent of ANTLR)

```
Span(line, col)                              # on every node
Types:    UnitT | QubitT | BitT | ProdT(l, r) | SumT(l, r)*
Values:   Var(name) | UnitV | BitLit(0|1) | PairV(l, r) | InlV(v)* | InrV(v)*
Patterns: PVar(name) | PPair(l, r) | PUnit
Terms:    ValueTerm(v) | New | Apply(gate, arg) | Measure(arg) | Discard(arg)
          | BlockTerm(block)
          | For(n, var, init, body)
          | While(var, init, predicate, cont_var, cont_body, exit_var, exit_body)
Stmts:    Let(pattern, term) | If(cond, then_block, else_block) | Case(...)*
          | DiscardStmt(arg) | Skip | Return(value)
Block:    stmts
Program:  procs;   Proc(name, params, ret_type, body)
```

`*` marks forms that are parsed but rejected by semantic analysis as unsupported in v1. This is how "unsupported constructs" are reported rather than silently dropped.

## 7. Concrete syntax proposal (needs approval, D1)

Design rule: every form is a direct transliteration of a paper form. Nothing is added.

```
proc dephase(q : qubit) -> qubit {
    a := new();
    a := apply[H](a);
    b := measure(a);
    if b then { q := apply[Z](q); } else { skip; }
    return q;
}

proc fair_coin() -> unit {                                 // Example 21.3
    r := while p := { q := new(); q := apply[H](q); return q; } {
             measure (p, ());                              // predicate term: qubit ⊗ residual
             continue y => { q := new(); q := apply[H](q); return q; }
             exit y     => { return (); }
         };
    return r;
}

proc rep(q : qubit) -> qubit {
    q := for[3] x := q { x := apply[H](x); return x; };    // counted loop, §14.1
    return q;
}
```

EBNF sketch:

```
program ::= proc+
proc    ::= 'proc' ID '(' [ID ':' type {',' ID ':' type}] ')' '->' type block
type    ::= 'unit' | 'qubit' | 'bit' | type '*' type | '(' type ')'
block   ::= '{' stmt* '}'
stmt    ::= pattern ':=' term ';' | 'if' value 'then' block 'else' block
          | 'discard' '(' value ')' ';' | 'skip' ';' | 'return' value ';'
term    ::= value | block | 'new' '(' ')' | 'apply' '[' GATE ']' '(' value ')'
          | 'measure' '(' value ')'
          | 'for' '[' INT ']' ID ':=' term block
          | 'while' ID ':=' term '{' 'measure' term ';' 'continue' ID '=>' block 'exit' ID '=>' block '}'
value   ::= ID | '(' ')' | '0' | '1' | '(' value ',' value ')'
```

Elaboration (`if` join rule, inferred): the variables assigned in either branch and live before the `if` form the join tuple. Both branches must return the same tuple. The tuple is rebound after the `if`. For D3 sugar, `!b`, `a && b`, `a || b` and `a ^ b` would desugar to `case` terms.

## 8. Semantic analysis

| Check | Rule (paper) |
|---|---|
| Undefined variables, duplicate parameters | Scoping of `let`/`:=`. |
| Type checking | §7.2 rules. `measure` takes a qubit and returns a bit, `apply[U]` requires `v : S` with `U : S ↔ T`, and `if` requires a `bit` condition. |
| Gate existence and arity | Gate table (D4). |
| Linearity | Each qubit-bearing variable is used exactly once between rebindings. `measure` and `discard` consume it. Every path must consume or return every linear resource (§4.3). Qubit copying is rejected. |
| Branch consistency | Both branches have the same result type and account for the same linear inputs (§7.2). |
| Classical vs linear | Bits may be copied and dropped. Qubits may not. |
| Loop `for` | N is a non-negative integer literal. The body type equals the carried type (§14.1). |
| Loop `while` | R1 to R6 (§15.3). The carried type U equals the body's return type. The predicate term has type `qubit ⊗ W`. The continue and exit blocks see only `y` and the immutable classical context. An outer classical variable cannot be assigned inside a loop (R4). Fresh allocations are consumed within the iteration (R5). Only the measured form is accepted. |
| Measurement assignments | Argument must be a live qubit. The result is a `bit`. |
| Unsupported constructs | General sums with payload, `fin(n)`, procedure calls, registers: reported with source position. |

## 9. Intermediate representation

The IR is a typed, linear, let-bound term language (A-normal form). It is not an instruction list, because the paper's semantics is compositional over morphisms in F and the loop is a cyclic wiring rather than a jump.

| IR node | Fields | Meaning in F |
|---|---|---|
| `Return(value)` | value | identity / wiring |
| `Let(pat, rhs, body)` | pattern, term, term | composition `⟦body⟧ ∘ ⟦rhs⟧` |
| `New()` | | `η_0`: `z ↦ z\|0⟩⟨0\|` |
| `Unitary(region, arg)` | region = (gate name, arity, optional FQC term, k-tag), value | `J(R_k(u))` |
| `Measure(arg)` | qubit value | `µ = d_{C,C}`, destructive |
| `Discard(arg)` | value | partial trace |
| `Case(scrut, (x, t0), (y, t1))` | bit value, two branches | `[f_0, f_1] ∘ δ` |
| `For(n, x, init, body)` | literal n | `f^n ∘ θ` |
| `While(x, entry, guard, y_c, body, y_e, exit)` | the four maps θ, G, β, ξ and the roles A, U, W, B recorded on the node | `L ∘ θ` with `L = sup_m L_m` |
| `Bottom(type)` | internal only, produced by a pass | zero map; used for approximants `L_m` |
| Values | `Var`, `Unit`, `Bit`, `Pair`, `Inl`, `Inr` | wiring, tensor and injections |

`While.guard` is a term of type `W + W` (the general form). The surface "measured form" is built by a helper that produces `let (q,y) = tp in case measure(q) of inl _ => inl y | inr _ => inr y`, so the IR can accept general guards later without a change.

AST to IR mapping:

| AST | IR |
|---|---|
| `x := t; rest` | `Let(x, t, rest)` with fresh SSA names (`q`, `q#1`, `q#2`, …) |
| `if b then B1 else B0` | `Let(join_tuple, Case(b, (z, B0'), (z, B1')), rest)`, where B0' and B1' return the join tuple |
| `for[N] x := t0 { B }` | `For(N, x, t0, B)` |
| `while` | `While` with the roles taken from the typing derivation |
| `discard(v)` | `Discard(v)` |

Why this preserves the semantics:

- Each node corresponds to one morphism or one categorical operation of §5 to §7.3. There is no hidden state or ambient mutation.
- Linear types are preserved, so the IR never copies a qubit.
- The two loops stay distinct nodes. `For` is never encoded as a counter-guarded `While`, because the paper warns against conflating the two (§20.2).
- Optimisation or lowering passes work IR to IR. The first passes are `unroll_for` (exact, §14.3) and `unroll_while(m)` (an explicit approximant, using `Bottom`).

Shared use. The **interpreter** evaluates the IR directly (section 10). The **OpenQASM backend** first runs `unroll_for` and `unroll_while`, then lowers the loop-free IR with slot allocation and classical-bit allocation, which are backend-private and not IR concepts. The IR knows nothing about OpenQASM or Qiskit.

## 10. Reference interpreter: execution model

State. A classical-quantum state is a map `key → (classical environment, ρ)`. `ρ` is an unnormalised density matrix over the currently live qubits. Branches with equal classical environments are merged by adding their `ρ`. This is the direct-sum block structure of §2.5.

| Question | Answer |
|---|---|
| How the quantum state evolves | `New` tensors with \|0⟩⟨0\|. `Unitary` conjugates. `Measure` projects the qubit onto \|0⟩ and \|1⟩, traces it out and splits the branch. `Discard` traces it out. [D §5.1] |
| When measurements occur | At every `Measure` node, in program order. For `while`, at every guard evaluation, before the body, including the first. [D §15.4, §18.5] |
| How outcomes are stored | As the classical tag of the branch (0 = `inl`, 1 = `inr`). Classical copying keeps perfect correlation. [D §4.3] |
| How conditions are evaluated | `Case` partitions the branches by the scrutinee value and runs the selected term on each group. There are no probabilistic conditions other than measurement. [D §6.3] |
| Feed-forward | The branch-selected term acts on the quantum part of the same branch, so `ρ_b` goes through `f_b`. [D §6.3, eq. in §6.4] |
| Loop termination, `for` | Exactly N body runs on every path. [D §14.1] |
| Loop termination, `while` | The branch exits on outcome 0. The output is `Σ_j E T^j(θρ)`. The interpreter stops at depth m or when the continuing mass is below the tolerance, and reports the tail mass. [D §17, §18.5] |
| State across iterations | Only the loop-carried state U survives. Γ is immutable (R4). [D §15.3] |
| Normalisation | Never inside the semantics. A normalised view is offered only as labelled post-processing with the conditioning probability. [D §18.6] |

Compile-time vs runtime:

| Compile time | Runtime |
|---|---|
| Parsing, typing, linearity, loop bound N, gate table, qubit-slot count, `for` unrolling, constant folding of literal `case` scrutinees | Measurement outcomes, `case` selection, `while` termination, quantum state |

Documented limitation (D5). A `while` loop can be run only to a finite depth, so the interpreter returns `L_m` plus the tail mass `s_m`, never claiming `L`. By Remark 17.5, `tr L − tr L_m ≤ s_m`. For loops with spectral radius below 1 the tail decays geometrically (Prop. 17.7). For Examples 21.1 and 21.5 the tail is the whole point of the example.

An optional second mode (Monte Carlo trajectories) can be added later. It would renormalise per trajectory, which is an operational experiment, not the semantics, and must be labelled as such.

## 11. OpenQASM 2.0 compatibility analysis

### 11.1 What OpenQASM 2.0 provides

From the [OpenQASM 2.0 paper (Cross et al.)](https://arxiv.org/pdf/1707.03429):

- Quantum operations: built-in `U`/`CX`, the `qelib1.inc` gate library, user-defined `gate` macros, `reset`, and `measure` (qubits are "immediately available for further quantum computation", so measurement is not destructive).
- Classical control: `if(creg==int) qop;`. It compares an **entire register** with an integer and prefaces exactly **one** quantum operation (gate, measure or reset). There is no `else`, no block, no sub-register or bit test, and no conjunction.
- No loops, no classical arithmetic and no parameter computation from measurement outcomes ("does not provide a mechanism for computing parameters based on measurement outcomes").
- A fixed number of qubits and classical bits, declared up front.

### 11.2 Compatibility table

"Proceed" means the translation preserves the paper's semantics exactly and needs no decision. "Pending" rows need your decision.

| Language construct | OpenQASM 2.0 limitation | Possible solutions | Recommended solution | Decision |
|---|---|---|---|---|
| 1. `apply[U]` (standard gates) | Only `qelib1.inc` gates and user `gate` macros. Global phase cannot be written. | Map each named gate to a library gate or macro. | Direct mapping. Global phase is invisible to channels (§3.2). Controlled gates come only from named controlled gates (`cx`, `cz`, `ccx`), so relative phase is correct. | Proceed |
| 2. `new()` | Qubits are static and start in \|0⟩. | Fresh slot for each `new()`, or reuse a slot after `reset`. | Linear-scan slot reuse with `reset` (partial trace then \|0⟩, equal to `discard` then `new()`). | Proceed |
| 3. `measure` (destructive) | Not destructive in OpenQASM 2.0. | Rely on linearity: the language cannot touch the qubit again. | Direct `measure q -> b`. A reused slot gets a `reset`. | Proceed |
| 4. `discard` | No discard operation. | Leave the qubit untouched; `reset` if the slot is reused. | Direct. | Proceed |
| 5. `case`/`if` on one bit | `if` takes a whole register and one operation. | Replicate the guarded operation per branch with a condition. | Each classical bit gets its own 1-bit `creg`; `if(b_k==v) op` per operation. Exact. | Proceed |
| 6. Nested `case` (two or more bits in a condition) | No conjunction. | (a) Enumerate register values over a shared creg. (b) Reject. | (a), up to a size cap, then a clear error. Stretch goal. | Proceed (capped) |
| 7. `case` returning quantum values from both branches | No merge operation. | Conditional `swap` into one slot. | Allocate the same slot when branches return the same variables (the common case, e.g. `dephase`). Otherwise conditional swap. | Proceed |
| 8. Literal bits `0`/`1` | No classical assignment. | Constant-fold at compile time, or `x` plus `measure` into a bit. | Constant-fold, with the `x`/`measure` fallback. | Proceed |
| 9. `for[N]`, nested `for` | No loops. | Unroll at compile time. | Exact unrolling (§14.3). Warn above a size cap. | Proceed |
| 10. Classical expressions | No classical computation. | (a) Desugar to `case`. (b) Compute outside in Python. (c) Reject. | (a) if D3 adds sugar, otherwise the question does not arise. | Pending D3 |
| 11. Arbitrary classical post-processing | None in OpenQASM 2.0. | Python post-processing of counts after the run. | Not part of the language. Out of scope unless D3 extends it. | Pending D3 |
| 12. Measured `while` (measurement-dependent termination) | No loops or jumps. Finite unrolling denotes only `L_m` (§11.5, §14.3). | (A) Reject in the backend, interpreter-only. (B) Unroll to depth m with an explicit cutoff flag. (C) External Python controller running per-iteration circuits. (D) Compile-time resolve only constant guards. | **(B)**, labelled as an approximant, with the cutoff mass reported; validated against the interpreter at the same m. (A) when no depth is given. (D) as an optimisation. (C) is not recommended: it re-implements the interpreter in Python and needs state injection between circuits. | **Pending D2** |
| 13. `while` with a body that contains `case` | Conditions must combine the alive flag and the inner bit. | Shared condition register with enumeration. | Straight-line bodies first; inner `case` in a later stage. Rejected with a clear error until then. | Proceed (limitation) |
| 14. Divergent loops (Example 21.1) | Cannot be represented. | Cutoff flag in B shows all mass as cutoff. | In B, `L_m = 0` and the tail mass is 1, matching the paper's zero map. | With D2 |
| 15. Returned quantum values | No `return`. | Final readout, or Qiskit-side `save_density_matrix`. | Qiskit layer reads the returned qubits (N2). | Proceed |
| 16. Input quantum states | Qubits start in \|0⟩. | Prepend preparation gates. | Harness prefix (N1). | Proceed |
| 17. Partial bodies, abort, postselection | None in OpenQASM 2.0; none in the paper (O2). | | Not applicable to the total prototype fragment. | n/a |
| 18. Hardware execution | Mid-circuit measure, reset and `if` are not available on all devices. | | Simulation only (Qiskit Aer). | n/a |

### 11.3 Loop strategy B and the evidence that it works

Encoding. One 2-bit classical register `st`, with `st=1` meaning "alive, awaiting the guard". At each unrolled iteration:

```
if(st==1) <evaluate predicate> ; if(st==1) measure p -> st[1];   // st = 1 (exit) or 3 (continue)
if(st==1) <exit conversion>  ; if(st==1) measure f -> st[0];     // f is a spare |0>: writes 0, so st = 0 (done)
if(st==3) <body>             ; if(st==3) measure f -> st[1];     // st = 1 again
```

At the end, `st==0` means exited (this is `L_m`) and `st==1` means still alive (tail mass `s_m`).

Probe results (Qiskit 2.6.3, Aer 0.18.4, 40,000 shots) for Example 21.3 (hand-written, not generated by the future backend):

| Depth m | Observed P(exited) | Paper: `1 − 2^{−m}` | Observed P(cutoff) | Paper: `2^{−m}` |
|---|---|---|---|---|
| 1 | 0.5037 | 0.5 | 0.4963 | 0.5 |
| 2 | 0.7532 | 0.75 | 0.2468 | 0.25 |
| 5 | 0.9677 | 0.96875 | 0.0323 | 0.03125 |

The numbers agree within shot noise. Qiskit imports `if(st==1) measure …` and `reset` without trouble.

Honest limits of B: the circuit denotes `L_m`, not `L`. Size grows linearly with m. The cutoff outcome exposes mass that the denotation `L_m` throws away. This is extra information, and the exit outcomes themselves are exactly `L_m`.

## 12. Qiskit integration and validation

Workflow: source → AST → IR → (OpenQASM 2.0 file + a JSON sidecar mapping IR variables to creg bits and flags) → `qiskit.qasm2.load` → `QuantumCircuit` → text or matplotlib drawing → Aer `run` → counts → decode bit order (Qiskit counts are little-endian across registers) → compare.

Qiskit-specific code lives only in `qiskit_integration/`. The frontend, semantic analyser and IR never import Qiskit.

Observables (N2). Counts for classical outputs. For returned qubits, Aer `save_density_matrix(conditional=True)` returns one density matrix per classical outcome. I verified on the `dephase` circuit with input \|+⟩ that it returns the per-outcome blocks `\|+⟩⟨+\|` for b=0 and `\|−⟩⟨−\|` for b=1, which are exactly the classical-quantum blocks of §5.1.

Equivalence test method:

1. Interpreter runs exactly and returns the distribution `P_ref` with no sampling noise.
2. The compiled circuit runs with a fixed Aer seed and many shots.
3. Compare with total-variation distance and a χ² goodness-of-fit test. The tolerance is derived from the shot count, not hard-coded per test.
4. For `while`, compare the interpreter at depth m with the unrolled circuit, including the cutoff mass.
5. Also check against the paper's closed-form values (section 13). The interpreter is then validated against the paper, and the compiler against the interpreter.

## 13. Illustrative programs (plan)

| # | Program | Feature | Oracle |
|---|---|---|---|
| 1 | Bell pair + measure | basics, sequencing | 50/50 on `00` and `11` |
| 2 | `dephase` (§10) | measurement-controlled conditional | `½ρ + ½ZρZ`; \|+⟩ gives `I/2`; entangled input |
| 3 | `for[3]` with H and X | counted loop, exact unrolling | closed form |
| 4 | nested `for` | nested loops | closed form |
| 5 | measure inside `for` | measurements in loops | distribution of the bit tuple |
| 6 | teleportation-style feed-forward | classical feed-forward, `case` on two bits | fidelity |
| 7 | fair-coin `while` (Example 21.3) | measured loop, almost-sure termination | `1 − 2^{−m}`; expected evaluations 2 |
| 8 | Example 21.1 | divergence | `L = 0`, tail 1 |
| 9 | Example 21.2 | immediate exit | `L = id` |
| 10 | Example 21.5 | partial termination | `(r, 0)` |
| 11 | Example 21.6 | same denotation, different missing mass | compare 21.5 |
| 12 | Phase-boundary cases (§3.3) | phase-sensitive regression | \|+⟩ control distinguishes `I⊕I` from `I⊕(−I)` |

For each example the README will show source, AST, IR, OpenQASM 2.0, circuit drawing, simulation counts and an explanation. Rows 7 to 11 are the ones that exercise the distinctive loop formalism.

## 14. Implementation strategy and project layout

```
isa_compiler/
├── paper/              the attached PDF
├── grammar/            Isa.g4 (lexer + parser grammar, kept separate from code)
├── frontend/           parser.py, ast_builder.py (visitor), ast_nodes.py, generated/ (ANTLR output, committed)
├── semantic/           analyzer.py (types, linearity, loop rules, diagnostics)
├── ir/                 nodes.py, builder.py, passes.py (unroll_for, unroll_while), printer.py
├── interpreter/        interpreter.py (exact cq-state), gates.py
├── compiler/           openqasm2_generator.py (slot + creg allocation, sidecar)
├── qiskit_integration/ simulator.py (load, draw, run, compare)
├── examples/           *.isa
├── tests/              pytest per layer + test_equivalence.py + test_paper_examples.py
├── docs/               compatibility.md, limitations.md, status.md
├── main.py  requirements.txt  README.md
```

Seven-day plan (today is Monday 7 December):

| Day | Milestone |
|---|---|
| 1 | Decisions D1 to D6. Grammar, parser, AST builder. `dephase` parses. |
| 2 | Semantic analyser. IR builder and printer. |
| 3 | Interpreter for `new/apply/measure/case/for`. Tests against closed forms and §10. |
| 4 | OpenQASM backend, Qiskit runner, first end-to-end example, equivalence tests. |
| 5 | `while`: interpreter (depth m, tail mass), `unroll_while`, cutoff flag, Examples 21.1 to 21.6. |
| 6 | Remaining examples, drawings, README, compatibility and limitation documents. |
| 7 | Buffer for fixes, test hardening, final demo. |

### Status ledger

| Done | Outstanding | Known limitations (so far) |
|---|---|---|
| Paper analysed. Toolchain verified (ANTLR 4.13.2 with Python runtime, Qiskit 2.6.3, Aer 0.18.4, pytest). `while` unrolling and conditional density matrices probed in Aer. | D1 to D6. All implementation. | `while` can only be run or compiled to a finite depth. OpenQASM 2.0 conditions are single-register equality. The gate set is a named table, not FQC terms. |

## Appendix: environment verification

- Python 3.14.8. Java is not installed by default; I used a user-space JRE 17 and the `antlr-4.13.2-complete.jar` to generate a Python parser. The generated parser imports and parses with `antlr4-python3-runtime 4.13.2`. The README will state the Java requirement and commit the generated parser so that running the compiler does not need Java.
- `qiskit.qasm2.loads` parsed `if(c==1) x q[1];`, `reset q[0];` and mid-circuit `measure`. Aer simulated them and returned counts.
- Aer `save_density_matrix(conditional=True)` returned one density matrix per classical outcome.
