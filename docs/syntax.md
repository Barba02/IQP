# Concrete syntax reference

The paper gives abstract syntax only; this concrete syntax is a proposal (approved as D1 and D7).  The grammar is `grammar/Isa.g4`.

```
program ::= proc+
proc    ::= proc NAME ( x : type, ... ) -> type { stmt* }
type    ::= unit | qubit | bit | type * type | ( type )
stmt    ::= pattern := term ;           bind (a name can be re-bound: q := apply[H](q);)
          | if value then { stmt* } else { stmt* }
          | discard(value) ;            trace out a qubit
          | skip ;
          | return value ;              must be the last statement of a block
pattern ::= x | () | (pattern, pattern)
term    ::= value | { stmt* }
          | new()                       fresh qubit in |0>
          | apply[fqc](value)           unitary from the FQC language
          | measure(value)              destructive measurement, returns a bit
          | for[N] x := term { stmt* }  counted loop; x is the carried state
          | while x := term {           measured loop
                measure term ;          guard: a pair (qubit, residual); outcome 0 exits, 1 continues
                continue y => { stmt* } body: produces the new carried state
                exit y => { stmt* }     exit: produces the loop result
            }
value   ::= x | () | 0 | 1 | (value, value)
fqc     ::= NAME | id[T] | swap_plus[A,B] | swap_times[A,B] | assoc_plus[A,B,C] | assoc_times[A,B,C]
          | dist[A,B,C] | unit_plus[A] | unit_times[A] | absorb[A] | phase(a,d) | inv(f) | ctrl(f)
          | f @ g  (g first)  |  f + g  (direct sum)  |  f * g  (tensor)       precedence: * > + > @
NAME    ::= X Y Z H S Sdg T Tdg V Vdg CX CY CZ CH SWAP CCX
```

Conventions
- `if b then {...} else {...}` is the paper's `case` on a bit; outcome 0 (the `else` branch) is the left injection.
- Multi-qubit gates take right-nested tuples: `apply[CX]((a, b))`, `apply[CCX]((a, (b, c)))`.
- A variable assigned in only one branch of an `if` stays local to that branch; only variables assigned in a branch are joined.
- Comments: `// ...` and `/* ... */`.
- Accepted by the grammar but rejected by the analyser as unsupported (D6): sums `A + B`, `fin[n]`, `qubit[n]` registers, `inl`/`inr`, procedure calls.
