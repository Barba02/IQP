# Example report

For each core example this report shows the source, the AST, the IR, the generated OpenQASM 2.0, the circuit, the results of the reference interpreter and of Qiskit Aer, and their comparison.  The output formats are explained in the README; the constructs in [language-reference.md](language-reference.md), [semantics.md](semantics.md) and [openqasm-translation.md](openqasm-translation.md).

This file is generated.  To regenerate it, run `python tools/make_examples_report.py`.  Simulation settings: Qiskit Aer, 20000 shots, seed 1234.


## dephase

Paper reference: §10.  Unrolling depth m = 4 (relevant to `while` loops only).

**Semantics.** Measurement-controlled dephasing.  A fresh qubit is put in |+>, measured, and the result controls a Z on the input.  Denotation: rho -> 1/2 rho + 1/2 Z rho Z.  Run on |+> it yields I/2; run with an entangled reference qubit it destroys the off-diagonal terms of the joint state.

### Source

```
// Measurement-controlled dephasing, paper §10.  Denotation: rho -> 1/2 rho + 1/2 Z rho Z.
proc dephase(q : qubit) -> qubit {
    a := new();
    a := apply[H](a);
    b := measure(a);
    if b then { q := apply[Z](q); } else { skip; }
    return q;
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'dephase'
      .params:
        Param
          .name = 'q'
          .type:
            QubitT()
      .ret_type:
        QubitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                NewTerm()
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='H')
                  .arg:
                    Var(name='a')
            LetStmt
              .pattern:
                PVar(name='b')
              .term:
                MeasureTerm
                  .arg:
                    Var(name='a')
            IfStmt
              .cond:
                Var(name='b')
              .then_block:
                Block
                  .stmts:
                    LetStmt
                      .pattern:
                        PVar(name='q')
                      .term:
                        ApplyTerm
                          .gate:
                            FName(name='Z')
                          .arg:
                            Var(name='q')
              .else_block:
                Block
                  .stmts:
                    SkipStmt()
            ReturnStmt
              .value:
                Var(name='q')
```

### IR

```
proc dephase(q: qubit) -> qubit {
  let a = new
  let a.1 = unitary[H, k=3] a
  let b = measure a.1
  let q.2 = 
      case b of
        0 => _c.
          return q
        1 => _c.1.
          let q.1 = unitary[Z, k=2] q
          return q.1
  return q.2
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[2];
creg m0[1];
// proc dephase: qubit parameters occupy q[0..0]
// returned qubits (in order): [0]
// returned bits (in order): []
// while-unrolling depth m = 4; cut-off registers: []
h q[1];
measure q[1] -> m0[0];
reset q[1];
if(m0==1) z q[0];
```

Gate lowering exact: True.  Qubit slots: 2.  Cut-off registers: none.

### Qiskit circuit

```
      ┌────────────────────────────────────┐        ┌────── ┌───┐ ───────┐  ░  rho 
 q_0: ┤ State Preparation(0.70711,0.70711) ├────────┤ If-0  ┤ Z ├  End-0 ├──░───░──
      └───────────────┬───┬────────────────┘┌─┐     └──╥─── └───┘ ───────┘  ░   ░  
 q_1: ────────────────┤ H ├─────────────────┤M├─|0>────╫────────────────────░──────
                      └───┘                 └╥┘     ┌──╨──┐                 ░      
m0: 1/═══════════════════════════════════════╩══════╡ 0x1 ╞════════════════════════
                                             0      └─────┘
```

### Results

```
interpreter (loop controller capped at m = 4):
  total mass 1.000000
  outcome (): p = 1.000000
  unconditional state of the returned qubits:
[[0.5+0.j 0. +0.j]
 [0. +0.j 0.5+0.j]]

Aer (20000 shots):
  cut-off fraction 0.0000
  outcome (): frequency 1.0000
  estimated unconditional state of the returned qubits:
[[ 0.5   +0.j -0.0011+0.j]
 [-0.0011+0.j  0.5   +0.j]]
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0000, chi2 p = 1.000
  cut-off mass: interpreter 0.00000  compiled 0.00000
  outcome (): state distance 0.0016 (tolerance 0.0354, 20000 shots)
```


## bell

Paper reference: §8.  Unrolling depth m = 4 (relevant to `while` loops only).

**Semantics.** Pure unitary program with a two-qubit FQC region (CX, defined from V, zeta and the structural combinators).

### Source

```
// Bell pair: (H (x) id) then CX.  Exercises tensor values and a two-qubit FQC region.
proc bell() -> qubit * qubit {
    a := new();
    b := new();
    a := apply[H](a);
    (a, b) := apply[CX]((a, b));
    return (a, b);
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'bell'
      .params:
      .ret_type:
        ProdT
          .left:
            QubitT()
          .right:
            QubitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                NewTerm()
            LetStmt
              .pattern:
                PVar(name='b')
              .term:
                NewTerm()
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='H')
                  .arg:
                    Var(name='a')
            LetStmt
              .pattern:
                PPair
                  .left:
                    PVar(name='a')
                  .right:
                    PVar(name='b')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='CX')
                  .arg:
                    PairV
                      .left:
                        Var(name='a')
                      .right:
                        Var(name='b')
            ReturnStmt
              .value:
                PairV
                  .left:
                    Var(name='a')
                  .right:
                    Var(name='b')
```

### IR

```
proc bell() -> (qubit * qubit) {
  let a = new
  let b = new
  let a.1 = unitary[H, k=3] a
  let (a.2, b.1) = unitary[CX, k=2] (a.1, b)
  return (a.2, b.1)
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[2];
// proc bell: no qubit parameters
// returned qubits (in order): [0, 1]
// returned bits (in order): []
// while-unrolling depth m = 4; cut-off registers: []
h q[0];
cx q[0],q[1];
```

Gate lowering exact: True.  Qubit slots: 2.  Cut-off registers: none.

### Qiskit circuit

```
     ┌───┐      ░  rho 
q_0: ┤ H ├──■───░───░──
     └───┘┌─┴─┐ ░   ░  
q_1: ─────┤ X ├─░───░──
          └───┘ ░   ░
```

### Results

```
interpreter (loop controller capped at m = 4):
  total mass 1.000000
  outcome (): p = 1.000000
  unconditional state of the returned qubits:
[[0.5+0.j 0. +0.j 0. +0.j 0.5+0.j]
 [0. +0.j 0. +0.j 0. +0.j 0. +0.j]
 [0. +0.j 0. +0.j 0. +0.j 0. +0.j]
 [0.5+0.j 0. +0.j 0. +0.j 0.5+0.j]]

Aer (20000 shots):
  cut-off fraction 0.0000
  outcome (): frequency 1.0000
  estimated unconditional state of the returned qubits:
[[0.5+0.j 0. +0.j 0. +0.j 0.5+0.j]
 [0. +0.j 0. +0.j 0. +0.j 0. +0.j]
 [0. +0.j 0. +0.j 0. +0.j 0. +0.j]
 [0.5+0.j 0. +0.j 0. +0.j 0.5+0.j]]
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0000, chi2 p = 1.000
  cut-off mass: interpreter 0.00000  compiled 0.00000
  outcome (): state distance 0.0000 (tolerance 0.0354, 20000 shots)
```


## for_hadamard

Paper reference: §14.1.  Unrolling depth m = 4 (relevant to `while` loops only).

**Semantics.** Counted loop f^3 with f = H.  Exactly unrolled by the compiler (§14.3); the interpreter iterates it.

### Source

```
// Counted loop (§14): f^3 with f = H.  Denotes H^3 = H on the carried qubit.
proc h_cubed(q : qubit) -> qubit {
    q := for[3] x := q { x := apply[H](x); return x; };
    return q;
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'h_cubed'
      .params:
        Param
          .name = 'q'
          .type:
            QubitT()
      .ret_type:
        QubitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='q')
              .term:
                ForTerm
                  .count = 3
                  .var = 'x'
                  .init:
                    ValueTerm
                      .value:
                        Var(name='q')
                  .body:
                    Block
                      .stmts:
                        LetStmt
                          .pattern:
                            PVar(name='x')
                          .term:
                            ApplyTerm
                              .gate:
                                FName(name='H')
                              .arg:
                                Var(name='x')
                        ReturnStmt
                          .value:
                            Var(name='x')
            ReturnStmt
              .value:
                Var(name='q')
```

### IR

```
proc h_cubed(q: qubit) -> qubit {
  let q.1 = 
      for[3] x = q {
        let x.1 = unitary[H, k=3] x
        return x.1
      }
  return q.1
}
```

### Backend IR (for unrolled, while unrolled to m = 4)

```
proc h_cubed(q: qubit) -> qubit {
  let x#1 = return q
  let x.1#2 = unitary[H, k=3] x#1
  let x#3 = return x.1#2
  let x.1#4 = unitary[H, k=3] x#3
  let x#5 = return x.1#4
  let x.1#6 = unitary[H, k=3] x#5
  let q.1 = return x.1#6
  return q.1
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[1];
// proc h_cubed: qubit parameters occupy q[0..0]
// returned qubits (in order): [0]
// returned bits (in order): []
// while-unrolling depth m = 4; cut-off registers: []
h q[0];
h q[0];
h q[0];
```

Gate lowering exact: True.  Qubit slots: 1.  Cut-off registers: none.

### Qiskit circuit

```
   ┌────────────────────────┐┌───┐┌───┐┌───┐ ░  rho 
q: ┤ State Preparation(1,0) ├┤ H ├┤ H ├┤ H ├─░───░──
   └────────────────────────┘└───┘└───┘└───┘ ░   ░
```

### Results

```
interpreter (loop controller capped at m = 4):
  total mass 1.000000
  outcome (): p = 1.000000
  unconditional state of the returned qubits:
[[0.5+0.j 0.5+0.j]
 [0.5+0.j 0.5-0.j]]

Aer (20000 shots):
  cut-off fraction 0.0000
  outcome (): frequency 1.0000
  estimated unconditional state of the returned qubits:
[[0.5+0.j 0.5+0.j]
 [0.5-0.j 0.5+0.j]]
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0000, chi2 p = 1.000
  cut-off mass: interpreter 0.00000  compiled 0.00000
  outcome (): state distance 0.0000 (tolerance 0.0354, 20000 shots)
```


## classical_result

Paper reference: §6.3.  Unrolling depth m = 4 (relevant to `while` loops only).

**Semantics.** Classical constants joined from the two branches of a case and returned next to a qubit.

