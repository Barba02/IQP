"""Public entry point of the frontend: source text -> AST (raises SyntaxDiagnostic)."""
from __future__ import annotations

from antlr4 import CommonTokenStream, InputStream
from antlr4.error.ErrorListener import ErrorListener

from .generated.IsaLexer import IsaLexer
from .generated.IsaParser import IsaParser
from .ast_builder import AstBuilder
from . import ast_nodes as A


class SyntaxDiagnostic(Exception):
    def __init__(self, line: int, col: int, msg: str):
        super().__init__(f"{line}:{col}: syntax error: {msg}")
        self.line, self.col, self.msg = line, col, msg


class _Raise(ErrorListener):
    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        raise SyntaxDiagnostic(line, column + 1, msg)


def parse(source: str) -> A.Program:
    lexer = IsaLexer(InputStream(source))
    lexer.removeErrorListeners()
    lexer.addErrorListener(_Raise())
    parser = IsaParser(CommonTokenStream(lexer))
    parser.removeErrorListeners()
    parser.addErrorListener(_Raise())
    tree = parser.program()
    return AstBuilder().visit(tree)


def parse_file(path: str) -> A.Program:
    with open(path, encoding="utf-8") as f:
        return parse(f.read())
