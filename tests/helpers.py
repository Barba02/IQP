import os

import numpy as np

from frontend.parser import parse, parse_file
from ir.builder import build_ir
from semantic.analyzer import SemanticError, analyze

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(ROOT, "examples")


def ex(name):
    return os.path.join(EX, name + ".isa")


def load_ir(name):
    p = parse_file(ex(name))
    return build_ir(p, analyze(p))


def ir_from_source(src):
    p = parse(src)
    return build_ir(p, analyze(p))


def error_codes(src):
    try:
        analyze(parse(src))
    except SemanticError as e:
        return {d.code for d in e.diagnostics if d.severity == "error"}
    return set()


def rand_ket(n, seed=7):
    rng = np.random.default_rng(seed)
    v = rng.normal(size=2**n) + 1j * rng.normal(size=2**n)
    return v / np.linalg.norm(v)
