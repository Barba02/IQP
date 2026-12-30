"""ANTLR frontend: grammar, AST construction, syntax diagnostics."""
import pytest

from frontend import ast_nodes as A
from frontend.ast_printer import dump
from frontend.parser import SyntaxDiagnostic, parse, parse_file
from tests.helpers import ex


def test_parse_dephase_ast_shape():
    p = parse_file(ex("dephase"))
    assert [pr.name for pr in p.procs] == ["dephase"]
    proc = p.procs[0]
    assert isinstance(proc.params[0].type, A.QubitT)
    kinds = [type(s).__name__ for s in proc.body.stmts]
    assert kinds == ["LetStmt", "LetStmt", "LetStmt", "IfStmt", "ReturnStmt"]


def test_ast_is_independent_of_parse_tree():
    p = parse_file(ex("bell"))
    text = dump(p)
    assert "antlr" not in text.lower() and "Context" not in text


def test_while_node_fields():
    p = parse_file(ex("fair_coin_while"))
    w = p.procs[0].body.stmts[0].term
    assert isinstance(w, A.WhileTerm)
    assert w.var == "p"


def test_for_node():
    p = parse_file(ex("for_hadamard"))
    f = p.procs[0].body.stmts[0].term
    assert isinstance(f, A.ForTerm) and f.count == 3


def test_fqc_expression_precedence():
    p = parse("proc f(a : qubit, b : qubit) -> qubit * qubit { (a, b) := apply[CX @ (H * id[qubit])]((a, b)); return (a, b); }")
    ap = p.procs[0].body.stmts[0].term
    assert isinstance(ap.gate, A.FComp)
    assert isinstance(ap.gate.right, A.FTimes)


def test_syntax_error_has_position():
    with pytest.raises(SyntaxDiagnostic) as e:
        parse("proc f() -> unit { return ( ; }")
    assert "1:" in str(e.value)


def test_missing_semicolon_rejected():
    with pytest.raises(SyntaxDiagnostic):
        parse("proc f() -> unit { skip return (); }")


def test_unsupported_forms_still_parse():
    parse("proc f(r : qubit[3]) -> unit { return (); }")
    parse("proc f(x : bit + bit) -> unit { return (); }")
    parse("proc f() -> unit { x := g(); return (); }")


def test_parenthesised_types_parse():
    p = parse("proc f(x : (qubit * qubit) * qubit) -> (qubit * qubit) * qubit { return x; }")
    assert isinstance(p.procs[0].params[0].type, A.ProdT)
