"""Input-state helpers (non-blocking decision N1): the driver, not the program, supplies
the state of the quantum parameters, as the paper's semantics takes an input state rho."""
from __future__ import annotations

import numpy as np

KET = {
    "0": np.array([1, 0], dtype=complex),
    "1": np.array([0, 1], dtype=complex),
    "+": np.array([1, 1], dtype=complex) / np.sqrt(2),
    "-": np.array([1, -1], dtype=complex) / np.sqrt(2),
    "i": np.array([1, 1j], dtype=complex) / np.sqrt(2),
    "-i": np.array([1, -1j], dtype=complex) / np.sqrt(2),
}


def ket(label: str) -> np.ndarray:
    """Product ket from a string of single-qubit labels, e.g. '0+1' (use '-i' via list form)."""
    v = np.array([1], dtype=complex)
    for ch in label:
        v = np.kron(v, KET[ch])
    return v


def dm(vec: np.ndarray) -> np.ndarray:
    vec = np.asarray(vec, dtype=complex).reshape(-1, 1)
    return vec @ vec.conj().T


def bell_with_reference() -> np.ndarray:
    """(|00> + |11>)/sqrt2 on (program qubit, reference qubit): the program acts on the first
    factor only; comparing outputs on both factors tests the channel as a whole (§25.1 item 6)."""
    v = np.array([1, 0, 0, 1], dtype=complex) / np.sqrt(2)
    return dm(v)