### Source

```
// Classical values joined from the two branches of an `if` (constants 0/1), returned next to a qubit.
// Outcome 0/1 of the fair coin is returned as a bit; the qubit is untouched.
proc coin_bit(q : qubit) -> bit * qubit {
    a := new();
    a := apply[H](a);
    b := measure(a);
    if b then { c := 1; } else { c := 0; }
    return (c, q);
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'coin_bit'
      .params:
        Param
          .name = 'q'
          .type:
            QubitT()
      .ret_type:
        ProdT
          .left:
            BitT()
          .right:
            QubitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                NewTerm()
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='H')
                  .arg:
                    Var(name='a')
            LetStmt
              .pattern:
                PVar(name='b')
              .term:
                MeasureTerm
                  .arg:
                    Var(name='a')
            IfStmt
              .cond:
                Var(name='b')
              .then_block:
                Block
                  .stmts:
                    LetStmt
                      .pattern:
                        PVar(name='c')
                      .term:
                        ValueTerm
                          .value:
                            BitLit(value=1)
              .else_block:
                Block
                  .stmts:
                    LetStmt
                      .pattern:
                        PVar(name='c')
                      .term:
                        ValueTerm
                          .value:
                            BitLit(value=0)
            ReturnStmt
              .value:
                PairV
                  .left:
                    Var(name='c')
                  .right:
                    Var(name='q')
```

### IR

```
proc coin_bit(q: qubit) -> (bit * qubit) {
  let a = new
  let a.1 = unitary[H, k=3] a
  let b = measure a.1
  let c.2 = 
      case b of
        0 => _c.
          let c.1 = return 0
          return c.1
        1 => _c.1.
          let c = return 1
          return c
  return (c.2, q)
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[2];
creg m0[1];
creg r0[1];
// proc coin_bit: qubit parameters occupy q[0..0]
// returned qubits (in order): [0]
// returned bits (in order): [('reg', 'r0')]
// while-unrolling depth m = 4; cut-off registers: []
h q[1];
measure q[1] -> m0[0];
reset q[1];
if(m0==1) x q[1];
measure q[1] -> r0[0];
reset q[1];
```

Gate lowering exact: True.  Qubit slots: 2.  Cut-off registers: none.

### Qiskit circuit

```
      ┌────────────────────────────────────┐                                        ░  rho 
 q_0: ┤ State Preparation(0.70711,0.70711) ├────────────────────────────────────────░───░──
      └───────────────┬───┬────────────────┘┌─┐     ┌────── ┌───┐ ───────┐ ┌─┐      ░   ░  
 q_1: ────────────────┤ H ├─────────────────┤M├─|0>─┤ If-0  ┤ X ├  End-0 ├─┤M├─|0>──░──────
                      └───┘                 └╥┘     └──╥─── └───┘ ───────┘ └╥┘      ░      
                                             ║      ┌──╨──┐                 ║              
m0: 1/═══════════════════════════════════════╩══════╡ 0x1 ╞═════════════════╬══════════════
                                             0      └─────┘                 ║              
r0: 1/══════════════════════════════════════════════════════════════════════╩══════════════
                                                                            0
```

### Results

```
interpreter (loop controller capped at m = 4):
  total mass 1.000000
  outcome (0,): p = 0.500000
  outcome (1,): p = 0.500000
  unconditional state of the returned qubits:
[[0.5+0.j 0.5+0.j]
 [0.5+0.j 0.5+0.j]]

Aer (20000 shots):
  cut-off fraction 0.0000
  outcome (0,): frequency 0.4989
  outcome (1,): frequency 0.5011
  estimated unconditional state of the returned qubits:
[[0.5+0.j 0.5+0.j]
 [0.5+0.j 0.5+0.j]]
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0011, chi2 p = 0.756
  cut-off mass: interpreter 0.00000  compiled 0.00000
  outcome (0,): state distance 0.0000 (tolerance 0.0501, 9978 shots)
  outcome (1,): state distance 0.0000 (tolerance 0.0499, 10022 shots)
```


## nested_if

Paper reference: §6.3.  Unrolling depth m = 4 (relevant to `while` loops only).

**Semantics.** Case inside a case.  OpenQASM 2.0 tests one register against an integer, so the compiler materialises a flag register for the conjunction.

### Source

```
// Nested classical control (case within case): the inner branches run only if the outer outcome is 1.
// OpenQASM 2.0 cannot test two registers at once, so the compiler materialises a flag register.
proc nested(q : qubit, r : qubit) -> qubit * qubit {
    a := new();
    a := apply[H](a);
    b := measure(a);
    c := new();
    c := apply[H](c);
    d := measure(c);
    if b then {
        if d then { (q, r) := apply[CX]((q, r)); } else { q := apply[X](q); }
    } else {
        r := apply[Z](r);
    }
    return (q, r);
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'nested'
      .params:
        Param
          .name = 'q'
          .type:
            QubitT()
        Param
          .name = 'r'
          .type:
            QubitT()
      .ret_type:
        ProdT
          .left:
            QubitT()
          .right:
            QubitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                NewTerm()
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='H')
                  .arg:
                    Var(name='a')
            LetStmt
              .pattern:
                PVar(name='b')
              .term:
                MeasureTerm
                  .arg:
                    Var(name='a')
            LetStmt
              .pattern:
                PVar(name='c')
              .term:
                NewTerm()
            LetStmt
              .pattern:
                PVar(name='c')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='H')
                  .arg:
                    Var(name='c')
            LetStmt
              .pattern:
                PVar(name='d')
              .term:
                MeasureTerm
                  .arg:
                    Var(name='c')
            IfStmt
              .cond:
                Var(name='b')
              .then_block:
                Block
                  .stmts:
                    IfStmt
                      .cond:
                        Var(name='d')
                      .then_block:
                        Block
                          .stmts:
                            LetStmt
                              .pattern:
                                PPair
                                  .left:
                                    PVar(name='q')
                                  .right:
                                    PVar(name='r')
                              .term:
                                ApplyTerm
                                  .gate:
                                    FName(name='CX')
                                  .arg:
                                    PairV
                                      .left:
                                        Var(name='q')
                                      .right:
                                        Var(name='r')
                      .else_block:
                        Block
                          .stmts:
                            LetStmt
                              .pattern:
                                PVar(name='q')
                              .term:
                                ApplyTerm
                                  .gate:
                                    FName(name='X')
                                  .arg:
                                    Var(name='q')
              .else_block:
                Block
                  .stmts:
                    LetStmt
                      .pattern:
                        PVar(name='r')
                      .term:
                        ApplyTerm
                          .gate:
                            FName(name='Z')
                          .arg:
                            Var(name='r')
            ReturnStmt
              .value:
                PairV
                  .left:
                    Var(name='q')
                  .right:
                    Var(name='r')
```

### IR

```
proc nested(q: qubit, r: qubit) -> (qubit * qubit) {
  let a = new
  let a.1 = unitary[H, k=3] a
  let b = measure a.1
  let c = new
  let c.1 = unitary[H, k=3] c
  let d = measure c.1
  let (q.4, r.4) = 
      case b of
        0 => _c.2.
          let r.3 = unitary[Z, k=2] r
          return (q, r.3)
        1 => _c.3.
          let (q.3, r.2) = 
              case d of
                0 => _c.
                  let q.2 = unitary[X, k=2] q
                  return (q.2, r)
                1 => _c.1.
                  let (q.1, r.1) = unitary[CX, k=2] (q, r)
                  return (q.1, r.1)
          return (q.3, r.2)
  return (q.4, r.4)
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[4];
creg m0[1];
creg m1[1];
creg f0[1];
creg f1[1];
// proc nested: qubit parameters occupy q[0..1]
// returned qubits (in order): [0, 1]
// returned bits (in order): []
// while-unrolling depth m = 4; cut-off registers: []
h q[2];
measure q[2] -> m0[0];
reset q[2];
h q[2];
measure q[2] -> m1[0];
reset q[2];
if(m0==0) z q[1];
if(m0==1) x q[2];
if(m1==0) cx q[2],q[3];
measure q[3] -> f0[0];
reset q[2];
reset q[3];
if(f0==1) x q[0];
if(m0==1) x q[2];
if(m1==1) cx q[2],q[3];
measure q[3] -> f1[0];
reset q[2];
reset q[3];
if(f1==1) cx q[0],q[1];
```

Gate lowering exact: True.  Qubit slots: 4.  Cut-off registers: none.

### Qiskit circuit

```
      ┌─────────────────────────────────────┐                                                                                                    »
 q_0: ┤1                                    ├────────────────────────────────────────────────────────────────────────────────────────────────────»
      │  State Preparation(0.5,0.5,0.5,0.5) │        ┌────── ┌───┐ ───────┐                                                                      »
 q_1: ┤0                                    ├────────┤ If-0  ┤ Z ├  End-0 ├──────────────────────────────────────────────────────────────────────»
      └────────────────┬───┬────────────────┘┌─┐     └──╥─── └───┘ ───────┘ ┌───┐┌─┐     ┌────── ┌───┐ ───────┐ ┌──────       ───────┐           »
 q_2: ─────────────────┤ H ├─────────────────┤M├─|0>────╫───────────────────┤ H ├┤M├─|0>─┤ If-0  ┤ X ├  End-0 ├─┤       ──■──        ├──|0>──────»
                       └───┘                 └╥┘        ║                   └───┘└╥┘     └──╥─── └───┘ ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐      »
 q_3: ────────────────────────────────────────╫─────────╫─────────────────────────╫─────────╫───────────────────┤       ┤ X ├        ├──┤M├──|0>─»
                                              ║      ┌──╨──┐                      ║      ┌──╨──┐                └──╥─── └───┘ ───────┘  └╥┘      »
m0: 1/════════════════════════════════════════╩══════╡ 0x0 ╞══════════════════════╬══════╡ 0x1 ╞═══════════════════╬═════════════════════╬═══════»
                                              0      └─────┘                      ║      └─────┘                ┌──╨──┐                  ║       »
m1: 1/════════════════════════════════════════════════════════════════════════════╩═════════════════════════════╡ 0x0 ╞══════════════════╬═══════»
                                                                                  0                             └─────┘                  ║       »
f0: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════╩═══════»
                                                                                                                                         0       »
f1: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
«      ┌────── ┌───┐ ───────┐                                                         ┌──────       ───────┐  ░  rho 
« q_0: ┤ If-0  ┤ X ├  End-0 ├─────────────────────────────────────────────────────────┤       ──■──        ├──░───░──
«      └──╥─── └───┘ ───────┘                                                         │ If-0  ┌─┴─┐  End-0 │  ░   ░  
« q_1: ───╫───────────────────────────────────────────────────────────────────────────┤       ┤ X ├        ├──░───░──
«         ║                   ┌────── ┌───┐ ───────┐ ┌──────       ───────┐           └──╥─── └───┘ ───────┘  ░   ░  
« q_2: ───╫───────────────────┤ If-0  ┤ X ├  End-0 ├─┤       ──■──        ├──|0>─────────╫────────────────────░──────
«         ║                   └──╥─── └───┘ ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐         ║                    ░      
« q_3: ───╫──────────────────────╫───────────────────┤       ┤ X ├        ├──┤M├──|0>────╫────────────────────░──────
«         ║                   ┌──╨──┐                └──╥─── └───┘ ───────┘  └╥┘         ║                    ░      
«m0: 1/═══╬═══════════════════╡ 0x1 ╞═══════════════════╬═════════════════════╬══════════╬═══════════════════════════
«         ║                   └─────┘                ┌──╨──┐                  ║          ║                           
«m1: 1/═══╬══════════════════════════════════════════╡ 0x1 ╞══════════════════╬══════════╬═══════════════════════════
«      ┌──╨──┐                                       └─────┘                  ║          ║                           
«f0: 1/╡ 0x1 ╞════════════════════════════════════════════════════════════════╬══════════╬═══════════════════════════
«      └─────┘                                                                ║       ┌──╨──┐                        
«f1: 1/═══════════════════════════════════════════════════════════════════════╩═══════╡ 0x1 ╞════════════════════════
«                                                                             0       └─────┘
```

