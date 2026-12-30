"""IR -> one reversible program in Free Quantum Computing form:

    fresh qubits |0>  ;  a reversible term u  ;  measure / discard everything once, at the end

This module is the single definition of what an ISA program does.  It reads the IR once and produces the
program as a sequence of steps (the classes New ... Live below).  Every backend consumes that sequence:

    reversible/engine.py                executes the steps on a classical-quantum state (the interpreter)
    compiler/openqasm2_generator.py     prints the steps as OpenQASM 2.0
    translate() in this module          reads the steps as controlled FQC generators (exact reasoning)

This is the FQC statement that a program using auxiliary qubits, classical control and measurement
anywhere compiles into a program with a single measurement at the end.  Construct by construct:

    new                     a fresh |0> wire                                   (FQC: new)
    apply[u]                u read structurally, never as a matrix
    measure q               the wire stops being acted on and becomes a classical record,
                            read at the end                 (measure commutes with control, axiom B)
    if b then c1 else c0    C0(c0) ; C1(c1) on b's wire     (D(u,v) = d^-1 (u + v) d; One Rig C0, C1)
    discard q               nothing: the wire is never read  (discard o u = discard, axiom C)
    for[N]                  N copies of the body, exactly
    while                   one guard evaluation at a time (ir.passes.while_stage); an Unfolding decides
                            after each evaluation whether the loop goes on.  Where it stops, the path
                            that would have continued sets a flag wire (Cut).

NOT taken from the FQC paper (design choices of this translation):
    * where the two branches of an `if` leave a result on different wires, it is routed with
      controlled swaps (quantum data) or controlled copies (classical records);
    * a while-loop is a finite approximant L_m.  Unbounded loops have no finite term.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

from fqc import terms as F
from ir import nodes as N
from ir import passes
from ir.passes import deep_recursion
from semantic import types as T

from .gates import Controls, Gate, phase

DEFAULT_DEPTH = 32  # default unfolding depth; the cut-off mass of the fair-coin loop is 2^-32 ~ 2.3e-10


class TranslationError(Exception):
    pass


class MissingBitArgument(TranslationError):
    def __init__(self, name: str):
        super().__init__(f"bit parameter '{name}' needs a compile-time value (bit_args)")
        self.name = name


class Path:
    """The condition under which a step happens: a list of (record wire, value), outermost first.
    In the reversible reading these are controls (C1 / C0).  Paths behave like tuples of pairs; they are
    shared nodes of a tree, so extending, hashing and comparing a path take constant time."""

    __slots__ = ("parent", "wire", "value", "depth", "_children")

    def __init__(self, parent: Optional["Path"] = None, wire: int = -1, value: int = 0):
        self.parent, self.wire, self.value = parent, wire, value
        self.depth = 0 if parent is None else parent.depth + 1
        self._children: Dict[Tuple[int, int], "Path"] = {}

    def extend(self, wire: int, value: int) -> "Path":
        child = self._children.get((wire, value))
        if child is None:
            child = self._children[(wire, value)] = Path(self, wire, value)
        return child

    def sibling(self) -> "Path":
        """The same path with its last condition negated."""
        return self.parent.extend(self.wire, 1 - self.value)

    def __add__(self, pairs) -> "Path":
        node = self
        for wire, value in pairs:
            node = node.extend(wire, value)
        return node

    def __len__(self) -> int:
        return self.depth

    def __iter__(self):
        pairs, node = [], self
        while node.parent is not None:
            pairs.append((node.wire, node.value))
            node = node.parent
        return iter(reversed(pairs))

    def __getitem__(self, i):
        if i == -1 and self.parent is not None:
            return (self.wire, self.value)
        if i == slice(None, -1) and self.parent is not None:
            return self.parent
        return tuple(self)[i]

    def __repr__(self):
        return f"Path{tuple(self)}"


# ------------------------------------------------------------------ FQC term -> controlled generators
def _bits(t: F.FType) -> int:
    d = F.dim(t)
    if d & (d - 1) or d == 0:
        raise TranslationError(f"{F.show_type(t)} has dimension {d}, not a power of two: no qubit encoding")
    return d.bit_length() - 1


def _dagger(gates: List[Gate]) -> List[Gate]:
    out: List[Gate] = []
    for g in reversed(gates):
        if g.kind == "V":  # V^-1 = V^3 = X o V   (from V^2 = X)
            out += [g, Gate("X", g.targets, g.controls)]
        elif g.kind == "P":
            out.append(phase(-g.turn, g.controls))
        else:
            out.append(g)
    return out


def flatten(u: F.Term, wires: List[int], controls: Controls = frozenset()) -> List[Gate]:
    """Read an FQC term as controlled generators on `wires`, by recursion on its syntax."""
    if isinstance(u, F.Comp):
        return flatten(u.f, wires, controls) + flatten(u.g, wires, controls)
    if isinstance(u, (F.Id, F._Perm)):  # associators, unitors, distributor: same wires
        return []
    if isinstance(u, F.Times):
        n = _bits(u.left.src)
        return flatten(u.left, wires[:n], controls) + flatten(u.right, wires[n:], controls)
    if isinstance(u, F.Plus):  # f + g on A + A = 2 x A  is  C0 f ; C1 g
        if F.dim(u.left.src) != F.dim(u.right.src):
            raise TranslationError(f"direct sum of different dimensions: {F.show_term(u)}")
        sel, rest = wires[0], wires[1:]
        return flatten(u.left, rest, controls | {(sel, 0)}) + flatten(u.right, rest, controls | {(sel, 1)})
    if isinstance(u, F.SwapPlus):
        if F.dim(u.a) != F.dim(u.b):
            raise TranslationError(f"symmetry of a sum of different dimensions: {F.show_term(u)}")
        return [Gate("X", (wires[0],), controls)]
    if isinstance(u, F.SwapTimes):
        na, nb = _bits(u.a), _bits(u.b)
        out = []
        for j in range(nb):  # bubble each wire of B to the front, past A
            for i in range(na + j - 1, j - 1, -1):
                out.append(Gate("SWAP", (wires[i], wires[i + 1]), controls))
        return out
    if isinstance(u, F.V):
        return [Gate("V", (wires[0],), controls)]
    if isinstance(u, F.Phase):
        a, d = u.reduced()
        return [phase(Fraction(a, 2**d), controls)] if d else []
    if isinstance(u, F.Inv):
        return [Gate(g.kind, g.targets, g.controls | controls, g.turn) for g in _dagger(flatten(u.u, wires))]
    raise TranslationError(f"unsupported FQC term {type(u).__name__}: {F.show_term(u)}")


# ------------------------------------------------------------------ IR -> reversible program
@dataclass(frozen=True)
class Q:  # a qubit living on a wire
    wire: int


@dataclass(frozen=True)
class C:  # a classical bit: a constant, or the record held by a measured wire
    const: Optional[int] = None
    wire: Optional[int] = None


# The reversible program as a sequence of steps.  `path` is the condition under which a step happens.
@dataclass(frozen=True)
class New:
    wire: int
    path: Path


@dataclass(frozen=True)
class Apply:
    term: F.Term
    level: int
    label: str
    wires: Tuple[int, ...]
    path: Path


@dataclass(frozen=True)
class Measure:  # from here on the wire is only a control: its value is a classical record
    wire: int
    path: Path


@dataclass(frozen=True)
class Discard:
    wires: Tuple[int, ...]
    path: Path


@dataclass(frozen=True)
class Cut:  # a loop was stopped here: set the flag wire.  Runs with a flag set are not results.
    flag: int
    path: Path
    loop_id: int = 0


@dataclass(frozen=True)
class Record:  # join of a classical result: wire := the bit of whichever branch ran
    wire: int
    sources: Tuple[Tuple["C", Path], ...]
    path: Path


@dataclass(frozen=True)
class Route:  # join of a quantum result: swap the two wires when `when` holds
    a: int
    b: int
    when: Path


@dataclass(frozen=True)
class Live:  # under `path`, the only records still read are those of the path and `wires`
    wires: frozenset
    path: Path


@dataclass
class Loop:
    """One execution of a `while`: how many times its guard was evaluated and where it was stopped."""
    loop_id: int
    evaluations: int = 0
    flag: Optional[int] = None  # the Cut that stopped it


class Unfolding:
    """Decides how far a measured loop is unfolded.  The default is the approximant L_depth: every loop
    is stopped after `depth` guard evaluations."""

    def __init__(self, depth: int = DEFAULT_DEPTH):
        if depth < 1:
            raise ValueError("while-unrolling depth must be >= 1")
        self.depth = depth

    def enter(self, loop: Loop, path: Path) -> bool:
        """Is the loop entered at all?"""
        return True

    def proceed(self, loop: Loop, path: Path) -> bool:
        """After `loop.evaluations` guard evaluations, on the path of outcome 1: run the body again?"""
        return loop.evaluations < self.depth

    def leave(self, loop: Loop) -> None:
        """The loop is complete (all its steps have been produced)."""


@dataclass
class Plan:
    n_wires: int
    inputs: List[int]
    ops: List[object]
    result: object  # tuple tree of Q / C / (); None if every path is cut
    cut_flags: List[int]
    loops: List[Loop] = field(default_factory=list)


@dataclass
class Program:
    n_wires: int
    inputs: List[int]  # wires carrying the qubit parameters; every other wire starts in |0>
    gates: List[Gate]
    result: object  # tuple tree of Q / C / ()
    cut_flags: List[int]  # a run with any of these set was cut off by the while depth
    measured: Dict[int, Tuple[int, Controls]] = field(default_factory=dict)  # wire -> (gate index, path)

    def leaves(self, kind):
        out = []

        def walk(v):
            if isinstance(v, kind):
                out.append(v)
            elif isinstance(v, tuple):
                for x in v:
                    walk(x)

        walk(self.result)
        return out


class _Translator:
    """Walks the IR and produces the steps in execution order.  `sink`, if given, receives every step as
    soon as it is produced; with `liveness` the translator also says which records are still needed."""

    def __init__(self, unfolding: Unfolding, sink=None, liveness: bool = False):
        self.n = 0
        self.ops: List[object] = []
        self.cuts: List[int] = []
        self.loops: List[Loop] = []  # in order of completion
        self.unfolding, self.sink, self.liveness = unfolding, sink, liveness
        self.root = Path()
        self.cond: Dict[int, int] = {}  # the current path as a map
        self._resume: Dict[int, tuple] = {}  # id(marker) -> (marker, loop node, residual name, Loop)
        self._running: Dict[int, tuple] = {}  # id(residual While) -> (node, Loop)
        self._fv: Dict[int, tuple] = {}

    def wire(self) -> int:
        self.n += 1
        return self.n - 1

    def emit(self, op) -> None:
        self.ops.append(op)
        if self.sink is not None:
            self.sink(op)

    def cut(self, path: Path, loop_id: int) -> int:
        flag = self.wire()
        self.cuts.append(flag)
        self.emit(Cut(flag, path, loop_id))
        return flag

    # ---------------------------------------------------------------- liveness
    def fv(self, t) -> frozenset:
        """Free variables of t.  A loop that is being unfolded still needs everything its body mentions."""
        chain = []
        while isinstance(t, N.Let) and id(t) not in self._fv:
            chain.append(t)
            t = t.body
        hit = self._fv.get(id(t))
        if hit is not None:
            out = hit[1]
        else:
            if id(t) in self._resume:
                _, w, y, _ = self._resume[id(t)]
                out = self.fv(w) | {y}
            elif isinstance(t, N.Case):
                out = frozenset(N.value_vars(t.scrut)) | (self.fv(t.zero) - {t.zero_var}) | (self.fv(t.one) - {t.one_var})
            elif isinstance(t, N.For):
                out = frozenset(N.value_vars(t.init)) | (self.fv(t.body) - {t.var})
            elif isinstance(t, N.While):
                out = frozenset(N.value_vars(t.init)) | (self.fv(t.predicate) - {t.var}) | (self.fv(t.cont) - {t.cont_var}) | (self.fv(t.exit) - {t.exit_var})
            else:
                out = frozenset(N.free_vars(t))
            self._fv[id(t)] = (t, out)
        for let in reversed(chain):
            out = self.fv(let.rhs) | (out - frozenset(N.pat_vars(let.pat)))
            self._fv[id(let)] = (let, out)
        return out

    def keep(self, names, env, path: Path) -> None:
        wires = set()
        for name in names:
            _records(env.get(name), wires)
        self.emit(Live(frozenset(wires), path))

    # ---------------------------------------------------------------- values
    def value(self, v, env):
        if isinstance(v, N.IVar):
            return env[v.name]
        if isinstance(v, N.IUnit):
            return ()
        if isinstance(v, N.IBit):
            return C(const=v.value)
        return (self.value(v.left, env), self.value(v.right, env))

    def bind(self, pat, val, env):
        if isinstance(pat, N.PVar):
            env[pat.name] = val
        elif isinstance(pat, N.PPair):
            self.bind(pat.left, val[0], env)
            self.bind(pat.right, val[1], env)

    # ---------------------------------------------------------------- terms
    def run(self, t, env, path: Path, live: frozenset = frozenset()):
        """Returns the value of t, or None if every path through t is cut off.  Names are unique (SSA),
        so one environment serves the whole program.  `live`: the variables read after t."""
        while isinstance(t, N.Let):
            after = (self.fv(t.body) - frozenset(N.pat_vars(t.pat))) | live if self.liveness else live
            val = self.run(t.rhs, env, path, after)
            if val is None:
                return None
            self.bind(t.pat, val, env)
            if self.liveness and isinstance(t.rhs, (N.Case, N.For, N.While, N.Let)):
                self.keep(self.fv(t.body) | live, env, path)
            t = t.body
        if isinstance(t, N.Return):
            return self.value(t.value, env)
        if isinstance(t, N.New):
            w = self.wire()
            self.emit(New(w, path))
            return Q(w)
        if isinstance(t, N.Unitary):
            wires = [q.wire for q in _qubits(self.value(t.arg, env))]
            self.emit(Apply(t.fqc, t.level, t.label or F.show_term(t.fqc), tuple(wires), path))
            return _shape(t.fqc.tgt, list(wires))
        if isinstance(t, N.Measure):
            q = self.value(t.arg, env)
            self.emit(Measure(q.wire, path))
            return C(wire=q.wire)
        if isinstance(t, N.Discard):
            self.emit(Discard(tuple(q.wire for q in _qubits(self.value(t.arg, env))), path))
            return ()
        if isinstance(t, N.Bottom):
            if id(t) in self._resume:
                return self.resume(t, env, path, live)
            self.cut(path, t.loop_id)
            return None
        if isinstance(t, N.For):
            return self.run(passes.expand_for(t), env, path, live)
        if isinstance(t, N.While):
            return self.loop(t, env, path, live)
        if isinstance(t, N.Case):
            s = self.value(t.scrut, env)
            bit = s.const if s.const is not None else self.cond.get(s.wire)
            if bit is not None:  # a constant, or a record this path already fixes: nothing to control
                branch, var = (t.one, t.one_var) if bit else (t.zero, t.zero_var)
                env[var] = ()
                return self.run(branch, env, path, live)
            p0, p1 = path.extend(s.wire, 0), path.extend(s.wire, 1)
            env[t.zero_var] = env[t.one_var] = ()
            self.cond[s.wire] = 0
            v0 = self.run(t.zero, env, p0, live)
            self.cond[s.wire] = 1
            v1 = self.run(t.one, env, p1, live)
            del self.cond[s.wire]
            if v0 is None or v1 is None:
                return v0 if v1 is None else v1
            return self.join(v0, v1, path, p0, p1)
        raise TranslationError(f"unexpected IR node: {type(t).__name__}")

    # ---------------------------------------------------------------- loops
    def loop(self, w: N.While, env, path: Path, live: frozenset):
        """A `while`, one guard evaluation at a time."""
        entry = self._running.get(id(w))
        loop = entry[1] if entry else Loop(w.loop_id)
        try:
            if entry is None and not self.unfolding.enter(loop, path):
                loop.flag = self.cut(path, w.loop_id)
                return None
            loop.evaluations += 1

            def after_guard(y: str) -> N.Term:
                marker = N.Bottom("continue", w.loop_id)
                self._resume[id(marker)] = (marker, w, y, loop)
                return marker

            return self.run(passes.while_stage(w, w.init, after_guard), env, path, live)
        finally:
            if entry is None:
                self.loops.append(loop)
                self.unfolding.leave(loop)

    def resume(self, marker, env, path: Path, live: frozenset):
        """The outcome-1 branch of a guard evaluation: the body and the next evaluation, or the cut."""
        _, w, y, loop = self._resume[id(marker)]
        if not self.unfolding.proceed(loop, path):
            loop.flag = self.cut(path, w.loop_id)
            return None

        def next_evaluation(carried: N.IValue) -> N.Term:
            again = passes.with_init(w, carried)
            self._running[id(again)] = (again, loop)
            return again

        return self.run(passes.while_continue(w, y, next_evaluation), env, path, live)

    # ---------------------------------------------------------------- joins
    def join(self, v0, v1, path, p0, p1):
        # 1. classical results first: copy records before any wire is moved
        def bits(a, b):
            if isinstance(a, tuple):
                return tuple(bits(x, y) for x, y in zip(a, b))
            if not isinstance(a, C) or a == b:
                return a
            r = self.wire()
            self.emit(Record(r, ((a, p0), (b, p1)), path))
            return C(wire=r)

        out = bits(v0, v1)
        # 2. quantum results: move branch 1's qubits onto the wires branch 0 uses
        want = [q.wire for q in _qubits(v0)]
        have = [q.wire for q in _qubits(v1)]
        for i, w in enumerate(want):
            if have[i] != w:
                self.emit(Route(w, have[i], p1))
                have = [have[i] if h == w else h for h in have]
                have[i] = w
        return out


def _records(v, out: set) -> None:
    if isinstance(v, C):
        if v.wire is not None:
            out.add(v.wire)
    elif isinstance(v, tuple):
        for x in v:
            _records(x, out)


def _qubits(v) -> List[Q]:
    if isinstance(v, Q):
        return [v]
    if isinstance(v, tuple):
        return [q for x in v for q in _qubits(x)]
    return []


def _shape(t: F.FType, wires: List[int]):
    """A value of quantum-only type t over the given wires."""
    if isinstance(t, F.Tensor):
        n = len(F.qubit_shape(t.left))
        return (_shape(t.left, wires[:n]), _shape(t.right, wires[n:]))
    if isinstance(t, F.One):
        return ()
    return Q(wires[0])


@deep_recursion
def unfold(ir: N.IRProgram, unfolding: Unfolding, bit_args=None, entry: Optional[str] = None, start=None) -> Plan:
    """The reversible form of the entry procedure as a sequence of steps.

    `start`, if given, is called with the wires of the qubit parameters and the empty path before the first step and returns a
    function that receives every step as it is produced; this is how the engine executes a program while it
    is being unfolded.  The result of the Plan is None if every path is cut."""
    proc = ir.entry_proc() if entry is None else next(p for p in ir.procs if p.name == entry)
    tr = _Translator(unfolding, liveness=start is not None)
    args = bit_args or {}

    def param(name, ty, val):
        if isinstance(ty, T.QubitTy):
            return Q(tr.wire())
        if isinstance(ty, T.UnitTy):
            return ()
        if isinstance(ty, T.BitTy):
            if val is None:
                raise MissingBitArgument(name)
            return C(const=int(val))
        if isinstance(ty, T.ProdTy):
            l, r = val if val is not None else (None, None)
            return (param(name + ".0", ty.left, l), param(name + ".1", ty.right, r))
        raise TranslationError(f"unsupported parameter type {ty}")

    env = {name: param(name, ty, args.get(name)) for name, ty in proc.params}
    inputs = list(range(tr.n))
    if start is not None:
        tr.sink = start(inputs, tr.root)
    result = tr.run(proc.body, env, tr.root)
    return Plan(tr.n, inputs, tr.ops, result, tr.cuts, tr.loops)


def plan(ir: N.IRProgram, depth: int = DEFAULT_DEPTH, bit_args=None, entry: Optional[str] = None) -> Plan:
    """The approximant L_depth of the entry procedure (nothing is flattened to generators)."""
    p = unfold(ir, Unfolding(depth), bit_args, entry)
    if p.result is None:
        raise TranslationError("the entry procedure always reaches the unrolling cut-off (L_m = 0 for this depth)")
    return p


@deep_recursion
def translate(ir: N.IRProgram, depth: int = DEFAULT_DEPTH, bit_args=None) -> Program:
    """plan(), with every unitary read as controlled FQC generators."""
    p = plan(ir, depth, bit_args)
    gates: List[Gate] = []
    measured: Dict[int, Tuple[int, Controls]] = {}
    for op in p.ops:
        if isinstance(op, Apply):
            gates += flatten(op.term, list(op.wires), frozenset(op.path))
        elif isinstance(op, Measure):
            measured[op.wire] = (len(gates), frozenset(op.path))
        elif isinstance(op, Cut):
            gates.append(Gate("X", (op.flag,), frozenset(op.path)))
        elif isinstance(op, Record):
            for src, when in op.sources:
                if src.const == 1:
                    gates.append(Gate("X", (op.wire,), frozenset(when)))
                elif src.wire is not None:
                    gates.append(Gate("X", (op.wire,), frozenset(when) | {(src.wire, 1)}))
            measured[op.wire] = (len(gates), frozenset(op.path))
        elif isinstance(op, Route):
            gates.append(Gate("SWAP", (op.a, op.b), frozenset(op.when)))
            measured.pop(op.a, None)  # neither wire is a plain record any more
            measured.pop(op.b, None)
    return Program(p.n_wires, p.inputs, gates, p.result, p.cut_flags, measured)
