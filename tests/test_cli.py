import os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(*args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "isa.py"), *args], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)


def test_check_ok():
    r = run("check", "examples/bell.isa")
    assert r.returncode == 0 and "ok" in r.stdout


def test_check_reports_position(tmp_path):
    f = tmp_path / "bad.isa"
    f.write_text("proc f() -> unit {\n  q := new();\n  return ();\n}\n", encoding="utf-8")
    r = run("check", str(f))
    assert r.returncode == 2
    assert "linearity" in r.stderr


def test_compile_writes_file(tmp_path):
    out = tmp_path / "x.qasm"
    r = run("compile", "examples/teleport.isa", "-o", str(out))
    assert r.returncode == 0 and out.read_text(encoding="utf-8").startswith("OPENQASM 2.0;")


def test_simulate_reports_equivalence():
    r = run("simulate", "examples/fair_coin_while.isa", "--depth", "3", "--shots", "5000")
    assert r.returncode == 0 and "equivalent: True" in r.stdout


def test_run_prints_loop_report():
    r = run("run", "examples/fair_coin_while.isa")
    assert "converged=True" in r.stdout


def test_numeric_region_is_noted_and_exact_only_refuses(tmp_path):
    f = tmp_path / "cv.isa"
    # controlled-V behind an unevenly split direct sum: a plain ctrl(V) is exact, this spelling is not
    u = ("inv(dist[1,1,qubit]) @ inv(unit_times[qubit] + unit_times[qubit]) @ inv(assoc_plus[1,1,qubit]) @ "
         "(id[1] + (id[1] + V)) @ assoc_plus[1,1,qubit] @ (unit_times[qubit] + unit_times[qubit]) @ dist[1,1,qubit]")
    f.write_text("proc f(a : qubit, b : qubit) -> qubit * qubit { (a, b) := apply[" + u + "]((a, b)); return (a, b); }\n", encoding="utf-8")
    r = run("compile", str(f))
    assert r.returncode == 0 and "lowered numerically" in r.stderr and "NOTE" in r.stdout
    r = run("compile", str(f), "--exact-only")
    assert r.returncode == 3 and "compile error" in r.stderr
