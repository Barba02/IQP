"""IR -> OpenQASM 2.0.

Input: the backend-ready IR of compiler.pipeline (no For/While nodes).  Output: program text plus the
metadata a harness needs to read results (slot of every returned qubit, location of every returned bit,
cut-off registers).  This module knows nothing about Qiskit.

How the paper's constructs map onto OpenQASM 2.0 (see docs/compatibility.md for the full table):
  new           a qubit slot that is |0> (slots are recycled; freed slots are `reset`)
  unitary       qelib1 gates (compiler.lowering), conditioned on the path condition
  measure       `measure q[s] -> mK[0]` into a fresh 1-bit register, then `reset` of the slot
  discard       `reset`  (trace out, then re-prepare |0>: exactly `discard` followed by a later `new`)
  case          both branches are emitted, every operation guarded by a path condition.  OpenQASM 2.0
                has only `if(creg==int)`, i.e. one register; a conjunction of outcomes is therefore
                materialised as a 1-bit flag register computed with two ancilla qubits
                (flag = parent AND outcome).  The two branch results are joined: qubits are routed to
                the slots of the first branch with conditional swaps, bits are copied into a fresh register.
  bottom        the unrolling cut-off of while (L_m): sets a dedicated 1-bit register `cutK` on the
                path that would have continued.  Never silently dropped.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from fqc import terms as F
from ir import nodes as N
from semantic import types as T
from .lowering import GateOp, Lowered, LoweringError, lower_region
from .pipeline import DEFAULT_DEPTH, deep_recursion, lower_ir


class CompileError(Exception):
    pass


# ---- compile-time values -------------------------------------------------------------
@dataclass(frozen=True)
class Slot:
    index: int


@dataclass(frozen=True)
class BitConst:
    value: int


@dataclass(frozen=True)
class BitReg:
    name: str


class _Bottom:
    """Value of a branch that ends in Bottom (cut-off)."""

    def __repr__(self):
        return "BOTTOM"


BOTTOM = _Bottom()


class Cond:
    """Path condition: parent AND (creg == val).  None stands for 'always'."""

    def __init__(self, parent: Optional["Cond"], creg: str, val: int):
        self.parent, self.creg, self.val = parent, creg, val
        self.flag: Optional[str] = None


def _qubits_of(v) -> List[int]:
    if isinstance(v, Slot):
        return [v.index]
    if isinstance(v, tuple):
        out = []
        for x in v:
            out += _qubits_of(x)
        return out
    return []


def _bits_of(v) -> List[Any]:
    if isinstance(v, (BitConst, BitReg)):
        return [v]
    if isinstance(v, tuple):
        out = []
        for x in v:
            out += _bits_of(x)
        return out
    return []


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

    @property
    def exact(self) -> bool:
        return all(r.exact for r in self.regions)


class Generator:
    def __init__(self, allow_numeric: bool = True):
        self.allow_numeric = allow_numeric
        self.lines: List[str] = []
        self.cregs: List[Tuple[str, int]] = []
        self.occupied: set = set()
        self.nslots = 0
        self.counter: Dict[str, int] = {}
        self.regions: List[RegionReport] = []
        self.cutoffs: List[str] = []

    # --- resources -------------------------------------------------------------------
    def alloc(self) -> int:
        i = 0
        while i in self.occupied:
            i += 1
        self.occupied.add(i)
        self.nslots = max(self.nslots, i + 1)
        return i

    def free(self, i: int):
        self.occupied.discard(i)

    def new_creg(self, prefix: str) -> str:
        k = self.counter.get(prefix, 0)
        self.counter[prefix] = k + 1
        name = f"{prefix}{k}"
        self.cregs.append((name, 1))
        return name

    # --- emission --------------------------------------------------------------------
    def reg_cond(self, c: Cond) -> Tuple[str, int]:
        if c.parent is None:
            return (c.creg, c.val)
        if c.flag is None:
            pc, pv = self.reg_cond(c.parent)
            a, a2 = self.alloc(), self.alloc()
            f = self.new_creg("f")
            self.lines.append(f"if({pc}=={pv}) x q[{a}];")
            self.lines.append(f"if({c.creg}=={c.val}) cx q[{a}],q[{a2}];")
            self.lines.append(f"measure q[{a2}] -> {f}[0];")
            self.lines.append(f"reset q[{a}];")
            self.lines.append(f"reset q[{a2}];")
            self.free(a)
            self.free(a2)
            c.flag = f
        return (c.flag, 1)

    def prefix(self, c: Optional[Cond]) -> str:
        if c is None:
            return ""
        r, v = self.reg_cond(c)
        return f"if({r}=={v}) "

    def emit(self, text: str, c: Optional[Cond]):
        self.lines.append(self.prefix(c) + text)

    def emit_gate(self, name: str, params: Tuple[str, ...], slots: List[int], c: Optional[Cond]):
        pre = self.prefix(c)
        if name == "swap":
            a, b = slots
            for x, y in ((a, b), (b, a), (a, b)):
                self.lines.append(f"{pre}cx q[{x}],q[{y}];")
            return
        ps = f"({','.join(params)})" if params else ""
        self.lines.append(f"{pre}{name}{ps} " + ",".join(f"q[{s}]" for s in slots) + ";")

    # --- compilation of terms --------------------------------------------------------
    def eval(self, v: N.IValue, env):
        if isinstance(v, N.IVar):
            return env[v.name]
        if isinstance(v, N.IUnit):
            return ()
        if isinstance(v, N.IBit):
            return BitConst(v.value)
        return (self.eval(v.left, env), self.eval(v.right, env))

    def bind(self, pat: N.Pat, val, env):
        if isinstance(pat, N.PVar):
            env[pat.name] = val
        elif isinstance(pat, N.PPair):
            self.bind(pat.left, val[0], env)
            self.bind(pat.right, val[1], env)

    def comp(self, t: N.Term, env: Dict[str, Any], cond: Optional[Cond]):
        while True:
            if isinstance(t, N.Return):
                return self.eval(t.value, env)
            if isinstance(t, N.Let):
                v = self.comp_prim(t.rhs, env, cond)
                if v is BOTTOM:
                    return BOTTOM
                self.bind(t.pat, v, env)
                t = t.body
                continue
            return self.comp_prim(t, env, cond)

    def comp_prim(self, t: N.Term, env, cond):
        if isinstance(t, (N.Return, N.Let)):
            return self.comp(t, env, cond)
        if isinstance(t, N.New):
            s = self.alloc()
            return Slot(s)
        if isinstance(t, N.Unitary):
            return self.comp_unitary(t, env, cond)
        if isinstance(t, N.Measure):
            q = self.eval(t.arg, env)
            assert isinstance(q, Slot)
            m = self.new_creg("m")
            self.emit(f"measure q[{q.index}] -> {m}[0];", cond)
            self.emit(f"reset q[{q.index}];", cond)
            self.free(q.index)
            return BitReg(m)
        if isinstance(t, N.Discard):
            for s in _qubits_of(self.eval(t.arg, env)):
                self.emit(f"reset q[{s}];", cond)
                self.free(s)
            return ()
        if isinstance(t, N.Case):
            return self.comp_case(t, env, cond)
        if isinstance(t, N.Bottom):
            a = self.alloc()
            c = self.new_creg("cut")
            self.cutoffs.append(c)
            self.emit(f"x q[{a}];", cond)
            self.lines.append(f"measure q[{a}] -> {c}[0];")
            self.lines.append(f"reset q[{a}];")
            self.free(a)
            return BOTTOM
        raise CompileError(f"backend cannot compile {type(t).__name__}; run compiler.pipeline.lower_ir first")

    def comp_unitary(self, t: N.Unitary, env, cond):
        arg = self.eval(t.arg, env)
        slots = _qubits_of(arg)
        try:
            lo = lower_region(t.fqc, t.level, self.allow_numeric)
        except LoweringError as e:
            raise CompileError(f"{t.label or F.show_term(t.fqc)}: {e}") from e
        self.regions.append(
            RegionReport(t.label or F.show_term(t.fqc), t.level, [g.name + (f"({','.join(g.params)})" if g.params else "") for g in lo.ops], lo.exact, list(lo.notes), lo.max_error)
        )
        for g in lo.ops:
            self.emit_gate(g.name, g.params, [slots[w] for w in g.qubits], cond)
        return _rebuild(t.fqc.tgt, list(slots))

    def comp_case(self, t: N.Case, env, cond):
        s = self.eval(t.scrut, env)
        if isinstance(s, BitConst):
            e2 = dict(env)
            if s.value == 1:
                e2[t.one_var] = ()
                return self.comp(t.one, e2, cond)
            e2[t.zero_var] = ()
            return self.comp(t.zero, e2, cond)
        assert isinstance(s, BitReg), s
        c0, c1 = Cond(cond, s.name, 0), Cond(cond, s.name, 1)
        occ_in = set(self.occupied)
        e0 = dict(env)
        e0[t.zero_var] = ()
        v0 = self.comp(t.zero, e0, c0)
        occ0 = set(self.occupied)
        self.occupied = set(occ_in)
        e1 = dict(env)
        e1[t.one_var] = ()
        v1 = self.comp(t.one, e1, c1)
        occ1 = set(self.occupied)
        if v0 is BOTTOM and v1 is BOTTOM:
            self.occupied = occ_in
            return BOTTOM
        if v0 is BOTTOM:
            self.occupied = occ1
            return v1
        if v1 is BOTTOM:
            self.occupied = occ0
            return v0
        self.occupied = occ0
        self.nslots = max(self.nslots, max(occ1, default=-1) + 1)
        return self.join(v0, c0, v1, c1)

    # --- join of the two branch results -----------------------------------------------
    def join(self, v0, c0: Cond, v1, c1: Cond):
        q0, q1 = _qubits_of(v0), _qubits_of(v1)
        if len(q0) != len(q1):
            raise CompileError("internal error: case branches return different qubit counts")
        cur = list(q1)
        for i, target in enumerate(q0):
            if cur[i] == target:
                continue
            self.emit_gate("swap", (), [cur[i], target], c1)
            old = cur[i]
            for j in range(len(cur)):
                if cur[j] == target:
                    cur[j] = old
            cur[i] = target
        return self.join_value(v0, c0, v1, c1)

    def join_value(self, v0, c0, v1, c1):
        if isinstance(v0, Slot):
            return v0
        if isinstance(v0, tuple):
            if len(v0) == 0:
                return ()
            return (self.join_value(v0[0], c0, v1[0], c1), self.join_value(v0[1], c0, v1[1], c1))
        # bits
        if isinstance(v0, BitConst) and isinstance(v1, BitConst) and v0.value == v1.value:
            return v0
        if isinstance(v0, BitReg) and v0 == v1:
            return v0
        r = self.new_creg("r")
        a = self.alloc()
        for v, c in ((v0, c0), (v1, c1)):
            if isinstance(v, BitConst):
                if v.value == 1:
                    self.emit(f"x q[{a}];", c)
            else:
                self.emit(f"x q[{a}];", Cond(c, v.name, 1))
        self.lines.append(f"measure q[{a}] -> {r}[0];")
        self.lines.append(f"reset q[{a}];")
        self.free(a)
        return BitReg(r)


def _rebuild(ftype: F.FType, slots: List[int]):
    if ftype == F.ONE:
        return ()
    if ftype == F.TWO:
        return Slot(slots.pop(0))
    if isinstance(ftype, F.Tensor):
        l = _rebuild(ftype.left, slots)
        r = _rebuild(ftype.right, slots)
        return (l, r)
    raise CompileError(f"unsupported region type {F.show_type(ftype)}")


@deep_recursion
def compile_to_openqasm2(ir: N.IRProgram, depth: int = DEFAULT_DEPTH, entry: Optional[str] = None, bit_args: Optional[Dict[str, int]] = None, n_reference: int = 0, allow_numeric: bool = True) -> QasmProgram:
    """Compile the entry procedure.  `depth` is the while-unrolling depth m (decision D2)."""
    lowered = lower_ir(ir, depth)
    proc = lowered.entry_proc() if entry is None else next(p for p in lowered.procs if p.name == entry)
    bit_args = bit_args or {}
    g = Generator(allow_numeric)
    env: Dict[str, Any] = {}
    n_param = 0
    for name, ty in proc.params:
        env[name] = _param_value(g, name, ty, bit_args)
    n_param = len(g.occupied)
    result = g.comp(proc.body, env, None)
    if result is BOTTOM:
        raise CompileError("the entry procedure always reaches the unrolling cut-off (L_m = 0 for this depth)")
    out_slots = _qubits_of(result)
    out_bits = [("const", b.value) if isinstance(b, BitConst) else ("reg", b.name) for b in _bits_of(result)]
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
    inexact = [r for r in g.regions if not r.exact]
    if inexact:
        comments.append(f"// NOTE: {len(inexact)} FQC region(s) lowered with double-precision angles (decision D8; max reconstruction error {max(r.max_error for r in inexact):.1e}); not an exact translation")
    text = "\n".join(head + comments + g.lines) + "\n"
    return QasmProgram(text, nq, n_param, n_reference, out_slots, out_bits, list(g.cutoffs), list(g.cregs), g.regions, depth)


def _param_value(g: Generator, name: str, ty: T.Ty, bit_args: Dict[str, int]):
    if isinstance(ty, T.QubitTy):
        return Slot(g.alloc())
    if isinstance(ty, T.UnitTy):
        return ()
    if isinstance(ty, T.BitTy):
        if name not in bit_args:
            raise CompileError(f"bit parameter '{name}' needs a compile-time value (bit_args)")
        return BitConst(int(bit_args[name]))
    if isinstance(ty, T.ProdTy):
        sub = bit_args.get(name) or (None, None)
        return (_param_value(g, name + ".0", ty.left, {name + ".0": sub[0]} if sub[0] is not None else {}), _param_value(g, name + ".1", ty.right, {name + ".1": sub[1]} if sub[1] is not None else {}))
    raise CompileError(f"unsupported parameter type {ty}")