### Results

```
interpreter (loop controller capped at m = 4):
  total mass 1.000000
  outcome (): p = 1.000000
  unconditional state of the returned qubits:
[[0.25+0.j 0.  +0.j 0.25+0.j 0.  +0.j]
 [0.  +0.j 0.25+0.j 0.  +0.j 0.25+0.j]
 [0.25+0.j 0.  +0.j 0.25+0.j 0.  +0.j]
 [0.  +0.j 0.25+0.j 0.  +0.j 0.25+0.j]]

Aer (20000 shots):
  cut-off fraction 0.0000
  outcome (): frequency 1.0000
  estimated unconditional state of the returned qubits:
[[0.25  +0.j 0.0006+0.j 0.25  +0.j 0.0006+0.j]
 [0.0006+0.j 0.25  +0.j 0.0006+0.j 0.25  +0.j]
 [0.25  +0.j 0.0006+0.j 0.25  +0.j 0.0006+0.j]
 [0.0006+0.j 0.25  +0.j 0.0006+0.j 0.25  +0.j]]
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0000, chi2 p = 1.000
  cut-off mass: interpreter 0.00000  compiled 0.00000
  outcome (): state distance 0.0016 (tolerance 0.0354, 20000 shots)
```


## teleport

Paper reference: §6.3, §25.5, Fig. 10.  Unrolling depth m = 4 (relevant to `while` loops only).

**Semantics.** Teleportation with measurement feed-forward; denotes the identity channel.

### Source

```
// Teleportation with classical feed-forward: measurement results drive Pauli corrections
// through `if` (= case, §6.3).  Denotes the identity channel on the input qubit.
proc teleport(psi : qubit) -> qubit {
    a := new();
    b := new();
    a := apply[H](a);
    (a, b) := apply[CX]((a, b));
    (psi, a) := apply[CX]((psi, a));
    psi := apply[H](psi);
    m1 := measure(psi);
    m2 := measure(a);
    if m2 then { b := apply[X](b); } else { skip; }
    if m1 then { b := apply[Z](b); } else { skip; }
    return b;
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'teleport'
      .params:
        Param
          .name = 'psi'
          .type:
            QubitT()
      .ret_type:
        QubitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                NewTerm()
            LetStmt
              .pattern:
                PVar(name='b')
              .term:
                NewTerm()
            LetStmt
              .pattern:
                PVar(name='a')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='H')
                  .arg:
                    Var(name='a')
            LetStmt
              .pattern:
                PPair
                  .left:
                    PVar(name='a')
                  .right:
                    PVar(name='b')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='CX')
                  .arg:
                    PairV
                      .left:
                        Var(name='a')
                      .right:
                        Var(name='b')
            LetStmt
              .pattern:
                PPair
                  .left:
                    PVar(name='psi')
                  .right:
                    PVar(name='a')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='CX')
                  .arg:
                    PairV
                      .left:
                        Var(name='psi')
                      .right:
                        Var(name='a')
            LetStmt
              .pattern:
                PVar(name='psi')
              .term:
                ApplyTerm
                  .gate:
                    FName(name='H')
                  .arg:
                    Var(name='psi')
            LetStmt
              .pattern:
                PVar(name='m1')
              .term:
                MeasureTerm
                  .arg:
                    Var(name='psi')
            LetStmt
              .pattern:
                PVar(name='m2')
              .term:
                MeasureTerm
                  .arg:
                    Var(name='a')
            IfStmt
              .cond:
                Var(name='m2')
              .then_block:
                Block
                  .stmts:
                    LetStmt
                      .pattern:
                        PVar(name='b')
                      .term:
                        ApplyTerm
                          .gate:
                            FName(name='X')
                          .arg:
                            Var(name='b')
              .else_block:
                Block
                  .stmts:
                    SkipStmt()
            IfStmt
              .cond:
                Var(name='m1')
              .then_block:
                Block
                  .stmts:
                    LetStmt
                      .pattern:
                        PVar(name='b')
                      .term:
                        ApplyTerm
                          .gate:
                            FName(name='Z')
                          .arg:
                            Var(name='b')
              .else_block:
                Block
                  .stmts:
                    SkipStmt()
            ReturnStmt
              .value:
                Var(name='b')
```

### IR

```
proc teleport(psi: qubit) -> qubit {
  let a = new
  let b = new
  let a.1 = unitary[H, k=3] a
  let (a.2, b.1) = unitary[CX, k=2] (a.1, b)
  let (psi.1, a.3) = unitary[CX, k=2] (psi, a.2)
  let psi.2 = unitary[H, k=3] psi.1
  let m1 = measure psi.2
  let m2 = measure a.3
  let b.3 = 
      case m2 of
        0 => _c.
          return b.1
        1 => _c.1.
          let b.2 = unitary[X, k=2] b.1
          return b.2
  let b.5 = 
      case m1 of
        0 => _c.2.
          return b.3
        1 => _c.3.
          let b.4 = unitary[Z, k=2] b.3
          return b.4
  return b.5
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
creg m0[1];
creg m1[1];
// proc teleport: qubit parameters occupy q[0..0]
// returned qubits (in order): [2]
// returned bits (in order): []
// while-unrolling depth m = 4; cut-off registers: []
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

Gate lowering exact: True.  Qubit slots: 3.  Cut-off registers: none.

### Qiskit circuit

```
      ┌─────────────────────────────┐          ┌───┐┌─┐                                                    ░      
 q_0: ┤ State Preparation(0.6,0.8j) ├───────■──┤ H ├┤M├─|0>────────────────────────────────────────────────░──────
      └────────────┬───┬────────────┘     ┌─┴─┐└┬─┬┘└╥┘                                                    ░      
 q_1: ─────────────┤ H ├───────────────■──┤ X ├─┤M├──╫──|0>────────────────────────────────────────────────░──────
                   └───┘             ┌─┴─┐└───┘ └╥┘  ║      ┌────── ┌───┐ ───────┐ ┌────── ┌───┐ ───────┐  ░  rho 
 q_2: ───────────────────────────────┤ X ├───────╫───╫──────┤ If-0  ┤ X ├  End-0 ├─┤ If-0  ┤ Z ├  End-0 ├──░───░──
                                     └───┘       ║   ║      └──╥─── └───┘ ───────┘ └──╥─── └───┘ ───────┘  ░   ░  
                                                 ║   ║         ║                   ┌──╨──┐                        
m0: 1/═══════════════════════════════════════════╬═══╩═════════╬═══════════════════╡ 0x1 ╞════════════════════════
                                                 ║   0      ┌──╨──┐                └─────┘                        
m1: 1/═══════════════════════════════════════════╩══════════╡ 0x1 ╞═══════════════════════════════════════════════
                                                 0          └─────┘
```

### Results

```
interpreter (loop controller capped at m = 4):
  total mass 1.000000
  outcome (): p = 1.000000
  unconditional state of the returned qubits:
[[ 0.36+0.j   -0.  -0.48j]
 [ 0.  +0.48j  0.64+0.j  ]]

Aer (20000 shots):
  cut-off fraction 0.0000
  outcome (): frequency 1.0000
  estimated unconditional state of the returned qubits:
[[0.36+0.j   0.  -0.48j]
 [0.  +0.48j 0.64+0.j  ]]
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0000, chi2 p = 1.000
  cut-off mass: interpreter 0.00000  compiled 0.00000
  outcome (): state distance 0.0000 (tolerance 0.0354, 20000 shots)
```


## fair_coin_while

Paper reference: §21.3, §17.  Unrolling depth m = 3 (relevant to `while` loops only).

**Semantics.** Example 21.3: while (measure(H|0>)) { }.  L_m = (1 - 2^-m) * id on unit; the cut-off mass is 2^-m.  The interpreter's loop controller runs to tail mass < 1e-12; the compiler emits the approximant L_m.

### Source

```
// Example 21.3 (§21): while (measure(p)) { p := H|0> }, with p initialised to |+>.
// Guard evaluation: measure p; outcome 0 (inl) exits, outcome 1 (inr) continues (§1.3, §15.4).
proc fair_coin() -> unit {
    r := while p := { q := new(); q := apply[H](q); return q; } {
             measure (p, ());
             continue y => { q := new(); q := apply[H](q); return q; }
             exit y     => { return (); }
         };
    return r;
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'fair_coin'
      .params:
      .ret_type:
        UnitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='r')
              .term:
                WhileTerm
                  .var = 'p'
                  .init:
                    BlockTerm
                      .block:
                        Block
                          .stmts:
                            LetStmt
                              .pattern:
                                PVar(name='q')
                              .term:
                                NewTerm()
                            LetStmt
                              .pattern:
                                PVar(name='q')
                              .term:
                                ApplyTerm
                                  .gate:
                                    FName(name='H')
                                  .arg:
                                    Var(name='q')
                            ReturnStmt
                              .value:
                                Var(name='q')
                  .predicate:
                    ValueTerm
                      .value:
                        PairV
                          .left:
                            Var(name='p')
                          .right:
                            UnitV()
                  .cont_var = 'y'
                  .cont_body:
                    Block
                      .stmts:
                        LetStmt
                          .pattern:
                            PVar(name='q')
                          .term:
                            NewTerm()
                        LetStmt
                          .pattern:
                            PVar(name='q')
                          .term:
                            ApplyTerm
                              .gate:
                                FName(name='H')
                              .arg:
                                Var(name='q')
                        ReturnStmt
                          .value:
                            Var(name='q')
                  .exit_var = 'y'
                  .exit_body:
                    Block
                      .stmts:
                        ReturnStmt
                          .value:
                            UnitV()
            ReturnStmt
              .value:
                Var(name='r')
