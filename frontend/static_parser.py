"""Parser for size-parameterised programs: grammar/IsaStatic.g4 -> AST with static nodes."""
from __future__ import annotations

from antlr4 import CommonTokenStream, InputStream

from . import ast_nodes as A
from . import static_nodes as S
from .ast_builder import AstBuilder
from .generated_static.IsaStaticLexer import IsaStaticLexer
from .generated_static.IsaStaticParser import IsaStaticParser
from .parser import _Raise


def _sp(ctx) -> A.Span:
    return A.Span(ctx.start.line, ctx.start.column + 1)


class StaticBuilder(AstBuilder):
    """The ordinary AST builder plus the forms that IsaStatic.g4 adds or changes."""

    def visitProc(self, ctx):
        ids = [i.getText() for i in ctx.ID()]
        params = [self.visit(p) for p in ctx.param()]
        return S.SizedProc(ids[0], params, self.visit(ctx.type_()), self.visit(ctx.block()), span=_sp(ctx),
                           static=ids[1] if len(ids) > 1 else None)

    def visitRegType(self, ctx):
        return A.RegT(self.visit(ctx.cexpr()), span=_sp(ctx))

    def visitBitRegType(self, ctx):
        return S.BitRegT(self.visit(ctx.cexpr()), span=_sp(ctx))

    def visitRangeStmt(self, ctx):
        return S.RangeStmt(ctx.ID().getText(), self.visit(ctx.cexpr(0)), self.visit(ctx.cexpr(1)),
                           self.visit(ctx.block()), span=_sp(ctx))

    def visitIndexPattern(self, ctx):
        return S.PIndex(ctx.ID().getText(), self.visit(ctx.cexpr()), span=_sp(ctx))

    def visitIndexValue(self, ctx):
        return S.IndexV(ctx.ID().getText(), self.visit(ctx.cexpr()), span=_sp(ctx))

    def visitFqcNum(self, ctx):
        args = [self.visit(ctx.cexpr(0)), self.visit(ctx.cexpr(1))]
        return A.FApp(ctx.ID().getText(), args, span=_sp(ctx))

    def visitCInt(self, ctx):
        return int(ctx.INT().getText())

    def visitCName(self, ctx):
        return S.CName(ctx.ID().getText(), span=_sp(ctx))

    def visitCParen(self, ctx):
        return self.visit(ctx.cexpr())

    def _cbin(self, ctx):
        return S.CBin(ctx.op.text, self.visit(ctx.cexpr(0)), self.visit(ctx.cexpr(1)), span=_sp(ctx))

    visitCMul = visitCAdd = _cbin


def parse_static(source: str) -> A.Program:
    lexer = IsaStaticLexer(InputStream(source))
    lexer.removeErrorListeners()
    lexer.addErrorListener(_Raise())
    parser = IsaStaticParser(CommonTokenStream(lexer))
    parser.removeErrorListeners()
    parser.addErrorListener(_Raise())
    tree = parser.program()
    return StaticBuilder().visit(tree)
