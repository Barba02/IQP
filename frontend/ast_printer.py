"""Readable dump of the dataclass AST (spans omitted)."""
from __future__ import annotations

import dataclasses

from . import ast_nodes as A


def dump(node, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(node, list):
        return "\n".join(dump(x, indent) for x in node)
    if isinstance(node, (str, int, float, bool)) or node is None:
        return pad + repr(node)
    if dataclasses.is_dataclass(node):
        fields = [f for f in dataclasses.fields(node) if f.name != "span"]
        simple = all(not (dataclasses.is_dataclass(getattr(node, f.name)) or isinstance(getattr(node, f.name), (list, tuple))) for f in fields)
        name = type(node).__name__
        if simple:
            return pad + name + "(" + ", ".join(f"{f.name}={getattr(node, f.name)!r}" for f in fields) + ")"
        lines = [pad + name]
        for f in fields:
            v = getattr(node, f.name)
            if isinstance(v, (list, tuple)):
                lines.append(pad + f"  .{f.name}:")
                lines += [dump(x, indent + 2) for x in v]
            elif dataclasses.is_dataclass(v):
                lines.append(pad + f"  .{f.name}:")
                lines.append(dump(v, indent + 2))
            else:
                lines.append(pad + f"  .{f.name} = {v!r}")
        return "\n".join(lines)
    return pad + repr(node)
