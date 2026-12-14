"""Named FQC terms available to `apply[...]` (design decision D4).

The paper names only generators and combinators (§8) and uses H, X, Z in its
examples (§10, §21).  Every name here is *defined* as an FQC term from the
generators V, zeta and the structural combinators, so each `apply[G]` is a
phase-sensitive FQC region (§25.1 item 3), not an opaque matrix.
"""
from . import terms as t

PRELUDE = {
    "X": t.X,
    "Y": t.Y,
    "Z": t.Z,
    "H": t.H,
    "S": t.S,
    "Sdg": t.Sdg,
    "T": t.T,
    "Tdg": t.Tdg,
    "V": t.Vterm,
    "Vdg": t.Vdg,
    "CX": t.CX,
    "CY": t.CY,
    "CZ": t.CZ,
    "CH": t.CH,
    "SWAP": t.SWAP,
    "CCX": t.CCX,
}


def lookup(name):
    f = PRELUDE.get(name)
    return None if f is None else f()
