"""Abstract syntax tree (plain dataclasses, independent of ANTLR).

Mirrors the paper's abstract syntax (§7.1, §14.1, §15.2):

    v ::= x | () | 0 | 1 | (v,v) | inl v | inr v
    t ::= return v | let x = t in t | new() | apply[U](v) | measure(v) | discard(v)
        | case v of ... | for[N] x := t { t } | while x := t { guard; continue; exit }

Nodes marked UNSUPPORTED are parsed but rejected by the semantic analyser
(design decision D6) so that unsupported constructs are reported with a
source position rather than silently dropped.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple, Union


@dataclass(frozen=True)
class Span:
    line: int
    col: int

    def __str__(self):
        return f"{self.line}:{self.col}"


def _span():
    return field(default=None, compare=False, repr=False, kw_only=True)


# ------------------------------------------------------------------ types
@dataclass(frozen=True)
class UnitT:
    span: Optional[Span] = _span()


@dataclass(frozen=True)
class QubitT:
    span: Optional[Span] = _span()


@dataclass(frozen=True)
class BitT:
    span: Optional[Span] = _span()


@dataclass(frozen=True)
class ProdT:
    left: "TypeExpr"
    right: "TypeExpr"
    span: Optional[Span] = _span()


@dataclass(frozen=True)
class SumT:  # UNSUPPORTED (v1)
    left: "TypeExpr"
    right: "TypeExpr"
    span: Optional[Span] = _span()


@dataclass(frozen=True)
class FinT:  # UNSUPPORTED (v1)
    n: int
    span: Optional[Span] = _span()


@dataclass(frozen=True)
class RegT:  # UNSUPPORTED (v1)
    n: int
    span: Optional[Span] = _span()


TypeExpr = Union[UnitT, QubitT, BitT, ProdT, SumT, FinT, RegT]


# ----------------------------------------------------------------- values
@dataclass
class Var:
    name: str
    span: Optional[Span] = _span()


@dataclass
class UnitV:
    span: Optional[Span] = _span()


@dataclass
class BitLit:
    value: int  # validated by the analyser: 0 or 1
    span: Optional[Span] = _span()


@dataclass
class PairV:
    left: "Value"
    right: "Value"
    span: Optional[Span] = _span()


@dataclass
class InlV:  # UNSUPPORTED (v1)
    value: "Value"
    span: Optional[Span] = _span()


@dataclass
class InrV:  # UNSUPPORTED (v1)
    value: "Value"
    span: Optional[Span] = _span()


Value = Union[Var, UnitV, BitLit, PairV, InlV, InrV]


# --------------------------------------------------------------- patterns
@dataclass
class PVar:
    name: str
    span: Optional[Span] = _span()


@dataclass
class PUnit:
    span: Optional[Span] = _span()


@dataclass
class PPair:
    left: "Pattern"
    right: "Pattern"
    span: Optional[Span] = _span()


Pattern = Union[PVar, PUnit, PPair]


# ------------------------------------------------------- FQC term syntax
@dataclass
class FQubit:
    span: Optional[Span] = _span()


@dataclass
class FNum:  # 0 or 1 in type position
    value: int
    span: Optional[Span] = _span()


@dataclass
class FSumT:
    left: "FType"
    right: "FType"
    span: Optional[Span] = _span()


@dataclass
class FTensorT:
    left: "FType"
    right: "FType"
    span: Optional[Span] = _span()


FType = Union[FQubit, FNum, FSumT, FTensorT]


@dataclass
class FName:
    name: str
    span: Optional[Span] = _span()


@dataclass
class FStruct:
    name: str
    types: List[FType]
    span: Optional[Span] = _span()


@dataclass
class FApp:
    name: str
    args: List[Union["FqcExpr", int]]
    span: Optional[Span] = _span()


@dataclass
class FComp:  # left @ right  =  left o right  (right applied first)
    left: "FqcExpr"
    right: "FqcExpr"
    span: Optional[Span] = _span()


@dataclass
class FPlus:
    left: "FqcExpr"
    right: "FqcExpr"
    span: Optional[Span] = _span()


@dataclass
class FTimes:
    left: "FqcExpr"
    right: "FqcExpr"
    span: Optional[Span] = _span()


FqcExpr = Union[FName, FStruct, FApp, FComp, FPlus, FTimes]


# ------------------------------------------------------------------ terms
@dataclass
class ValueTerm:
    value: Value
    span: Optional[Span] = _span()


@dataclass
class BlockTerm:
    block: "Block"
    span: Optional[Span] = _span()


@dataclass
class NewTerm:
    span: Optional[Span] = _span()


@dataclass
class ApplyTerm:
    gate: FqcExpr
    arg: Value
    span: Optional[Span] = _span()


@dataclass
class MeasureTerm:
    arg: Value
    span: Optional[Span] = _span()


@dataclass
class ForTerm:
    count: int
    var: str
    init: "Term"
    body: "Block"
    span: Optional[Span] = _span()


@dataclass
class WhileTerm:
    var: str
    init: "Term"
    predicate: "Term"
    cont_var: str
    cont_body: "Block"
    exit_var: str
    exit_body: "Block"
    span: Optional[Span] = _span()


@dataclass
class CallTerm:  # UNSUPPORTED (v1)
    name: str
    args: List[Value]
    span: Optional[Span] = _span()


Term = Union[ValueTerm, BlockTerm, NewTerm, ApplyTerm, MeasureTerm, ForTerm, WhileTerm, CallTerm]


# ------------------------------------------------------------- statements
@dataclass
class LetStmt:
    pattern: Pattern
    term: Term
    span: Optional[Span] = _span()


@dataclass
class IfStmt:
    cond: Value
    then_block: "Block"
    else_block: "Block"
    span: Optional[Span] = _span()


@dataclass
class DiscardStmt:
    arg: Value
    span: Optional[Span] = _span()


@dataclass
class SkipStmt:
    span: Optional[Span] = _span()


@dataclass
class ReturnStmt:
    value: Value
    span: Optional[Span] = _span()


Stmt = Union[LetStmt, IfStmt, DiscardStmt, SkipStmt, ReturnStmt]


@dataclass
class Block:
    stmts: List[Stmt]
    span: Optional[Span] = _span()


@dataclass
class Param:
    name: str
    type: TypeExpr
    span: Optional[Span] = _span()


@dataclass
class Proc:
    name: str
    params: List[Param]
    ret_type: TypeExpr
    body: Block
    span: Optional[Span] = _span()


@dataclass
class Program:
    procs: List[Proc]
    span: Optional[Span] = _span()
    easter_eggs: List[str] = field(default_factory=list, compare=False, repr=False, kw_only=True)
