# Language reference

This document specifies the concrete syntax of ISA. The meaning of each construct is described in
[semantics.md](semantics.md); the translation to OpenQASM 2.0 in
[openqasm-translation.md](openqasm-translation.md).

The paper defines the abstract syntax (§7.1, §14.1, §15.2) and describes the implemented concrete syntax
(§7.4, Fig. 2). The authoritative grammars are `grammar/Isa.g4` (core language) and
`grammar/IsaStatic.g4` (size-parameterised procedures).

## Lexical structure

- Source files are UTF-8 text; line endings may be LF or CRLF.
- Identifiers consist of letters, digits and underscores, and do not start with a digit.
- Comments are `// ...` to the end of the line and `/* ... */`.
- Whitespace is not significant.

## Core language

```
program ::= proc+
proc    ::= proc NAME ( x : type, ... ) -> type { stmt* }

type    ::= unit | qubit | bit | type * type | ( type )

stmt    ::= pattern := term ;
          | if value then { stmt* } else { stmt* }
          | discard(value) ;
          | skip ;
          | return value ;

pattern ::= x | () | (pattern, pattern)

term    ::= value
          | { stmt* }
          | new()
          | apply[fqc](value)
          | measure(value)
          | for[N] x := term { stmt* }
          | while x := term {
                measure term ;
                continue y => { stmt* }
                exit y => { stmt* }
            }

value   ::= x | () | 0 | 1 | (value, value)
```

### Programs and procedures

A program is a sequence of procedures. The entry procedure is the only procedure of the file or, if there are
several, the one named `main`. Its parameters are the inputs of the program and its return value is the
output. Procedures cannot call each other.

### Types

| Type | Values |
|---|---|
| `unit` | the empty value `()` |
| `qubit` | one qubit |
| `bit` | a classical bit, `0` or `1` |
| `A * B` | pairs; `*` associates to the right |

Qubits are linear: a variable that holds a qubit must be used exactly once before it is rebound, and every
qubit must eventually be measured, discarded or returned. Values of type `bit` and `unit` are classical and
can be copied or dropped freely.

### Statements

| Statement | Meaning |
|---|---|
| `pattern := term;` | Evaluates `term` and binds the result. A name can be rebound: `q := apply[H](q);`. |
| `if b then { ... } else { ... }` | Classical control on a bit `b`. |
| `discard(v);` | Traces out the qubits of `v`. |
| `skip;` | Does nothing. |
| `return v;` | Result of the enclosing block; must be its last statement. Not allowed inside the branches of an `if`. |

A variable assigned in at least one branch of an `if` is available after the `if`. A name introduced in only
one branch is local to that branch. Both branches must treat every qubit in the same way.

### Terms

| Term | Type | Meaning |
|---|---|---|
| `new()` | `qubit` | A fresh qubit in \|0>. |
| `apply[U](v)` | type of `v` | Applies the unitary `U` to the qubits of `v`. |
| `measure(q)` | `bit` | Measures `q` in the computational basis and consumes it. |
| `{ stmt* }` | type of the returned value | A block. |
| `for[N] x := t { ... }` | type of `t` | Counted loop: starting from `x = t`, runs the body `N` times; each run returns the next value of `x`. `N` is a literal. |
| `while x := t { measure g; continue y => { ... } exit y => { ... } }` | type of the `exit` block | Measured loop, described below. |

**Measured loop.** `x` is the loop-carried state, initialised with `t`. In every iteration the guard `g` is
evaluated; it yields a pair `(qubit, residual)`. The qubit is measured. On outcome 1 the `continue` block
runs with `y` bound to the residual and returns the next carried state. On outcome 0 the `exit` block runs
with `y` bound to the residual and returns the result of the loop.

```
proc fair_coin() -> unit {
    r := while p := { q := new(); q := apply[H](q); return q; } {
             measure (p, ());
             continue y => { q := new(); q := apply[H](q); return q; }
             exit y     => { return (); }
         };
    return r;
}
```

### Unitaries

The argument of `apply[...]` is an expression of Free Quantum Computing (FQC).