```

### IR

```
proc fair_coin() -> unit {
  let q = new
  let q.1 = unitary[H, k=3] q
  let r = 
      while p = q.1 {
        guard: measure first component of
          return (p, ())
        continue y =>
          let q.2 = new
          let q.3 = unitary[H, k=3] q.2
          return q.3
        exit y.1 =>
          return ()
      }
  return r
}
```

### Backend IR (for unrolled, while unrolled to m = 3)

```
proc fair_coin() -> unit {
  let q = new
  let q.1 = unitary[H, k=3] q
  let p#25 = return q.1
  let (g_q#26, g_y#27) = return (p#25, ())
  let g_b#28 = measure g_q#26
  let w_out#52 = 
      case g_b#28 of
        0 => _c#53.
          let y.1#29 = return g_y#27
          return ()
        1 => _c#54.
          let y#30 = return g_y#27
          let q.2#31 = new
          let q.3#32 = unitary[H, k=3] q.2#31
          let p#33 = return q.3#32
          let (g_q#34, g_y#35) = return (p#33, ())
          let g_b#36 = measure g_q#34
          let w_out#49 = 
              case g_b#36 of
                0 => _c#50.
                  let y.1#37 = return g_y#35
                  return ()
                1 => _c#51.
                  let y#38 = return g_y#35
                  let q.2#39 = new
                  let q.3#40 = unitary[H, k=3] q.2#39
                  let p#41 = return q.3#40
                  let (g_q#42, g_y#43) = return (p#41, ())
                  let g_b#44 = measure g_q#42
                  let w_out#46 = 
                      case g_b#44 of
                        0 => _c#47.
                          let y.1#45 = return g_y#43
                          return ()
                        1 => _c#48.
                          bottom(while-cutoff#1)
                  return w_out#46
          return w_out#49
  let r = return w_out#52
  return r
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
creg m0[1];
creg m1[1];
creg f0[1];
creg m2[1];
creg cut0[1];
creg f1[1];
// proc fair_coin: no qubit parameters
// returned qubits (in order): []
// returned bits (in order): []
// while-unrolling depth m = 3; cut-off registers: ['cut0']
h q[0];
measure q[0] -> m0[0];
reset q[0];
if(m0==1) h q[0];
if(m0==1) measure q[0] -> m1[0];
if(m0==1) reset q[0];
if(m0==1) x q[1];
if(m1==1) cx q[1],q[2];
measure q[2] -> f0[0];
reset q[1];
reset q[2];
if(f0==1) h q[0];
if(f0==1) measure q[0] -> m2[0];
if(f0==1) reset q[0];
if(f0==1) x q[1];
if(m2==1) cx q[1],q[2];
measure q[2] -> f1[0];
reset q[1];
reset q[2];
if(f1==1) x q[0];
measure q[0] -> cut0[0];
reset q[0];
```

Gate lowering exact: True.  Qubit slots: 3.  Cut-off registers: ['cut0'].

### Qiskit circuit

```
        ┌───┐┌─┐     ┌────── ┌───┐ ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐                                                         »
   q_0: ┤ H ├┤M├─|0>─┤ If-0  ┤ H ├  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├─────────────────────────────────────────────────────────»
        └───┘└╥┘     └──╥─── └───┘ ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ ┌────── ┌───┐ ───────┐ ┌──────       ───────┐           »
   q_1: ──────╫─────────╫──────────────────────╫─────╫──────────────╫───────────────────┤ If-0  ┤ X ├  End-0 ├─┤       ──■──        ├──|0>──────»
              ║         ║                      ║     ║              ║                   └──╥─── └───┘ ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐      »
   q_2: ──────╫─────────╫──────────────────────╫─────╫──────────────╫──────────────────────╫───────────────────┤       ┤ X ├        ├──┤M├──|0>─»
              ║      ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐                └──╥─── └───┘ ───────┘  └╥┘      »
  m0: 1/══════╩══════╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞═══════════════════╬═════════════════════╬═══════»
              0      └─────┘                └─────┘  ║           └─────┘                └─────┘                ┌──╨──┐                  ║       »
  m1: 1/═════════════════════════════════════════════╩═════════════════════════════════════════════════════════╡ 0x1 ╞══════════════════╬═══════»
                                                     0                                                         └─────┘                  ║       »
  f0: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════╩═══════»
                                                                                                                                        0       »
  m2: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
cut0: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
  f1: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
«        ┌────── ┌───┐ ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐                                                         ┌────── ┌───┐»
«   q_0: ┤ If-0  ┤ H ├  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├─────────────────────────────────────────────────────────┤ If-0  ┤ X ├»
«        └──╥─── └───┘ ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ ┌────── ┌───┐ ───────┐ ┌──────       ───────┐           └──╥─── └───┘»
«   q_1: ───╫──────────────────────╫─────╫──────────────╫───────────────────┤ If-0  ┤ X ├  End-0 ├─┤       ──■──        ├──|0>─────────╫─────────»
«           ║                      ║     ║              ║                   └──╥─── └───┘ ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐         ║         »
«   q_2: ───╫──────────────────────╫─────╫──────────────╫──────────────────────╫───────────────────┤       ┤ X ├        ├──┤M├──|0>────╫─────────»
«           ║                      ║     ║              ║                      ║                   └──╥─── └───┘ ───────┘  └╥┘         ║         »
«  m0: 1/═══╬══════════════════════╬═════╬══════════════╬══════════════════════╬══════════════════════╬═════════════════════╬══════════╬═════════»
«           ║                      ║     ║              ║                      ║                      ║                     ║          ║         »
«  m1: 1/═══╬══════════════════════╬═════╬══════════════╬══════════════════════╬══════════════════════╬═════════════════════╬══════════╬═════════»
«        ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐                   ║                     ║          ║         »
«  f0: 1/╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞═══════════════════╬═════════════════════╬══════════╬═════════»
«        └─────┘                └─────┘  ║           └─────┘                └─────┘                ┌──╨──┐                  ║          ║         »
«  m2: 1/════════════════════════════════╩═════════════════════════════════════════════════════════╡ 0x1 ╞══════════════════╬══════════╬═════════»
«                                        0                                                         └─────┘                  ║          ║         »
«cut0: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════╬══════════╬═════════»
«                                                                                                                           ║       ┌──╨──┐      »
«  f1: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════╩═══════╡ 0x1 ╞══════»
«                                                                                                                           0       └─────┘      »
«         ───────┐ ┌─┐     
«   q_0:   End-0 ├─┤M├─|0>─
«         ───────┘ └╥┘     
«   q_1: ───────────╫──────
«                   ║      
«   q_2: ───────────╫──────
«                   ║      
«  m0: 1/═══════════╬══════
«                   ║      
«  m1: 1/═══════════╬══════
«                   ║      
«  f0: 1/═══════════╬══════
«                   ║      
«  m2: 1/═══════════╬══════
«                   ║      
«cut0: 1/═══════════╩══════
«                   0      
«  f1: 1/══════════════════
«
```

### Results

```
interpreter (loop controller capped at m = 3):
  total mass 0.875000
  outcome (): p = 0.875000
  while #1: guard evaluations 3, tail mass s_m = 0.125000, cut-off at guard = 0.125000

Aer (20000 shots):
  cut-off fraction 0.1215
  outcome (): frequency 0.8785
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0035, chi2 p = 0.134
  cut-off mass: interpreter 0.12500  compiled 0.12150
```


## rus_hadamard

Paper reference: §15.  Unrolling depth m = 5 (relevant to `while` loops only).

**Semantics.** Measured loop carrying a data qubit: each guard evaluation flips a fair coin; outcome 1 applies H and loops.  The output is the mixture 2/3 |0><0| + 1/3 |+><+|.  Shows the loop-carried state of the loop formalism.

### Source

```
// A loop that carries a data qubit (§15).  Each guard evaluation flips a fair coin a:
// outcome 0 exits, outcome 1 applies H to the data qubit and loops.
proc rus(d : qubit) -> qubit {
    r := while x := d {
        measure { a := new(); a := apply[H](a); return (a, x); };
        continue y => { y := apply[H](y); return y; }
        exit y => { return y; }
    };
    return r;
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'rus'
      .params:
        Param
          .name = 'd'
          .type:
            QubitT()
      .ret_type:
        QubitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='r')
              .term:
                WhileTerm
                  .var = 'x'
                  .init:
                    ValueTerm
                      .value:
                        Var(name='d')
                  .predicate:
                    BlockTerm
                      .block:
                        Block
                          .stmts:
                            LetStmt
                              .pattern:
                                PVar(name='a')
                              .term:
                                NewTerm()
                            LetStmt
                              .pattern:
                                PVar(name='a')
                              .term:
                                ApplyTerm
                                  .gate:
                                    FName(name='H')
                                  .arg:
                                    Var(name='a')
                            ReturnStmt
                              .value:
                                PairV
                                  .left:
                                    Var(name='a')
                                  .right:
                                    Var(name='x')
                  .cont_var = 'y'
                  .cont_body:
                    Block
                      .stmts:
                        LetStmt
                          .pattern:
                            PVar(name='y')
                          .term:
                            ApplyTerm
                              .gate:
                                FName(name='H')
                              .arg:
                                Var(name='y')
                        ReturnStmt
                          .value:
                            Var(name='y')
                  .exit_var = 'y'
                  .exit_body:
                    Block
                      .stmts:
                        ReturnStmt
                          .value:
                            Var(name='y')
            ReturnStmt
              .value:
                Var(name='r')
```

### IR

```
proc rus(d: qubit) -> qubit {
  let r = 
      while x = d {
        guard: measure first component of
          let a = new
          let a.1 = unitary[H, k=3] a
          return (a.1, x)
        continue y =>
          let y.1 = unitary[H, k=3] y
          return y.1
        exit y.2 =>
          return y.2
      }
  return r
}
```

### Backend IR (for unrolled, while unrolled to m = 5)

```
proc rus(d: qubit) -> qubit {
  let x#145 = return d
  let a#146 = new
  let a.1#147 = unitary[H, k=3] a#146
  let (g_q#148, g_y#149) = return (a.1#147, x#145)
  let g_b#150 = measure g_q#148
  let w_out#200 = 
      case g_b#150 of
        0 => _c#201.
          let y.2#151 = return g_y#149
          return y.2#151
        1 => _c#202.
          let y#152 = return g_y#149
          let y.1#153 = unitary[H, k=3] y#152
          let x#154 = return y.1#153
          let a#155 = new
          let a.1#156 = unitary[H, k=3] a#155
          let (g_q#157, g_y#158) = return (a.1#156, x#154)
          let g_b#159 = measure g_q#157
          let w_out#197 = 
              case g_b#159 of
                0 => _c#198.
                  let y.2#160 = return g_y#158
                  return y.2#160
                1 => _c#199.
                  let y#161 = return g_y#158
                  let y.1#162 = unitary[H, k=3] y#161
                  let x#163 = return y.1#162
                  let a#164 = new
                  let a.1#165 = unitary[H, k=3] a#164
                  let (g_q#166, g_y#167) = return (a.1#165, x#163)
                  let g_b#168 = measure g_q#166
                  let w_out#194 = 
                      case g_b#168 of
                        0 => _c#195.
                          let y.2#169 = return g_y#167
                          return y.2#169
                        1 => _c#196.
                          let y#170 = return g_y#167
                          let y.1#171 = unitary[H, k=3] y#170
                          let x#172 = return y.1#171
                          let a#173 = new
                          let a.1#174 = unitary[H, k=3] a#173
                          let (g_q#175, g_y#176) = return (a.1#174, x#172)
                          let g_b#177 = measure g_q#175
                          let w_out#191 = 
                              case g_b#177 of
                                0 => _c#192.
                                  let y.2#178 = return g_y#176
                                  return y.2#178
                                1 => _c#193.
                                  let y#179 = return g_y#176
                                  let y.1#180 = unitary[H, k=3] y#179
                                  let x#181 = return y.1#180
                                  let a#182 = new
                                  let a.1#183 = unitary[H, k=3] a#182
                                  let (g_q#184, g_y#185) = return (a.1#183, x#181)
                                  let g_b#186 = measure g_q#184
                                  let w_out#188 = 
                                      case g_b#186 of
                                        0 => _c#189.
                                          let y.2#187 = return g_y#185
                                          return y.2#187
                                        1 => _c#190.
                                          bottom(while-cutoff#1)
                                  return w_out#188
                          return w_out#191
                  return w_out#194
          return w_out#197
  let r = return w_out#200
  return r
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[4];
creg m0[1];
creg m1[1];
creg f0[1];
creg m2[1];
creg f1[1];
creg m3[1];
creg f2[1];
creg m4[1];
creg cut0[1];
creg f3[1];
// proc rus: qubit parameters occupy q[0..0]
// returned qubits (in order): [0]
// returned bits (in order): []
// while-unrolling depth m = 5; cut-off registers: ['cut0']
h q[1];
measure q[1] -> m0[0];
reset q[1];
if(m0==1) h q[0];
if(m0==1) h q[1];
if(m0==1) measure q[1] -> m1[0];
if(m0==1) reset q[1];
if(m0==1) x q[1];
if(m1==1) cx q[1],q[2];
measure q[2] -> f0[0];
reset q[1];
reset q[2];
if(f0==1) h q[0];
if(f0==1) h q[1];
if(f0==1) measure q[1] -> m2[0];
if(f0==1) reset q[1];
if(f0==1) x q[1];
if(m2==1) cx q[1],q[2];
measure q[2] -> f1[0];
reset q[1];
reset q[2];
if(f1==1) h q[0];
if(f1==1) h q[1];
if(f1==1) measure q[1] -> m3[0];
if(f1==1) reset q[1];
if(f1==1) x q[1];
if(m3==1) cx q[1],q[2];
measure q[2] -> f2[0];
reset q[1];
reset q[2];
if(f2==1) h q[0];
if(f2==1) h q[1];
if(f2==1) measure q[1] -> m4[0];
if(f2==1) reset q[1];
if(f2==1) x q[2];
if(m4==1) cx q[2],q[3];
measure q[3] -> f3[0];
reset q[2];
reset q[3];
if(f3==1) x q[1];
measure q[1] -> cut0[0];
reset q[1];
```

Gate lowering exact: True.  Qubit slots: 4.  Cut-off registers: ['cut0'].

### Qiskit circuit

```
        ┌────────────────────────┐        ┌────── ┌───┐ ───────┐                                                                                 »
   q_0: ┤ State Preparation(1,0) ├────────┤ If-0  ┤ H ├  End-0 ├─────────────────────────────────────────────────────────────────────────────────»
        └─────────┬───┬──────────┘┌─┐     └──╥─── └───┘ ───────┘ ┌────── ┌───┐ ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐ ┌────── ┌───┐»
   q_1: ──────────┤ H ├───────────┤M├─|0>────╫───────────────────┤ If-0  ┤ H ├  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├─┤ If-0  ┤ X ├»
                  └───┘           └╥┘        ║                   └──╥─── └───┘ ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ └──╥─── └───┘»
   q_2: ───────────────────────────╫─────────╫──────────────────────╫──────────────────────╫─────╫──────────────╫──────────────────────╫─────────»
                                   ║         ║                      ║                      ║     ║              ║                      ║         »
   q_3: ───────────────────────────╫─────────╫──────────────────────╫──────────────────────╫─────╫──────────────╫──────────────────────╫─────────»
                                   ║      ┌──╨──┐                ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐      »
  m0: 1/═══════════════════════════╩══════╡ 0x1 ╞════════════════╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞══════»
                                   0      └─────┘                └─────┘                └─────┘  ║           └─────┘                └─────┘      »
  m1: 1/═════════════════════════════════════════════════════════════════════════════════════════╩═══════════════════════════════════════════════»
                                                                                                 0                                               »
  f0: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
  m2: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
  f1: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
  m3: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
  f2: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
  m4: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
cut0: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
  f3: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                 »
«                                                   ┌────── ┌───┐ ───────┐                                                                    »
«   q_0: ───────────────────────────────────────────┤ If-0  ┤ H ├  End-0 ├────────────────────────────────────────────────────────────────────»
«         ───────┐ ┌──────       ───────┐           └──╥─── └───┘ ───────┘ ┌────── ┌───┐ ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐ »
«   q_1:   End-0 ├─┤       ──■──        ├──|0>─────────╫───────────────────┤ If-0  ┤ H ├  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├─»
«         ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐         ║                   └──╥─── └───┘ ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ »
«   q_2: ──────────┤       ┤ X ├        ├──┤M├──|0>────╫──────────────────────╫──────────────────────╫─────╫──────────────╫───────────────────»
«                  └──╥─── └───┘ ───────┘  └╥┘         ║                      ║                      ║     ║              ║                   »
«   q_3: ─────────────╫─────────────────────╫──────────╫──────────────────────╫──────────────────────╫─────╫──────────────╫───────────────────»
«                     ║                     ║          ║                      ║                      ║     ║              ║                   »
«  m0: 1/═════════════╬═════════════════════╬══════════╬══════════════════════╬══════════════════════╬═════╬══════════════╬═══════════════════»
«                  ┌──╨──┐                  ║          ║                      ║                      ║     ║              ║                   »
«  m1: 1/══════════╡ 0x1 ╞══════════════════╬══════════╬══════════════════════╬══════════════════════╬═════╬══════════════╬═══════════════════»
«                  └─────┘                  ║       ┌──╨──┐                ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                »
«  f0: 1/═══════════════════════════════════╩═══════╡ 0x1 ╞════════════════╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════»
«                                           0       └─────┘                └─────┘                └─────┘  ║           └─────┘                »
«  m2: 1/══════════════════════════════════════════════════════════════════════════════════════════════════╩══════════════════════════════════»
«                                                                                                          0                                  »
«  f1: 1/═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
«                                                                                                                                             »
«
```

### Results

```
interpreter (loop controller capped at m = 5):
  total mass 0.968750
  outcome (): p = 0.968750
  while #1: guard evaluations 5, tail mass s_m = 0.031250, cut-off at guard = 0.031250
  unconditional state of the returned qubits:
[[0.8125+0.j 0.1562+0.j]
 [0.1562-0.j 0.1562+0.j]]

Aer (20000 shots):
  cut-off fraction 0.0306
  outcome (): frequency 0.9695
  estimated unconditional state of the returned qubits:
[[0.8126+0.j 0.1569-0.j]
 [0.1569+0.j 0.1569+0.j]]
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0007, chi2 p = 0.569
  cut-off mass: interpreter 0.03125  compiled 0.03055
  outcome (): state distance 0.0011 (tolerance 0.0359, 19389 shots)
```


## exit_now

Paper reference: §21.2.  Unrolling depth m = 3 (relevant to `while` loops only).

**Semantics.** Example 21.2: the guard prepares |0>, the loop exits immediately, L = id.

### Source

```
// Example 21.2: the guard prepares |0>, so the loop exits at once.  L = id (no tail).
proc exit_now() -> unit {
    r := while p := { q := new(); return q; } {
        measure { discard(p); q := new(); return (q, ()); };
        continue y => { q := new(); return q; }
        exit y => { return (); }
    };
    return r;
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'exit_now'
      .params:
      .ret_type:
        UnitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='r')
              .term:
                WhileTerm
                  .var = 'p'
                  .init:
                    BlockTerm
                      .block:
                        Block
                          .stmts:
                            LetStmt
                              .pattern:
                                PVar(name='q')
                              .term:
                                NewTerm()
                            ReturnStmt
                              .value:
                                Var(name='q')
                  .predicate:
                    BlockTerm
                      .block:
                        Block
                          .stmts:
                            DiscardStmt
                              .arg:
                                Var(name='p')
                            LetStmt
                              .pattern:
                                PVar(name='q')
                              .term:
                                NewTerm()
                            ReturnStmt
                              .value:
                                PairV
                                  .left:
                                    Var(name='q')
                                  .right:
                                    UnitV()
                  .cont_var = 'y'
                  .cont_body:
                    Block
                      .stmts:
                        LetStmt
                          .pattern:
                            PVar(name='q')
                          .term:
                            NewTerm()
                        ReturnStmt
                          .value:
                            Var(name='q')
                  .exit_var = 'y'
                  .exit_body:
                    Block
                      .stmts:
                        ReturnStmt
                          .value:
                            UnitV()
            ReturnStmt
              .value:
                Var(name='r')
```

### IR

```
proc exit_now() -> unit {
  let q = new
  let r = 
      while p = q {
        guard: measure first component of
          let () = discard p
          let q.1 = new
          return (q.1, ())
        continue y =>
          let q.2 = new
          return q.2
        exit y.1 =>
          return ()
      }
  return r
}
```

### Backend IR (for unrolled, while unrolled to m = 3)

```
proc exit_now() -> unit {
  let q = new
  let p#377 = return q
  let () = discard p#377
  let q.1#378 = new
  let (g_q#379, g_y#380) = return (q.1#378, ())
  let g_b#381 = measure g_q#379
  let w_out#405 = 
      case g_b#381 of
        0 => _c#406.
          let y.1#382 = return g_y#380
          return ()
        1 => _c#407.
          let y#383 = return g_y#380
          let q.2#384 = new
          let p#385 = return q.2#384
          let () = discard p#385
          let q.1#386 = new
          let (g_q#387, g_y#388) = return (q.1#386, ())
          let g_b#389 = measure g_q#387
          let w_out#402 = 
              case g_b#389 of
                0 => _c#403.
                  let y.1#390 = return g_y#388
                  return ()
                1 => _c#404.
                  let y#391 = return g_y#388
                  let q.2#392 = new
                  let p#393 = return q.2#392
                  let () = discard p#393
                  let q.1#394 = new
                  let (g_q#395, g_y#396) = return (q.1#394, ())
                  let g_b#397 = measure g_q#395
                  let w_out#399 = 
                      case g_b#397 of
                        0 => _c#400.
                          let y.1#398 = return g_y#396
                          return ()
                        1 => _c#401.
                          bottom(while-cutoff#1)
                  return w_out#399
          return w_out#402
  let r = return w_out#405
  return r
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
creg m0[1];
creg m1[1];
creg f0[1];
creg m2[1];
creg cut0[1];
creg f1[1];
// proc exit_now: no qubit parameters
// returned qubits (in order): []
// returned bits (in order): []
// while-unrolling depth m = 3; cut-off registers: ['cut0']
reset q[0];
measure q[0] -> m0[0];
reset q[0];
if(m0==1) reset q[0];
if(m0==1) measure q[0] -> m1[0];
if(m0==1) reset q[0];
if(m0==1) x q[1];
if(m1==1) cx q[1],q[2];
measure q[2] -> f0[0];
reset q[1];
reset q[2];
if(f0==1) reset q[0];
if(f0==1) measure q[0] -> m2[0];
if(f0==1) reset q[0];
if(f0==1) x q[1];
if(m2==1) cx q[1],q[2];
measure q[2] -> f1[0];
reset q[1];
reset q[2];
if(f1==1) x q[0];
measure q[0] -> cut0[0];
reset q[0];
```

Gate lowering exact: True.  Qubit slots: 3.  Cut-off registers: ['cut0'].

### Qiskit circuit

```
             ┌─┐     ┌──────       ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐                                                         »
   q_0: ─|0>─┤M├─|0>─┤ If-0  ─|0>─  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├─────────────────────────────────────────────────────────»
             └╥┘     └──╥───       ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ ┌────── ┌───┐ ───────┐ ┌──────       ───────┐           »
   q_1: ──────╫─────────╫──────────────────────╫─────╫──────────────╫───────────────────┤ If-0  ┤ X ├  End-0 ├─┤       ──■──        ├──|0>──────»
              ║         ║                      ║     ║              ║                   └──╥─── └───┘ ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐      »
   q_2: ──────╫─────────╫──────────────────────╫─────╫──────────────╫──────────────────────╫───────────────────┤       ┤ X ├        ├──┤M├──|0>─»
              ║      ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐                └──╥─── └───┘ ───────┘  └╥┘      »
  m0: 1/══════╩══════╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞═══════════════════╬═════════════════════╬═══════»
              0      └─────┘                └─────┘  ║           └─────┘                └─────┘                ┌──╨──┐                  ║       »
  m1: 1/═════════════════════════════════════════════╩═════════════════════════════════════════════════════════╡ 0x1 ╞══════════════════╬═══════»
                                                     0                                                         └─────┘                  ║       »
  f0: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════╩═══════»
                                                                                                                                        0       »
  m2: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
cut0: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
  f1: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
«        ┌──────       ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐                                                         ┌────── ┌───┐»
«   q_0: ┤ If-0  ─|0>─  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├─────────────────────────────────────────────────────────┤ If-0  ┤ X ├»
«        └──╥───       ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ ┌────── ┌───┐ ───────┐ ┌──────       ───────┐           └──╥─── └───┘»
«   q_1: ───╫──────────────────────╫─────╫──────────────╫───────────────────┤ If-0  ┤ X ├  End-0 ├─┤       ──■──        ├──|0>─────────╫─────────»
«           ║                      ║     ║              ║                   └──╥─── └───┘ ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐         ║         »
«   q_2: ───╫──────────────────────╫─────╫──────────────╫──────────────────────╫───────────────────┤       ┤ X ├        ├──┤M├──|0>────╫─────────»
«           ║                      ║     ║              ║                      ║                   └──╥─── └───┘ ───────┘  └╥┘         ║         »
«  m0: 1/═══╬══════════════════════╬═════╬══════════════╬══════════════════════╬══════════════════════╬═════════════════════╬══════════╬═════════»
«           ║                      ║     ║              ║                      ║                      ║                     ║          ║         »
«  m1: 1/═══╬══════════════════════╬═════╬══════════════╬══════════════════════╬══════════════════════╬═════════════════════╬══════════╬═════════»
«        ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐                   ║                     ║          ║         »
«  f0: 1/╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞═══════════════════╬═════════════════════╬══════════╬═════════»
«        └─────┘                └─────┘  ║           └─────┘                └─────┘                ┌──╨──┐                  ║          ║         »
«  m2: 1/════════════════════════════════╩═════════════════════════════════════════════════════════╡ 0x1 ╞══════════════════╬══════════╬═════════»
«                                        0                                                         └─────┘                  ║          ║         »
«cut0: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════╬══════════╬═════════»
«                                                                                                                           ║       ┌──╨──┐      »
«  f1: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════╩═══════╡ 0x1 ╞══════»
«                                                                                                                           0       └─────┘      »
«         ───────┐ ┌─┐     
«   q_0:   End-0 ├─┤M├─|0>─
«         ───────┘ └╥┘     
«   q_1: ───────────╫──────
«                   ║      
«   q_2: ───────────╫──────
«                   ║      
«  m0: 1/═══════════╬══════
«                   ║      
«  m1: 1/═══════════╬══════
«                   ║      
«  f0: 1/═══════════╬══════
«                   ║      
«  m2: 1/═══════════╬══════
«                   ║      
«cut0: 1/═══════════╩══════
«                   0      
«  f1: 1/══════════════════
«
```

### Results

```
interpreter (loop controller capped at m = 3):
  total mass 1.000000
  outcome (): p = 1.000000
  while #1: guard evaluations 1, tail mass s_m = 0.000000, cut-off at guard = 0.000000

Aer (20000 shots):
  cut-off fraction 0.0000
  outcome (): frequency 1.0000
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0000, chi2 p = 1.000
  cut-off mass: interpreter 0.00000  compiled 0.00000
```


## diverge

Paper reference: §21.1.  Unrolling depth m = 3 (relevant to `while` loops only).

**Semantics.** Example 21.1: the guard prepares |1>, the loop never exits, L = 0.  The interpreter reports tail mass 1 (it needs its safety cap); the compiled circuit sets the cut-off register on every shot.

### Source

```
// Example 21.1: the guard prepares |1>, the loop never exits.  L = 0 and the whole mass is tail.
proc diverge() -> unit {
    r := while p := { q := new(); return q; } {
        measure { discard(p); q := new(); q := apply[X](q); return (q, ()); };
        continue y => { q := new(); return q; }
        exit y => { return (); }
    };
    return r;
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'diverge'
      .params:
      .ret_type:
        UnitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='r')
              .term:
                WhileTerm
                  .var = 'p'
                  .init:
                    BlockTerm
                      .block:
                        Block
                          .stmts:
                            LetStmt
                              .pattern:
                                PVar(name='q')
                              .term:
                                NewTerm()
                            ReturnStmt
                              .value:
                                Var(name='q')
                  .predicate:
                    BlockTerm
                      .block:
                        Block
                          .stmts:
                            DiscardStmt
                              .arg:
                                Var(name='p')
                            LetStmt
                              .pattern:
                                PVar(name='q')
                              .term:
                                NewTerm()
                            LetStmt
                              .pattern:
                                PVar(name='q')
                              .term:
                                ApplyTerm
                                  .gate:
                                    FName(name='X')
                                  .arg:
                                    Var(name='q')
                            ReturnStmt
                              .value:
                                PairV
                                  .left:
                                    Var(name='q')
                                  .right:
                                    UnitV()
                  .cont_var = 'y'
                  .cont_body:
                    Block
                      .stmts:
                        LetStmt
                          .pattern:
                            PVar(name='q')
                          .term:
                            NewTerm()
                        ReturnStmt
                          .value:
                            Var(name='q')
                  .exit_var = 'y'
                  .exit_body:
                    Block
                      .stmts:
                        ReturnStmt
                          .value:
                            UnitV()
            ReturnStmt
              .value:
                Var(name='r')
```

### IR

```
proc diverge() -> unit {
  let q = new
  let r = 
      while p = q {
        guard: measure first component of
          let () = discard p
          let q.1 = new
          let q.2 = unitary[X, k=2] q.1
          return (q.2, ())
        continue y =>
          let q.3 = new
          return q.3
        exit y.1 =>
          return ()
      }
  return r
}
```

### Backend IR (for unrolled, while unrolled to m = 3)

```
proc diverge() -> unit {
  let q = new
  let p#457 = return q
  let () = discard p#457
  let q.1#458 = new
  let q.2#459 = unitary[X, k=2] q.1#458
  let (g_q#460, g_y#461) = return (q.2#459, ())
  let g_b#462 = measure g_q#460
  let w_out#488 = 
      case g_b#462 of
        0 => _c#489.
          let y.1#463 = return g_y#461
          return ()
        1 => _c#490.
          let y#464 = return g_y#461
          let q.3#465 = new
          let p#466 = return q.3#465
          let () = discard p#466
          let q.1#467 = new
          let q.2#468 = unitary[X, k=2] q.1#467
          let (g_q#469, g_y#470) = return (q.2#468, ())
          let g_b#471 = measure g_q#469
          let w_out#485 = 
              case g_b#471 of
                0 => _c#486.
                  let y.1#472 = return g_y#470
                  return ()
                1 => _c#487.
                  let y#473 = return g_y#470
                  let q.3#474 = new
                  let p#475 = return q.3#474
                  let () = discard p#475
                  let q.1#476 = new
                  let q.2#477 = unitary[X, k=2] q.1#476
                  let (g_q#478, g_y#479) = return (q.2#477, ())
                  let g_b#480 = measure g_q#478
                  let w_out#482 = 
                      case g_b#480 of
                        0 => _c#483.
                          let y.1#481 = return g_y#479
                          return ()
                        1 => _c#484.
                          bottom(while-cutoff#1)
                  return w_out#482
          return w_out#485
  let r = return w_out#488
  return r
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
creg m0[1];
creg m1[1];
creg f0[1];
creg m2[1];
creg cut0[1];
creg f1[1];
// proc diverge: no qubit parameters
// returned qubits (in order): []
// returned bits (in order): []
// while-unrolling depth m = 3; cut-off registers: ['cut0']
reset q[0];
x q[0];
measure q[0] -> m0[0];
reset q[0];
if(m0==1) reset q[0];
if(m0==1) x q[0];
if(m0==1) measure q[0] -> m1[0];
if(m0==1) reset q[0];
if(m0==1) x q[1];
if(m1==1) cx q[1],q[2];
measure q[2] -> f0[0];
reset q[1];
reset q[2];
if(f0==1) reset q[0];
if(f0==1) x q[0];
if(f0==1) measure q[0] -> m2[0];
if(f0==1) reset q[0];
if(f0==1) x q[1];
if(m2==1) cx q[1],q[2];
measure q[2] -> f1[0];
reset q[1];
reset q[2];
if(f1==1) x q[0];
measure q[0] -> cut0[0];
reset q[0];
```

Gate lowering exact: True.  Qubit slots: 3.  Cut-off registers: ['cut0'].

### Qiskit circuit

```
             ┌───┐┌─┐     ┌──────       ───────┐ ┌────── ┌───┐ ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐                                »
   q_0: ─|0>─┤ X ├┤M├─|0>─┤ If-0  ─|0>─  End-0 ├─┤ If-0  ┤ X ├  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├────────────────────────────────»
             └───┘└╥┘     └──╥───       ───────┘ └──╥─── └───┘ ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ ┌────── ┌───┐ ───────┐ ┌────── »
   q_1: ───────────╫─────────╫──────────────────────╫──────────────────────╫─────╫──────────────╫───────────────────┤ If-0  ┤ X ├  End-0 ├─┤       »
                   ║         ║                      ║                      ║     ║              ║                   └──╥─── └───┘ ───────┘ │ If-0  »
   q_2: ───────────╫─────────╫──────────────────────╫──────────────────────╫─────╫──────────────╫──────────────────────╫───────────────────┤       »
                   ║      ┌──╨──┐                ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐                └──╥─── »
  m0: 1/═══════════╩══════╡ 0x1 ╞════════════════╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞═══════════════════╬════»
                   0      └─────┘                └─────┘                └─────┘  ║           └─────┘                └─────┘                ┌──╨──┐ »
  m1: 1/═════════════════════════════════════════════════════════════════════════╩═════════════════════════════════════════════════════════╡ 0x1 ╞═»
                                                                                 0                                                         └─────┘ »
  f0: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                   »
  m2: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                   »
cut0: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                   »
  f1: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                   »
«                                 ┌──────       ───────┐ ┌────── ┌───┐ ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐                        »
«   q_0: ─────────────────────────┤ If-0  ─|0>─  End-0 ├─┤ If-0  ┤ X ├  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├────────────────────────»
«              ───────┐           └──╥───       ───────┘ └──╥─── └───┘ ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ ┌────── ┌───┐ ───────┐ »
«   q_1: ──■──        ├──|0>─────────╫──────────────────────╫──────────────────────╫─────╫──────────────╫───────────────────┤ If-0  ┤ X ├  End-0 ├─»
«        ┌─┴─┐  End-0 │  ┌─┐         ║                      ║                      ║     ║              ║                   └──╥─── └───┘ ───────┘ »
«   q_2: ┤ X ├        ├──┤M├──|0>────╫──────────────────────╫──────────────────────╫─────╫──────────────╫──────────────────────╫───────────────────»
«        └───┘ ───────┘  └╥┘         ║                      ║                      ║     ║              ║                      ║                   »
«  m0: 1/═════════════════╬══════════╬══════════════════════╬══════════════════════╬═════╬══════════════╬══════════════════════╬═══════════════════»
«                         ║          ║                      ║                      ║     ║              ║                      ║                   »
«  m1: 1/═════════════════╬══════════╬══════════════════════╬══════════════════════╬═════╬══════════════╬══════════════════════╬═══════════════════»
«                         ║       ┌──╨──┐                ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐                »
«  f0: 1/═════════════════╩═══════╡ 0x1 ╞════════════════╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞════════════════»
«                         0       └─────┘                └─────┘                └─────┘  ║           └─────┘                └─────┘                »
«  m2: 1/════════════════════════════════════════════════════════════════════════════════╩═════════════════════════════════════════════════════════»
«                                                                                        0                                                         »
«cut0: 1/══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
«                                                                                                                                                  »
«  f1: 1/══════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
«                                                                                                                                                  »
«                                         ┌────── ┌───┐ ───────┐ ┌─┐     
«   q_0: ─────────────────────────────────┤ If-0  ┤ X ├  End-0 ├─┤M├─|0>─
«        ┌──────       ───────┐           └──╥─── └───┘ ───────┘ └╥┘     
«   q_1: ┤       ──■──        ├──|0>─────────╫────────────────────╫──────
«        │ If-0  ┌─┴─┐  End-0 │  ┌─┐         ║                    ║      
«   q_2: ┤       ┤ X ├        ├──┤M├──|0>────╫────────────────────╫──────
«        └──╥─── └───┘ ───────┘  └╥┘         ║                    ║      
«  m0: 1/═══╬═════════════════════╬══════════╬════════════════════╬══════
«           ║                     ║          ║                    ║      
«  m1: 1/═══╬═════════════════════╬══════════╬════════════════════╬══════
«           ║                     ║          ║                    ║      
«  f0: 1/═══╬═════════════════════╬══════════╬════════════════════╬══════
«        ┌──╨──┐                  ║          ║                    ║      
«  m2: 1/╡ 0x1 ╞══════════════════╬══════════╬════════════════════╬══════
«        └─────┘                  ║          ║                    ║      
«cut0: 1/═════════════════════════╬══════════╬════════════════════╩══════
«                                 ║       ┌──╨──┐                 0      
«  f1: 1/═════════════════════════╩═══════╡ 0x1 ╞════════════════════════
«
```

### Results

```
interpreter (loop controller capped at m = 3):
  total mass 0.000000
  while #1: guard evaluations 3, tail mass s_m = 1.000000, cut-off at guard = 1.000000

Aer (20000 shots):
  cut-off fraction 1.0000
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0000, chi2 p = 1.000
  cut-off mass: interpreter 1.00000  compiled 1.00000
```


## loop_in_for

Paper reference: §14, §15.  Unrolling depth m = 3 (relevant to `while` loops only).

**Semantics.** A measured loop inside a counted loop (the two loops run in sequence).

### Source

```
// A while loop inside a counted loop: two fair-coin loops in sequence (L_m composed with itself).
proc twice() -> unit {
    u := for[2] s := () {
        r := while p := { q := new(); q := apply[H](q); return q; } {
            measure (p, ());
            continue y => { q := new(); q := apply[H](q); return q; }
            exit y => { return (); }
        };
        return r;
    };
    return u;
}
```

### AST

```
Program
  .procs:
    Proc
      .name = 'twice'
      .params:
      .ret_type:
        UnitT()
      .body:
        Block
          .stmts:
            LetStmt
              .pattern:
                PVar(name='u')
              .term:
                ForTerm
                  .count = 2
                  .var = 's'
                  .init:
                    ValueTerm
                      .value:
                        UnitV()
                  .body:
                    Block
                      .stmts:
                        LetStmt
                          .pattern:
                            PVar(name='r')
                          .term:
                            WhileTerm
                              .var = 'p'
                              .init:
                                BlockTerm
                                  .block:
                                    Block
                                      .stmts:
                                        LetStmt
                                          .pattern:
                                            PVar(name='q')
                                          .term:
                                            NewTerm()
                                        LetStmt
                                          .pattern:
                                            PVar(name='q')
                                          .term:
                                            ApplyTerm
                                              .gate:
                                                FName(name='H')
                                              .arg:
                                                Var(name='q')
                                        ReturnStmt
                                          .value:
                                            Var(name='q')
                              .predicate:
                                ValueTerm
                                  .value:
                                    PairV
                                      .left:
                                        Var(name='p')
                                      .right:
                                        UnitV()
                              .cont_var = 'y'
                              .cont_body:
                                Block
                                  .stmts:
                                    LetStmt
                                      .pattern:
                                        PVar(name='q')
                                      .term:
                                        NewTerm()
                                    LetStmt
                                      .pattern:
                                        PVar(name='q')
                                      .term:
                                        ApplyTerm
                                          .gate:
                                            FName(name='H')
                                          .arg:
                                            Var(name='q')
                                    ReturnStmt
                                      .value:
                                        Var(name='q')
                              .exit_var = 'y'
                              .exit_body:
                                Block
                                  .stmts:
                                    ReturnStmt
                                      .value:
                                        UnitV()
                        ReturnStmt
                          .value:
                            Var(name='r')
            ReturnStmt
              .value:
                Var(name='u')
```

### IR

```
proc twice() -> unit {
  let u = 
      for[2] s = () {
        let q = new
        let q.1 = unitary[H, k=3] q
        let r = 
            while p = q.1 {
              guard: measure first component of
                return (p, ())
              continue y =>
                let q.2 = new
                let q.3 = unitary[H, k=3] q.2
                return q.3
              exit y.1 =>
                return ()
            }
        return r
      }
  return u
}
```

### Backend IR (for unrolled, while unrolled to m = 3)

```
proc twice() -> unit {
  let s#593 = return ()
  let q#594 = new
  let q.1#595 = unitary[H, k=3] q#594
  let p#641 = return q.1#595
  let (g_q#642, g_y#643) = return (p#641, ())
  let g_b#644 = measure g_q#642
  let w_out#668 = 
      case g_b#644 of
        0 => _c#669.
          let y.1#645 = return g_y#643
          return ()
        1 => _c#670.
          let y#646 = return g_y#643
          let q.2#647 = new
          let q.3#648 = unitary[H, k=3] q.2#647
          let p#649 = return q.3#648
          let (g_q#650, g_y#651) = return (p#649, ())
          let g_b#652 = measure g_q#650
          let w_out#665 = 
              case g_b#652 of
                0 => _c#666.
                  let y.1#653 = return g_y#651
                  return ()
                1 => _c#667.
                  let y#654 = return g_y#651
                  let q.2#655 = new
                  let q.3#656 = unitary[H, k=3] q.2#655
                  let p#657 = return q.3#656
                  let (g_q#658, g_y#659) = return (p#657, ())
                  let g_b#660 = measure g_q#658
                  let w_out#662 = 
                      case g_b#660 of
                        0 => _c#663.
                          let y.1#661 = return g_y#659
                          return ()
                        1 => _c#664.
                          bottom(while-cutoff#1)
                  return w_out#662
          return w_out#665
  let r#601 = return w_out#668
  let s#602 = return r#601
  let q#603 = new
  let q.1#604 = unitary[H, k=3] q#603
  let p#611 = return q.1#604
  let (g_q#612, g_y#613) = return (p#611, ())
  let g_b#614 = measure g_q#612
  let w_out#638 = 
      case g_b#614 of
        0 => _c#639.
          let y.1#615 = return g_y#613
          return ()
        1 => _c#640.
          let y#616 = return g_y#613
          let q.2#617 = new
          let q.3#618 = unitary[H, k=3] q.2#617
          let p#619 = return q.3#618
          let (g_q#620, g_y#621) = return (p#619, ())
          let g_b#622 = measure g_q#620
          let w_out#635 = 
              case g_b#622 of
                0 => _c#636.
                  let y.1#623 = return g_y#621
                  return ()
                1 => _c#637.
                  let y#624 = return g_y#621
                  let q.2#625 = new
                  let q.3#626 = unitary[H, k=3] q.2#625
                  let p#627 = return q.3#626
                  let (g_q#628, g_y#629) = return (p#627, ())
                  let g_b#630 = measure g_q#628
                  let w_out#632 = 
                      case g_b#630 of
                        0 => _c#633.
                          let y.1#631 = return g_y#629
                          return ()
                        1 => _c#634.
                          bottom(while-cutoff#1)
                  return w_out#632
          return w_out#635
  let r#610 = return w_out#638
  let u = return r#610
  return u
}
```

### OpenQASM 2.0

```qasm
OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
creg m0[1];
creg m1[1];
creg f0[1];
creg m2[1];
creg cut0[1];
creg f1[1];
creg m3[1];
creg m4[1];
creg f2[1];
creg m5[1];
creg cut1[1];
creg f3[1];
// proc twice: no qubit parameters
// returned qubits (in order): []
// returned bits (in order): []
// while-unrolling depth m = 3; cut-off registers: ['cut0', 'cut1']
h q[0];
measure q[0] -> m0[0];
reset q[0];
if(m0==1) h q[0];
if(m0==1) measure q[0] -> m1[0];
if(m0==1) reset q[0];
if(m0==1) x q[1];
if(m1==1) cx q[1],q[2];
measure q[2] -> f0[0];
reset q[1];
reset q[2];
if(f0==1) h q[0];
if(f0==1) measure q[0] -> m2[0];
if(f0==1) reset q[0];
if(f0==1) x q[1];
if(m2==1) cx q[1],q[2];
measure q[2] -> f1[0];
reset q[1];
reset q[2];
if(f1==1) x q[0];
measure q[0] -> cut0[0];
reset q[0];
h q[0];
measure q[0] -> m3[0];
reset q[0];
if(m3==1) h q[0];
if(m3==1) measure q[0] -> m4[0];
if(m3==1) reset q[0];
if(m3==1) x q[1];
if(m4==1) cx q[1],q[2];
measure q[2] -> f2[0];
reset q[1];
reset q[2];
if(f2==1) h q[0];
if(f2==1) measure q[0] -> m5[0];
if(f2==1) reset q[0];
if(f2==1) x q[1];
if(m5==1) cx q[1],q[2];
measure q[2] -> f3[0];
reset q[1];
reset q[2];
if(f3==1) x q[0];
measure q[0] -> cut1[0];
reset q[0];
```

Gate lowering exact: True.  Qubit slots: 3.  Cut-off registers: ['cut0', 'cut1'].

### Qiskit circuit

```
        ┌───┐┌─┐     ┌────── ┌───┐ ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐                                                         »
   q_0: ┤ H ├┤M├─|0>─┤ If-0  ┤ H ├  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├─────────────────────────────────────────────────────────»
        └───┘└╥┘     └──╥─── └───┘ ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ ┌────── ┌───┐ ───────┐ ┌──────       ───────┐           »
   q_1: ──────╫─────────╫──────────────────────╫─────╫──────────────╫───────────────────┤ If-0  ┤ X ├  End-0 ├─┤       ──■──        ├──|0>──────»
              ║         ║                      ║     ║              ║                   └──╥─── └───┘ ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐      »
   q_2: ──────╫─────────╫──────────────────────╫─────╫──────────────╫──────────────────────╫───────────────────┤       ┤ X ├        ├──┤M├──|0>─»
              ║      ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐                └──╥─── └───┘ ───────┘  └╥┘      »
  m0: 1/══════╩══════╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞═══════════════════╬═════════════════════╬═══════»
              0      └─────┘                └─────┘  ║           └─────┘                └─────┘                ┌──╨──┐                  ║       »
  m1: 1/═════════════════════════════════════════════╩═════════════════════════════════════════════════════════╡ 0x1 ╞══════════════════╬═══════»
                                                     0                                                         └─────┘                  ║       »
  f0: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════╩═══════»
                                                                                                                                        0       »
  m2: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
cut0: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
  f1: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
  m3: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
  m4: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
  f2: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
  m5: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
cut1: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
  f3: 1/════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════════»
                                                                                                                                                »
«        ┌────── ┌───┐ ───────┐ ┌────── ┌─┐ ───────┐ ┌──────       ───────┐                                                         ┌────── ┌───┐»
«   q_0: ┤ If-0  ┤ H ├  End-0 ├─┤ If-0  ┤M├  End-0 ├─┤ If-0  ─|0>─  End-0 ├─────────────────────────────────────────────────────────┤ If-0  ┤ X ├»
«        └──╥─── └───┘ ───────┘ └──╥─── └╥┘ ───────┘ └──╥───       ───────┘ ┌────── ┌───┐ ───────┐ ┌──────       ───────┐           └──╥─── └───┘»
«   q_1: ───╫──────────────────────╫─────╫──────────────╫───────────────────┤ If-0  ┤ X ├  End-0 ├─┤       ──■──        ├──|0>─────────╫─────────»
«           ║                      ║     ║              ║                   └──╥─── └───┘ ───────┘ │ If-0  ┌─┴─┐  End-0 │  ┌─┐         ║         »
«   q_2: ───╫──────────────────────╫─────╫──────────────╫──────────────────────╫───────────────────┤       ┤ X ├        ├──┤M├──|0>────╫─────────»
«           ║                      ║     ║              ║                      ║                   └──╥─── └───┘ ───────┘  └╥┘         ║         »
«  m0: 1/═══╬══════════════════════╬═════╬══════════════╬══════════════════════╬══════════════════════╬═════════════════════╬══════════╬═════════»
«           ║                      ║     ║              ║                      ║                      ║                     ║          ║         »
«  m1: 1/═══╬══════════════════════╬═════╬══════════════╬══════════════════════╬══════════════════════╬═════════════════════╬══════════╬═════════»
«        ┌──╨──┐                ┌──╨──┐  ║           ┌──╨──┐                ┌──╨──┐                   ║                     ║          ║         »
«  f0: 1/╡ 0x1 ╞════════════════╡ 0x1 ╞══╬═══════════╡ 0x1 ╞════════════════╡ 0x1 ╞═══════════════════╬═════════════════════╬══════════╬═════════»
«        └─────┘                └─────┘  ║           └─────┘                └─────┘                ┌──╨──┐                  ║          ║         »
«  m2: 1/════════════════════════════════╩═════════════════════════════════════════════════════════╡ 0x1 ╞══════════════════╬══════════╬═════════»
«                                        0                                                         └─────┘                  ║          ║         »
«cut0: 1/═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════╬══════════╬═════════»
«
```

### Results

```
interpreter (loop controller capped at m = 3):
  total mass 0.765625
  outcome (): p = 0.765625
  while #1: guard evaluations 3, tail mass s_m = 0.125000, cut-off at guard = 0.125000
  while #1: guard evaluations 3, tail mass s_m = 0.109375, cut-off at guard = 0.109375

Aer (20000 shots):
  cut-off fraction 0.2328
  outcome (): frequency 0.7672
```

### Equivalence check

```
equivalent: True
  classical distribution: TV = 0.0016, chi2 p = 0.599
  cut-off mass: interpreter 0.23437  compiled 0.23280
```


## Loop examples at the default depth m = 32

The loop examples compiled at the default unrolling depth and compared with the reference interpreter.

| example | qubit slots | QASM lines | classical registers | TV distance | chi2 p | equivalent |
|---|---|---|---|---|---|---|
| fair_coin_while | 3 | 325 | 64 | 0.0000 | 1.000 | True |
| rus_hadamard | 4 | 356 | 64 | 0.0000 | 1.000 | True |
| exit_now | 3 | 325 | 64 | 0.0000 | 1.000 | True |
| diverge | 3 | 357 | 64 | 0.0000 | 1.000 | True |
| loop_in_for | 3 | 643 | 128 | 0.0000 | 1.000 | True |
