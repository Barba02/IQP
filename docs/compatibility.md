# OpenQASM 2.0 compatibility table

Process (brief §9): identify the limitation, explain the consequence, list alternatives, recommend, ask.  "Proceed" means the translation is exact and needs no decision.  Every row marked "Approved" was decided by you.  Nothing is silently dropped: every non-exact step either raises a compile error or is recorded in the compile report.

| Language construct | OpenQASM 2.0 limitation | Possible solutions | Recommended solution | Decision |
|---|---|---|---|---|
| 1. `apply[U]`, named gates | Only `qelib1.inc` gates; global phase cannot be written. | Map to library gates; or user `gate` macros. | Each FQC region is evaluated exactly (R_k(u) in Z[1/2][zeta_{2^k}]) and matched against the library up to a global phase, trying every qubit order (`cx` with swapped wires, etc.).  A global phase is dropped only at region level, where `rho -> U rho U†` makes it unobservable; it is never dropped under a control (a controlled gate is matched as a whole matrix).  Implemented in `compiler/lowering.py`. | Proceed |
| 2. `apply[U]`, composite FQC terms | Same. | Structural lowering over `Comp`/`Times`/`SwapTimes`. | Implemented; exact. | Proceed |
| 3. `apply[U]`, FQC region outside the library and not a composition of library regions (e.g. `ctrl(ctrl(H))`, `ctrl(V)`) | No such gate. | (a) Compile error.  (b) Double-precision synthesis for 1-qubit and controlled-1-qubit regions (ZYZ angles, `u3`/`cu3`).  (c) Exact Clifford+T / Giles-Selinger synthesis (paper §12.2, larger work).  (d) User `gate` macros defined from the region. | (b), allowed by you (D8).  Each region is evaluated exactly, the double-precision angles are checked against the exact matrix (reconstruction error < 1e-12), the region is reported as `exact=False`, the CLI prints a note and the `.qasm` header carries a `NOTE` comment.  `--exact-only` / `allow_numeric=False` restores the compile error.  Regions on more than two qubits that are neither in the library nor compositions of library gates (e.g. `ctrl(CH)`) still give a compile error.  (c) is out of scope for the deadline. | **Approved (D8)** |
| 4. `new()` | Qubits are static and start in \|0>. | Fresh slot per `new`; or recycle slots. | Slots are recycled; freed slots are `reset` (partial trace then \|0>, which equals `discard` followed by `new`).  Slot count of Example 21.3 is 4 at any depth (m = 8 and 32 both checked). | Proceed |
| 5. `measure` (destructive) | OpenQASM measurement is not destructive. | Rely on linearity. | `measure q -> mK[0]` into a fresh 1-bit register, then `reset` of the slot (linearity makes the qubit unreachable anyway). | Proceed |
| 6. `discard` | None. | `reset`. | `reset` (exactly trace-out; the slot is then free). | Proceed |
| 7. `if`/`case` on one bit | `if(creg==int)` guards exactly one operation; no else, no blocks. | Guard every operation of each branch. | Every operation of a branch is emitted with the branch's path condition.  Each measurement writes its own 1-bit register so a condition is `if(mK==v)`. | Proceed |
| 8. Nested `case` (a path condition that is a conjunction) | No conjunction of registers. | (a) Enumerate values of a shared register.  (b) Flag register computed with ancillas.  (c) Reject. | (b): `flag = parent AND (b==v)` is computed with two ancilla qubits (`if(parent) x a; if(b==v) cx a,a2; measure a2 -> f`) and materialised only when a guarded operation needs it.  Exact; replaces the enumeration idea of the Phase 0 draft. | Proceed |
| 9. `case` returning qubits from both branches | No merge. | Conditional swaps into common slots. | Qubits of the second branch are routed to the slots of the first with conditional swaps (swap = 3 `cx`, because `swap` is not in `qelib1.inc` as loaded by Qiskit).  When both branches return the same slots (e.g. `dephase`) nothing is emitted. | Proceed |
| 10. `case` returning bits | No classical assignment. | Constant folding; or copy through an ancilla. | Equal constants and identical registers are shared; otherwise the bit is copied into a fresh register through an ancilla (`x` under the path condition, then `measure`). | Proceed |
| 11. Literal bits, constant `case` | | Constant-fold. | Done in `ir/passes.fold_constants` and in the generator (bit parameters are compile-time constants). | Proceed |
| 12. `for[N]` | No loops. | Unroll. | Exact unrolling (paper §14.3); same IR pass is used for interpreter equivalence tests. | Proceed |
| 13. Measured `while` | No loops or jumps; finite unrolling denotes only the approximant `L_m` (§11.5, §14.3). | A reject; B unroll to depth m with an explicit cut-off flag; C external controller; D constant guards only. | **B**.  Default depth m = 32 (raised from the initial 8 at your request, D9; `compiler/pipeline.DEFAULT_DEPTH`, option `--depth`).  Each stage is `measure guard; case`, the continue branch of stage m becomes `Bottom`, which sets a dedicated `cutK` register on exactly the paths that would have continued.  The circuit therefore denotes `L_m` plus an explicit measurement of the tail mass `s_m`. | **Approved (D2)** |
| 14. `while` inside `while`, `while` inside `for` | | Unroll inner first. | Implemented (`loop_in_for` example); depth applies to every loop. | Proceed |
| 15. Divergent loop (Example 21.1) | Not representable. | Cut-off register. | `L_m = 0` and the cut-off fraction is 1, as in the paper's zero map. | Proceed |
| 16. Returned qubits | No `return`. | Qiskit-side `save_density_matrix`. | The generator reports the slot of every returned qubit and the register of every returned bit; the harness saves the conditional density matrix. | Proceed |
| 17. Input quantum states | Start in \|0>. | Prepend preparation. | The Qiskit harness prepends `prepare_state` on the parameter qubits (and on extra reference qubits declared as `qreg ref[r]`). | Proceed (N1) |
| 18. Classical expressions | None. | Sugar to `case`. | No sugar added. | **Approved (D3)** |
| 19. Post-selection, partial bodies | None in OpenQASM; none in the paper's total fragment. | | Not applicable. | n/a |
| 20. Hardware execution | Mid-circuit measurement, reset and `if` are not available everywhere. | | Simulation only (Qiskit Aer). | n/a |

## Equivalence evidence

`tests/test_equivalence.py` compares interpreter and compiled-circuit results statistically (chi-square on the joint classical distribution including the cut-off category; Frobenius distance of conditional states against `5/sqrt(n)`), and contains negative controls (wrong gate, wrong depth, missing feed-forward, wrong swap routing) that the check must reject.

## Recorded properties of the compiled circuits

* The cut-off mass equals `2^-m` for Example 21.3 (tested at m = 2 and 4); at the default m = 32 it is 2^-32 = 2.3e-10, below what 20000 shots can resolve.
* At m = 32 every loop example (fair coin, rus_hadamard, loop_in_for, exit_now, diverge) was simulated in Aer and matched the interpreter, at 4 to 7 s each; m = 64 for the fair coin takes about 7 s.
* `exact` in the compile report is `False` only if a region used the opt-in numeric fallback (row 3).
