"""Exact decision procedures for equality of FQC terms (no floating point).

The model is sound and, by the paper's results, complete in the following sense:

  same_term      R_k(a) = R_k(b).  For k = 2 this is exactly provable equality in Pi_2 (Theorem 2); for k >= 3
                 it is the relation the paper's extended theory axiomatises (Theorem 20), not provable equality
                 from (1)-(3) alone.
  same_channel   R_k(a) = lambda R_k(b): a and b denote the same process on density matrices (the relation of
                 Theorem 5 on unitary terms: equality up to global phase).

These DECIDE equality; they do not produce an equational proof.

  same_with_clean_ancillas is a separate, circuit-level notion that is not taken from the paper: the last
                 wires start in |0> and must be returned to |0>.
"""
from __future__ import annotations

from . import exact as E
from . import terms as F
from .ring import m_equal


def _matrices(a: F.Term, b: F.Term):
    k = max(3, F.required_level(a), F.required_level(b))
    return E.lift(a.matrix(k), k), E.lift(b.matrix(k), k)


def same_term(a: F.Term, b: F.Term) -> bool:
    x, y = _matrices(a, b)
    return m_equal(x, y)


def same_channel(a: F.Term, b: F.Term) -> bool:
    x, y = _matrices(a, b)
    return E.equal_up_to_phase(x, y)


def same_with_clean_ancillas(a: F.Term, b: F.Term, ancillas: int) -> bool:
    """a, b act on n qubits of which the last `ancillas` start and must end in |0>.  Equality up to phase."""
    x, y = _matrices(a, b)
    step = 1 << ancillas
    if len(x) != len(y) or len(x) % step:
        return False
    columns = range(0, len(x), step)
    if any(not m[i][j].is_zero() for m in (x, y) for j in columns for i in range(len(x)) if i % step):
        return False  # an ancilla is not returned to |0>
    return E.equal_up_to_phase([[x[i][j] for j in columns] for i in columns],
                               [[y[i][j] for j in columns] for i in columns])
