"""Reversible program -> OpenQASM 2.0.

Input: reversible.translate.plan(ir), the steps of the reversible form: fresh wires, FQC unitaries under path
conditions, and classical records.  These are the steps that reversible/engine.py executes for the
interpreter; this module only decides how each step is written in OpenQASM 2.0.
Output: program text plus the metadata a harness needs to read results (slot of every returned qubit, location
of every returned bit, cut-off registers).  This module knows nothing about Qiskit.

The reversible form measures everything once, at the end.  It can be emitted in two ways:

  default    a record is measured as soon as it is created, and later conditions are classical `if`s.  This is
             the same channel, because measurement commutes with control (FQC axiom B).  Slots are recycled.
  deferred   the literal reading: conditions stay quantum controls (C0 / C1) on record wires, one slot per wire,
             no `if`, no `reset`, and every `measure` comes at the end.

How the paper's constructs map onto OpenQASM 2.0 in the default mode (see docs/openqasm-translation.md):
  new           a qubit slot that is |0> (slots are recycled; freed slots are `reset`)
  unitary       qelib1 gates (compiler.lowering), conditioned on the path condition
  measure       `measure q[s] -> mK[0]` into a 1-bit register, then `reset` of the slot
  discard       `reset`  (trace out, then re-prepare |0>: exactly `discard` followed by a later `new`)
  case          both branches are emitted, every operation guarded by a path condition.  OpenQASM 2.0
                has only `if(creg==int)`, i.e. one register; a conjunction of outcomes is therefore
                materialised as a 1-bit flag register computed with two ancilla qubits
                (flag = parent AND outcome).  The two branch results are joined: qubits are routed to
                the slots of the first branch with conditional swaps, bits are copied into a fresh register.
  bottom        the unrolling cut-off of while (L_m): sets a dedicated 1-bit register `cutK` on the
                path that would have continued.  Never silently dropped.

In the deferred mode each gate of a region is controlled on its own.  A region is lowered up to a global phase,
so its controlled form is exact up to a phase that depends only on records; records are only ever controls, so
the final measurement cancels that phase.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from fqc import terms as F
from ir import nodes as N
from reversible import translate as R
from .lowering import GateOp, Lowered, LoweringError, lower_region
from ir.passes import deep_recursion
from reversible.translate import DEFAULT_DEPTH


class CompileError(Exception):
    pass


@dataclass
class RegionReport:
    label: str
    level: int
    gates: List[str]
    exact: bool
    notes: List[str]
    max_error: float


@dataclass
class QasmProgram:
    text: str
    n_slots: int
    n_param_qubits: int
    n_reference: int
    output_slots: List[int]  # slots of the returned qubits, in the value's left-to-right order
    output_bits: List[Tuple[str, Any]]  # ('const', v) or ('reg', name)
    cutoff_regs: List[str]
    cregs: List[Tuple[str, int]]
    regions: List[RegionReport]
    depth: int
    warnings: List[str] = field(default_factory=list)
    deferred: bool = False

    @property
    def exact(self) -> bool:
        return all(r.exact for r in self.regions)


class _Emitter:
    def __init__(self, plan: R.Plan, allow_numeric: bool):
        self.plan = plan
        self.allow_numeric = allow_numeric
        self.lines: List[str] = []
        self.cregs: List[Tuple[str, int]] = []
        self.counter: Dict[str, int] = {}
        self.regions: List[RegionReport] = []
        self.cutoffs: List[str] = []
        self.reg: Dict[int, str] = {}  # record wire -> classical register
        self.nslots = 0

    def new_creg(self, prefix: str) -> str:
        k = self.counter.get(prefix, 0)
        self.counter[prefix] = k + 1
        name = f"{prefix}{k}"
        self.cregs.append((name, 1))
        return name

    def lower(self, op: R.Apply) -> Lowered:
        try:
            lo = lower_region(op.term, op.level, self.allow_numeric)
        except LoweringError as e:
            raise CompileError(f"{op.label}: {e}") from e
        names = [g.name + (f"({','.join(g.params)})" if g.params else "") for g in lo.ops]
        self.regions.append(RegionReport(op.label, op.level, names, lo.exact, list(lo.notes), lo.max_error))
        return lo

    def gate(self, name: str, params: Tuple[str, ...], slots: List[int], pre: str = ""):
        if name == "swap":
            a, b = slots
            for x, y in ((a, b), (b, a), (a, b)):
                self.lines.append(f"{pre}cx q[{x}],q[{y}];")
            return
        ps = f"({','.join(params)})" if params else ""
        self.lines.append(f"{pre}{name}{ps} " + ",".join(f"q[{s}]" for s in slots) + ";")


def _quantum_wires(op) -> Tuple[int, ...]:
    """Wires an operation uses as qubits (a record used as a condition is classical in the default mode)."""
    if isinstance(op, (R.New, R.Measure)):
        return (op.wire,)
    if isinstance(op, (R.Apply, R.Discard)):
        return op.wires
    if isinstance(op, R.Route):
        return (op.a, op.b)
    return ()


class _MeasureEarly(_Emitter):
    """Records are classical registers.  A wire holds a slot from its first to its last use as a qubit, so a slot
    that any later step (of either branch) still needs is never handed out or reset."""

    def __init__(self, plan: R.Plan, allow_numeric: bool):
        super().__init__(plan, allow_numeric)
        self.slot: Dict[int, int] = {}
        self.held: set = set()
        self.flags: Dict[R.Path, str] = {}
        self.last: Dict[int, int] = {}
        for i, op in enumerate(plan.ops):
            for w in _quantum_wires(op):
                self.last[w] = i
        for q in R._qubits(plan.result):
            self.last[q.wire] = len(plan.ops)

    def take(self) -> int:
        i = 0
        while i in self.held:
            i += 1
        self.held.add(i)
        self.nslots = max(self.nslots, i + 1)
        return i

    def release(self, *slots: int):
        self.held.difference_update(slots)

    def prefix(self, path: R.Path) -> str:
        if not path:
            return ""
        wire, value = path[-1]
        if len(path) == 1:
            return f"if({self.reg[wire]}=={value}) "
        if path not in self.flags:
            parent = self.prefix(path[:-1])
            a, a2 = self.take(), self.take()
            f = self.new_creg("f")
            self.lines.append(f"{parent}x q[{a}];")
            self.lines.append(f"if({self.reg[wire]}=={value}) cx q[{a}],q[{a2}];")
            self.lines.append(f"measure q[{a2}] -> {f}[0];")
            self.lines.append(f"reset q[{a}];")
            self.lines.append(f"reset q[{a2}];")
            self.release(a, a2)
            self.flags[path] = f
        return f"if({self.flags[path]}==1) "

    def set_register(self, name: str, conditions: List[R.Path]):
        """name := OR of mutually exclusive path conditions, written on every path."""
        a = self.take()
        for path in conditions:
            self.lines.append(f"{self.prefix(path)}x q[{a}];")
        self.lines.append(f"measure q[{a}] -> {name}[0];")
        self.lines.append(f"reset q[{a}];")
        self.release(a)

    def step(self, op):
        if isinstance(op, R.New):
            self.slot[op.wire] = self.take()
        elif isinstance(op, R.Apply):
            for g in self.lower(op).ops:
                self.gate(g.name, g.params, [self.slot[op.wires[w]] for w in g.qubits], self.prefix(op.path))
        elif isinstance(op, R.Measure):
            if op.wire not in self.reg:  # both branches may measure the same wire: they share the register
                self.reg[op.wire] = self.new_creg("m")
            pre, s = self.prefix(op.path), self.slot[op.wire]
            self.lines.append(f"{pre}measure q[{s}] -> {self.reg[op.wire]}[0];")
            self.lines.append(f"{pre}reset q[{s}];")
        elif isinstance(op, R.Discard):
            for w in op.wires:
                self.lines.append(f"{self.prefix(op.path)}reset q[{self.slot[w]}];")
        elif isinstance(op, R.Cut):
            name = self.new_creg("cut")
            self.cutoffs.append(name)
            self.set_register(name, [op.path])
        elif isinstance(op, R.Record):
            self.reg[op.wire] = self.new_creg("r")
            conditions = []
            for src, when in op.sources:
                if src.const == 1:
                    conditions.append(when)
                elif src.wire is not None:
                    conditions.append(when + ((src.wire, 1),))
            self.set_register(self.reg[op.wire], conditions)
        elif isinstance(op, R.Route):
            self.gate("swap", (), [self.slot[op.a], self.slot[op.b]], self.prefix(op.when))

    def run(self) -> List[int]:
        """Emits the program; returns the slots of the returned qubits."""
        for w in self.plan.inputs:
            self.slot[w] = self.take()
        for i, op in enumerate(self.plan.ops):
            self.step(op)
            self.release(*(self.slot[w] for w in _quantum_wires(op) if self.last[w] == i))
        return [self.slot[q.wire] for q in R._qubits(self.plan.result)]


class _Deferred(_Emitter):
    """One slot per wire and no classical control: a path condition is a quantum control on its record wires."""

    def __init__(self, plan: R.Plan, allow_numeric: bool):
        super().__init__(plan, allow_numeric)
        self.nslots = plan.n_wires
        self.ancillas = 0  # in use; they sit above the wires and are always uncomputed

    def and_bit(self, a: int, b: int) -> int:
        """Compute a AND b into a clean ancilla (release with and_undo)."""
        out = self.plan.n_wires + self.ancillas
        self.ancillas += 1
        self.nslots = max(self.nslots, out + 1)
        self.gate("ccx", (), [a, b, out])
        return out

    def and_undo(self, a: int, b: int, out: int):
        self.gate("ccx", (), [a, b, out])
        self.ancillas -= 1

    def under(self, path: R.Path, body):
        """Run body(c), c being one qubit that is 1 exactly when the path holds (None: unconditionally)."""
        need: Dict[int, int] = {}
        for wire, value in path:
            if need.setdefault(wire, value) != value:
                return  # contradictory condition: never taken
        flips = [w for w, v in need.items() if v == 0]
        for w in flips:
            self.gate("x", (), [w])
        control, chain = None, []
        for w in need:
            if control is None:
                control = w
            else:
                out = self.and_bit(control, w)
                chain.append((control, w, out))
                control = out
        body(control)
        for a, b, out in reversed(chain):
            self.and_undo(a, b, out)
        for w in flips:
            self.gate("x", (), [w])

    def controlled(self, c: Optional[int], name: str, params: Tuple[str, ...], slots: List[int]):
        """A qelib1 gate controlled on qubit c, exact up to a phase on c (which is a record)."""
        if c is None:
            self.gate(name, params, slots)
            return
        t = slots[-1]
        angle = {"s": "pi/2", "sdg": "-pi/2", "t": "pi/4", "tdg": "-pi/4"}.get(name)
        if name in ("x", "y", "z", "h"):
            self.gate("c" + name, (), [c, t])
        elif angle or name == "u1":
            self.gate("cu1", (angle,) if angle else params, [c, t])
        elif name == "rx":  # rx(a) = H diag(1, e^(ia)) H up to a phase
            self.gate("h", (), [t])
            self.gate("cu1", params, [c, t])
            self.gate("h", (), [t])
        elif name == "u3":
            self.gate("cu3", params, [c, t])
        elif name == "swap":
            a, b = slots
            self.gate("cx", (), [b, a])
            self.gate("ccx", (), [c, a, b])
            self.gate("cx", (), [b, a])
        elif name == "cx":
            self.gate("ccx", (), [c, *slots])
        elif name in ("cy", "cz"):
            before, after = {"cy": ("sdg", "s"), "cz": ("h", "h")}[name]
            self.gate(before, (), [t])
            self.gate("ccx", (), [c, *slots])
            self.gate(after, (), [t])
        elif name in ("ch", "cu1", "cu3", "ccx"):  # fold the gate's own first control into c
            both = self.and_bit(c, slots[0])
            self.controlled(both, name[1:], params, slots[1:])
            self.and_undo(c, slots[0], both)
        else:
            raise CompileError(f"no controlled form for gate '{name}'")

    def x_under(self, path: R.Path, target: int):
        self.under(path, lambda c: self.controlled(c, "x", (), [target]))

    def step(self, op):
        if isinstance(op, R.Apply):
            ops = self.lower(op).ops
            if ops:
                self.under(op.path, lambda c: [self.controlled(c, g.name, g.params, [op.wires[w] for w in g.qubits]) for g in ops])
        elif isinstance(op, R.Cut):
            self.x_under(op.path, op.flag)
        elif isinstance(op, R.Record):
            for src, when in op.sources:
                if src.const == 1:
                    self.x_under(when, op.wire)
                elif src.wire is not None:
                    self.x_under(when + ((src.wire, 1),), op.wire)
        elif isinstance(op, R.Route):
            self.under(op.when, lambda c: self.controlled(c, "swap", (), [op.a, op.b]))
        # New: the wire is already |0>.  Measure: from here on it is only a control.  Discard: never read.

    def run(self) -> List[int]:
        for op in self.plan.ops:
            self.step(op)
        records = {op.wire for op in self.plan.ops if isinstance(op, R.Record)}
        returned: List[int] = []

        def walk(v):
            if isinstance(v, R.C):
                if v.wire is not None:
                    returned.append(v.wire)
            elif isinstance(v, tuple):
                for x in v:
                    walk(x)

        walk(self.plan.result)
        for w in returned:
            if w not in self.reg:
                self.reg[w] = self.new_creg("r" if w in records else "m")
                self.lines.append(f"measure q[{w}] -> {self.reg[w]}[0];")
        for flag in self.plan.cut_flags:
            name = self.new_creg("cut")
            self.cutoffs.append(name)
            self.lines.append(f"measure q[{flag}] -> {name}[0];")
        return [q.wire for q in R._qubits(self.plan.result)]


def _bit_leaves(v) -> List[R.C]:
    if isinstance(v, R.C):
        return [v]
    if isinstance(v, tuple):
        return [b for x in v for b in _bit_leaves(x)]
    return []


@deep_recursion
def compile_to_openqasm2(ir: N.IRProgram, depth: int = DEFAULT_DEPTH, entry: Optional[str] = None, bit_args: Optional[Dict[str, int]] = None, n_reference: int = 0, allow_numeric: bool = True, deferred: bool = False) -> QasmProgram:
    """Compile the entry procedure.  `depth` is the while-unrolling depth m.  `deferred` keeps every
    measurement at the end, as in the reversible form."""
    try:
        plan = R.plan(ir, depth, bit_args, entry)
    except R.TranslationError as e:
        raise CompileError(str(e)) from e
    proc = ir.entry_proc() if entry is None else next(p for p in ir.procs if p.name == entry)
    g = (_Deferred if deferred else _MeasureEarly)(plan, allow_numeric)
    out_slots = g.run()
    out_bits = [("const", b.const) if b.const is not None else ("reg", g.reg[b.wire]) for b in _bit_leaves(plan.result)]
    n_param = len(plan.inputs)
    nq = max(g.nslots, n_param, 1)
    head = ["OPENQASM 2.0;", 'include "qelib1.inc";', f"qreg q[{nq}];"]
    if n_reference:
        head.append(f"qreg ref[{n_reference}];")
    for name, size in g.cregs:
        head.append(f"creg {name}[{size}];")
    comments = [
        f"// proc {proc.name}: qubit parameters occupy q[0..{n_param - 1}]" if n_param else f"// proc {proc.name}: no qubit parameters",
        f"// returned qubits (in order): {out_slots}",
        f"// returned bits (in order): {out_bits}",
        f"// while-unrolling depth m = {depth}; cut-off registers: {g.cutoffs}",
    ]
    if deferred:
        comments.append("// deferred measurement: conditions are quantum controls, all measurements are at the end")
    inexact = [r for r in g.regions if not r.exact]
    if inexact:
        comments.append(f"// NOTE: {len(inexact)} FQC region(s) lowered with double-precision angles (max reconstruction error {max(r.max_error for r in inexact):.1e}); not an exact translation")
    text = "\n".join(head + comments + g.lines) + "\n"
    return QasmProgram(text, nq, n_param, n_reference, out_slots, out_bits, list(g.cutoffs), list(g.cregs), g.regions, depth, deferred=deferred)
