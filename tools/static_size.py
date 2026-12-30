"""Lets the isa.py driver load size-parameterised programs  proc f[n](...)  with  --arg n=4.

The only seam used is the driver's `parse_file`: for a file that declares a size parameter it returns
the expanded, ordinary AST; every other file goes through the original parser untouched.
"""
from __future__ import annotations

import argparse
import re
import sys

from frontend.static_parser import parse_static
from semantic.static_elab import expand

_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_SIZED_PROC = re.compile(r"\bproc\s+[A-Za-z_]\w*\s*\[")


def _sizes(argv) -> dict:
    ap = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    ap.add_argument("--arg", action="append", default=[])
    sizes = {}
    for item in ap.parse_known_args(argv)[0].arg:
        name, _, value = item.partition("=")
        if re.fullmatch(r"-?\d+", value):
            sizes[name] = int(value)
    return sizes


def run(cli, argv=None) -> int:
    """Run `cli.main` (the isa.py module) with support for size parameters."""
    argv = sys.argv[1:] if argv is None else list(argv)
    original = cli.parse_file

    def parse_file(path):
        with open(path, encoding="utf-8") as f:
            source = f.read()
        if not _SIZED_PROC.search(_COMMENT.sub(" ", source)):
            return original(path)
        return expand(parse_static(source), _sizes(argv))

    cli.parse_file = parse_file
    try:
        return cli.main(argv)
    finally:
        cli.parse_file = original
