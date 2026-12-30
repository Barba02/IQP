"""Semantic analysis: well-typed programs are accepted, formal-rule violations are rejected with a code."""
import pytest

from semantic.analyzer import analyze
from frontend.parser import parse
from tests.helpers import error_codes, ex
from frontend.parser import parse_file
import glob, os


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(os.path.dirname(ex("x")), "*.isa"))))
def test_all_examples_are_accepted(path):
    info = analyze(parse_file(path))
    assert info.entry


NEGATIVE = {
    "undefined variable": ("proc f() -> unit { return y; }", {"undefined"}),
    "qubit never consumed": ("proc f() -> unit { q := new(); return (); }", {"linearity"}),
    "qubit used twice": ("proc f() -> bit { q := new(); a := measure(q); b := measure(q); return a; }", {"linearity"}),
    "qubit dropped by discarding twice": ("proc f() -> unit { q := new(); discard(q); discard(q); return (); }", {"linearity"}),
    "bit used as qubit": ("proc f(b : bit) -> bit { c := measure(b); return c; }", {"type"}),
    "qubit used as condition": ("proc f(q : qubit) -> qubit { if q then { skip; } else { skip; } return q; }", {"type", "linearity"}),
    "wrong gate arity": ("proc f(q : qubit) -> qubit { q := apply[CX](q); return q; }", {"type", "fqc"}),
    "unknown gate": ("proc f(q : qubit) -> qubit { q := apply[FOO](q); return q; }", {"fqc"}),
    "return type mismatch": ("proc f(q : qubit) -> bit { return q; }", {"return", "type"}),
    "branch type mismatch": ("proc f(b : bit, x : bit) -> bit { if b then { x := (); } else { skip; } return x; }", {"branch-type", "type", "linearity", "branch-linearity"}),
    "branch consumes differently": ("proc f(b : bit, q : qubit) -> unit { if b then { discard(q); } else { skip; } return (); }", {"branch-linearity", "linearity"}),
    "duplicate procedure": ("proc f() -> unit { return (); } proc f() -> unit { return (); }", {"duplicate"}),
    "unsupported call": ("proc f() -> unit { x := g(); return (); }", {"unsupported", "undefined"}),
    "unsupported register": ("proc f(r : qubit[2]) -> unit { return (); }", {"unsupported"}),
    "unsupported sum": ("proc f(x : bit + bit) -> unit { return (); }", {"unsupported"}),
    "loop captures outer qubit (R3)": (
        "proc f(c : qubit) -> qubit { r := while p := { q := new(); return q; } { measure (p, c); continue y => { q := new(); return q; } exit y => { return y; } }; return r; }",
        {"R3", "R1", "linearity", "type"},
    ),
    "loop guard not a qubit": (
        "proc f() -> unit { r := while p := 0 { measure (p, ()); continue y => { return 0; } exit y => { return (); } }; return r; }",
        {"loop-guard", "type"},
    ),
    "assign outer classical var in loop (R4)": (
        "proc f(b : bit) -> unit { r := while p := { q := new(); return q; } { measure (p, ()); continue y => { b := 1; q := new(); return q; } exit y => { return (); } }; return r; }",
        {"R4"},
    ),
    "continue branch breaks carried type (R1)": (
        "proc f() -> unit { r := while p := { q := new(); return q; } { measure (p, ()); continue y => { return 0; } exit y => { return (); } }; return r; }",
        {"R1"},
    ),
}


@pytest.mark.parametrize("name", sorted(NEGATIVE))
def test_rejected(name):
    src, allowed = NEGATIVE[name]
    codes = error_codes(src)
    assert codes, f"{name}: should have been rejected"
    assert codes & allowed, f"{name}: got {codes}, expected one of {allowed}"


def test_diagnostics_carry_positions():
    from semantic.analyzer import SemanticError
    with pytest.raises(SemanticError) as e:
        analyze(parse("proc f() -> unit {\n  q := new();\n  return ();\n}"))
    assert e.value.diagnostics[0].span is not None


def test_measuring_a_measured_variable_warns():
    info = analyze(parse("proc f(q : qubit) -> bit { q := measure(q); return q; }"))
    assert any("measure" in str(w) for w in info.warnings)


def test_if_joins_only_assigned_variables():
    info = analyze(parse_file(ex("dephase")))
    joins = list(info.joins.values())
    assert [[j.name for j in js] for js in joins] == [["q"]]
