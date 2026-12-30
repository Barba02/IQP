"""Extra AST nodes of size-parameterised programs.  semantic/static_elab.py removes all of them."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from . import ast_nodes as A


@dataclass
class SizedProc(A.Proc):
    static: Optional[str] = None  # the n of  proc f[n]


@dataclass
class BitRegT:  # bit[n], allowed as (part of) a return type
    n: Any
    span: Optional[A.Span] = A._span()


@dataclass
class CName:  # size parameter or loop index
    name: str
    span: Optional[A.Span] = A._span()


@dataclass
class CBin:
    op: str  # + - * /
    left: Any  # int | CName | CBin
    right: Any
    span: Optional[A.Span] = A._span()


@dataclass
class IndexV:  # q[i] as a value
    name: str
    index: Any
    span: Optional[A.Span] = A._span()


@dataclass
class PIndex:  # q[i] as a pattern
    name: str
    index: Any
    span: Optional[A.Span] = A._span()


@dataclass
class RangeStmt:  # for var in lo..hi { body }
    var: str
    lo: Any
    hi: Any
    body: A.Block
    span: Optional[A.Span] = A._span()
