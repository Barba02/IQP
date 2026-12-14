"""Qiskit / Aer harness.  The only module that imports Qiskit.

Flow (brief §10): QasmProgram.text -> .qasm file -> qiskit.qasm2.loads -> QuantumCircuit -> input-state
preparation -> save_density_matrix(conditional=True) -> Aer -> counts + conditional states.

Because the program has mid-circuit measurements and classical feed-forward, Aer simulates shots as
trajectories; the unnormalised block for classical outcome o is estimated as
    rho_o ~ (1/shots) * sum over shots with outcome o of |psi_shot><psi_shot|
(Aer's conditional save averages these per full classical-register value).  Estimates therefore carry
statistical error ~ 1/sqrt(shots); tests use tolerances derived from the shot count.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit_aer import AerSimulator

from compiler.openqasm2_generator import QasmProgram


@dataclass
class CompiledResult:
    shots: int
    blocks: Dict[Tuple, np.ndarray]  # classical outcome -> estimated unnormalised rho over [returned qubits..., reference qubits...]
    counts: Dict[Tuple, int]  # classical outcome -> shots (cut-off excluded)
    cutoff_shots: int  # shots in which some cut-off register is 1
    n_returned: int
    n_reference: int
    circuit: Optional[QuantumCircuit] = None

    @property
    def cutoff_mass(self) -> float:
        return self.cutoff_shots / self.shots

    def distribution(self) -> Dict[Tuple, float]:
        return {k: v / self.shots for k, v in self.counts.items()}

    def unconditional_state(self) -> np.ndarray:
        return sum(self.blocks.values())


def write_qasm(prog: QasmProgram, path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(prog.text)
    return path


def load_circuit(qasm_text: str) -> QuantumCircuit:
    return qasm2.loads(qasm_text)


def circuit_from_file(path: str) -> QuantumCircuit:
    return qasm2.load(path)


def _prepare(qc: QuantumCircuit, prog: QasmProgram, ket: Optional[np.ndarray]) -> QuantumCircuit:
    """Prepend preparation of `ket` on [parameter qubits..., reference qubits...] (first = most significant)."""
    if ket is None:
        return qc
    ket = np.asarray(ket, dtype=complex).reshape(-1)
    nq = prog.n_slots
    qubits = [qc.qubits[i] for i in range(prog.n_param_qubits)] + [qc.qubits[nq + j] for j in range(prog.n_reference)]
    if len(ket) != 2 ** len(qubits):
        raise ValueError(f"input ket has {len(ket)} amplitudes, expected {2 ** len(qubits)}")
    pre = QuantumCircuit(*qc.qregs, *qc.cregs)
    pre.prepare_state(ket, list(reversed(qubits)))  # Qiskit is little-endian
    return pre.compose(qc)


def simulate(prog: QasmProgram, input_ket: Optional[np.ndarray] = None, shots: int = 20000, seed: int = 1234, keep_circuit: bool = True) -> CompiledResult:
    qc = load_circuit(prog.text)
    qc = _prepare(qc, prog, input_ket)
    nq = prog.n_slots
    save = list(prog.output_slots) + [nq + j for j in range(prog.n_reference)]
    if save:
        # The barrier pins the save to the end: without it the transpiler may schedule the save before
        # measurements on unrelated qubits (it shares no qubit with them) and the classical key would be wrong.
        qc.barrier()
        # first listed qubit = most significant; conditional on the full classical memory when there is one
        qc.save_density_matrix(qubits=list(reversed(save)), conditional=qc.num_clbits > 0, label="rho")
    else:
        pass  # no quantum output: counts alone are compared
    sim = AerSimulator()
    tqc = transpile(qc, sim, optimization_level=0)
    res = sim.run(tqc, shots=shots, seed_simulator=seed).result()
    dms = res.data().get("rho", {}) if save else {}
    if qc.num_clbits == 0:  # purely unitary program: one classical outcome, one state
        counts_raw = {"0": shots}
        dms = {"0x0": dms} if save else {}
    else:
        counts_raw = res.get_counts()
    clbit_index = {}
    for creg in qc.cregs:
        for i, b in enumerate(creg):
            clbit_index[(creg.name, i)] = qc.find_bit(b).index
    cut_idx = [clbit_index[(c, 0)] for c in prog.cutoff_regs]

    def outcome(mem: int) -> Tuple:
        bits = []
        for kind, x in prog.output_bits:
            bits.append(x if kind == "const" else (mem >> clbit_index[(x, 0)]) & 1)
        return tuple(bits)

    counts: Dict[Tuple, int] = {}
    cutoff = 0
    mem_counts: Dict[int, int] = {}
    for k, v in counts_raw.items():
        mem_counts[int(k.replace(" ", ""), 2)] = v
    blocks: Dict[Tuple, np.ndarray] = {}
    for mem, n in mem_counts.items():
        if any((mem >> i) & 1 for i in cut_idx):
            cutoff += n
            continue
        o = outcome(mem)
        counts[o] = counts.get(o, 0) + n
        if save:
            key = hex(mem)
            rho = np.array(dms[key]) if key in dms else None
            if rho is None:
                raise RuntimeError(f"no conditional density matrix for classical memory {key}")
            blocks[o] = blocks.get(o, 0) + rho * (n / shots)
    return CompiledResult(shots, blocks, counts, cutoff, len(prog.output_slots), prog.n_reference, qc if keep_circuit else None)