```
fqc ::= NAME
      | fqc @ fqc            sequential composition; the right operand is applied first
      | fqc + fqc            direct sum
      | fqc * fqc            tensor product
      | ctrl(fqc)            controlled unitary; the control is the first qubit
      | inv(fqc)             inverse
      | phase(a, d)          the scalar e^(2 pi i a / 2^d)
      | id[T]
      | swap_plus[A, B]   | swap_times[A, B]
      | assoc_plus[A, B, C] | assoc_times[A, B, C]
      | dist[A, B, C]
      | unit_plus[A] | unit_times[A] | absorb[A]
      | ( fqc )
```

Precedence, from tightest to loosest: `*`, `+`, `@`.

Named gates:

| Qubits | Names |
|---|---|
| 1 | `X` `Y` `Z` `H` `S` `Sdg` `T` `Tdg` `V` `Vdg` |
| 2 | `CX` `CY` `CZ` `CH` `SWAP` |
| 3 | `CCX` |

`V` is the square root of `X`. Every named gate is defined as an FQC term over the generators `V` and
`phase`, and the structural combinators.

Type arguments of the structural combinators are FQC types: `0`, `1`, `qubit` (which is `1 + 1`), sums and
products. For example, `ctrl(id[1] + phase(1, 3))` is the controlled phase gate of angle 2π/8.

Multi-qubit unitaries take right-nested tuples:

```
(a, b)      := apply[CX]((a, b));
(a, (b, c)) := apply[CCX]((a, (b, c)));
```

## Size-parameterised procedures

A procedure may declare one size parameter, a non-negative integer fixed at compile time with the command-line
option `--arg n=<integer>`. Size-parameterised procedures are expanded into the core language before semantic
analysis.

```
proc    ::= proc NAME [ n ] ( x : type, ... ) -> type { stmt* }
type    ::= ... | qubit[cexpr] | bit[cexpr]
stmt    ::= ... | for i in cexpr .. cexpr { stmt* }
pattern ::= ... | x[cexpr]
value   ::= ... | x[cexpr]
fqc     ::= ... | phase(cexpr, cexpr)
cexpr   ::= INT | NAME | cexpr * cexpr | cexpr / cexpr | cexpr + cexpr | cexpr - cexpr | ( cexpr )
```

| Construct | Meaning |
|---|---|
| `q : qubit[n]` | The qubit parameters `q[0]`, ..., `q[n-1]`; `q[0]` is the most significant qubit. |
| `q` | The whole register, as the right-nested tuple `(q[0], (q[1], ...))`. |
| `q[e]` | Element `e` of the register. |
| `bit[n]` | A register of bits; allowed as a return type only. |
| `for i in a..b { ... }` | The statements, repeated for `i = a, ..., b-1`. |
| `cexpr` | Integer expression over literals, the size parameter and the indices of enclosing `for ... in` statements; `/` rounds down. |

`for i in a..b` is a compile-time repetition with an index. It is distinct from the counted loop `for[N]`,
which has a carried state and no index.

To return measured bits as a register, assign each bit to its element and return the register:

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

## Unsupported constructs

The following forms are recognised by the parser and rejected by the semantic analyser with the diagnostic
code `unsupported`:

- sum types `A + B` other than `bit`, and the values `inl v`, `inr v`;
- the type `fin[n]`;
- registers `qubit[N]` outside a size-parameterised procedure;
- procedure calls.

## Diagnostics

Errors are reported as `FILE:line:column: error[code]: message`; syntax errors as
`FILE:line:column: syntax error: message`.

| Code | Reported when |
|---|---|
| `linearity` | a qubit is used more than once, or is never consumed |
| `type` | a term or value does not have the required type |
| `branch-type` | a variable has different types in the two branches of an `if` |
| `undefined`, `duplicate` | a name is not defined, or is defined twice |
| `fqc` | the expression in `apply[...]` is ill-typed or is not a unitary on qubits |
| `R1`, `R3`, `R4`, `loop-guard` | a loop violates the typing rules of §14.1 and §15.3 |
| `return` | `return` is misplaced |
| `entry` | the entry procedure cannot be determined |
| `unsupported` | an unsupported construct is used |
| `static` | a size parameter is missing, or a compile-time expression is invalid |

All independent errors of a file are reported in one run.
