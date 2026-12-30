"""Draw a compiled OpenQASM 2.0 file and, if it measures anything, simulate it on Aer.

    python tools/plot_qasm.py FILE.qasm [--shots N] [--seed S] [--outdir DIR]

Writes  <name>_circuit.jpg  (the circuit diagram) and, for circuits with classical registers,
<name>_histogram.jpg  (the measured counts, also printed) into DIR (default: next to FILE).

Needs two packages that the compiler itself does not use:   pip install matplotlib pylatexenc
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from qiskit import qasm2, transpile
from qiskit.visualization import plot_histogram
from qiskit_aer import AerSimulator


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="OpenQASM 2.0 file, e.g. the output of  python isa.py compile ... -o FILE.qasm")
    ap.add_argument("--shots", type=int, default=4096)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--outdir", help="folder for the images (default: the folder of FILE)")
    a = ap.parse_args(argv)

    path = Path(a.file)
    if not path.is_file():
        ap.error(f"QASM file not found: {path}")
    outdir = Path(a.outdir) if a.outdir else path.parent
    outdir.mkdir(parents=True, exist_ok=True)
    circuit = qasm2.load(str(path))

    circuit_file = outdir / f"{path.stem}_circuit.jpg"
    circuit.draw(output="mpl", fold=-1).savefig(circuit_file, format="jpg", dpi=200, bbox_inches="tight")
    print(f"circuit:   {circuit_file}")

    if circuit.num_clbits:
        simulator = AerSimulator()
        result = simulator.run(transpile(circuit, simulator), shots=a.shots, seed_simulator=a.seed).result()
        # one 1-bit register per measurement, printed in order of creation (m0 first)
        counts = {}
        for key, value in result.get_counts().items():
            bits = key.replace(" ", "")[::-1]
            counts[bits] = counts.get(bits, 0) + value
        print(f"results ({a.shots} shots):")
        for bits, count in sorted(counts.items()):
            print(f"  {bits}: {count} ({count / a.shots:.1%})")
        histogram_file = outdir / f"{path.stem}_histogram.jpg"
        plot_histogram(counts, title=f"{path.stem}: {a.shots} shots").savefig(histogram_file, format="jpg", dpi=200, bbox_inches="tight")
        print(f"histogram: {histogram_file}")
    plt.close("all")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
