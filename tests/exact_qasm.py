"""Exact (shot-free) evaluation of compiled OpenQASM, for differential tests.

The text is parsed by Qiskit (the same loader the pipeline uses); the circuit, including mid-circuit
measure, reset and `if`, is then evaluated as a density matrix per classical memory, without sampling."""
import numpy as np
from qiskit import qasm2
from qiskit.quantum_info import Operator


def _apply(rho, U, qs, n):
    k = len(qs)
    # tensor axes: axis 0 = qubit n-1 (most significant)
    idx = [n - 1 - q for q in reversed(qs)]
    Ut = U.reshape([2] * (2 * k))
    R = rho.reshape([2] * (2 * n))
    R = np.moveaxis(np.tensordot(Ut, R, axes=(list(range(k, 2 * k)), idx)), list(range(k)), idx)
    R = np.tensordot(R, Ut.conj(), axes=([n + i for i in idx], list(range(k, 2 * k))))
    R = np.moveaxis(R, list(range(2 * n - k, 2 * n)), [n + i for i in idx])
    return R.reshape(2**n, 2**n)


def run(qc, rho0):
    n = qc.num_qubits
    P = [np.diag([1, 0]).astype(complex), np.diag([0, 1]).astype(complex)]
    LOWER = np.array([[0, 1], [0, 0]], dtype=complex)

    def go(circ, qmap, cmap, states):
        for ins in circ.data:
            op = ins.operation
            qs = [qmap[q] for q in ins.qubits]
            cs = [cmap[c] for c in ins.clbits]
            name = op.name
            if name == "barrier":
                continue
            new = {}
            def add(k, r):
                if abs(np.trace(r)) > 1e-15:
                    new[k] = new.get(k, 0) + r
            if name == "if_else":
                reg, val = op.condition
                bits = [cmap_outer[b] for b in reg] if hasattr(reg, "__len__") else [cmap_outer[reg]]
                taken = {m: r for m, r in states.items() if sum(((m >> b) & 1) << i for i, b in enumerate(bits)) == val}
                rest = {m: r for m, r in states.items() if m not in taken}
                body = op.blocks[0]
                taken = go(body, dict(zip(body.qubits, qs)), dict(zip(body.clbits, cs)), taken)
                for m, r in list(taken.items()) + list(rest.items()):
                    add(m, r)
            elif name == "measure":
                for m, r in states.items():
                    for b in (0, 1):
                        add((m & ~(1 << cs[0])) | (b << cs[0]), _apply(r, P[b], qs, n))
            elif name == "reset":
                for m, r in states.items():
                    add(m, _apply(r, P[0], qs, n) + _apply(r, LOWER, qs, n))
            else:
                U = Operator(op).data
                for m, r in states.items():
                    add(m, _apply(r, U, qs, n))
            states = new
        return states

    cmap_outer = {c: i for i, c in enumerate(qc.clbits)}
    return go(qc, {q: i for i, q in enumerate(qc.qubits)}, dict(cmap_outer), {0: rho0})


def qasm_blocks(prog, psi):
    """outcome bits -> rho on [returned..., reference...] (first = most significant), cut-off runs dropped."""
    qc = qasm2.loads(prog.text)
    n = qc.num_qubits
    npar, nref, nq = prog.n_param_qubits, prog.n_reference, prog.n_slots
    wires = list(range(npar)) + [nq + j for j in range(nref)]
    full = np.zeros(2**n, dtype=complex)
    for i, a in enumerate(psi):
        basis = 0
        for p, w in enumerate(wires):
            basis |= ((i >> (len(wires) - 1 - p)) & 1) << w
        full[basis] = a
    res = run(qc, np.outer(full, full.conj()))
    bit_of = {}
    for reg in qc.cregs:
        bit_of[reg.name] = qc.find_bit(reg[0]).index
    keep = list(prog.output_slots) + [nq + j for j in range(nref)]
    out = {}
    for mem, rho in res.items():
        if any((mem >> bit_of[c]) & 1 for c in prog.cutoff_regs):
            continue
        key = tuple(x if kind == "const" else (mem >> bit_of[x]) & 1 for kind, x in prog.output_bits)
        T = rho.reshape([2] * (2 * n))
        kaxes = [n - 1 - w for w in keep]
        others = [a for a in range(n) if a not in kaxes]
        T = T.transpose(kaxes + others + [n + a for a in kaxes] + [n + a for a in others])
        d, e = 2 ** len(kaxes), 2 ** len(others)
        r = np.einsum("aebe->ab", T.reshape(d, e, d, e))
        out[key] = out.get(key, 0) + r
    return out
