"""The equations of the two source theories, as pairs of well-typed FQC terms.

FQC (Carette, Heunen, Kaarsgaard, Ross, Sabry, arXiv:2602.16927):  (1) V^2 = X,  (2) V S V = S V S,
(3) zeta_k^(2^k) = 1, with S = id (+) zeta_k^(2^(k-2)).
One Rig (Heunen, Kaarsgaard, Lemonnier, arXiv:2510.05032), Figure 1: equations (a)-(h) for the two control
operators C1 and C0.  C1 is `fqc.terms.ctrl`; C0 is defined here.

Each function returns [(name, lhs, rhs)].  These are statements to be CHECKED in the matrix model
(tests/test_theory.py).  They are not rewrite rules used by the compiler.
"""
from __future__ import annotations

from . import terms as F


def c1(f: F.Term) -> F.Term:
    """Positive control: f when the control is |1>."""
    return F.ctrl(f)


def c0(f: F.Term) -> F.Term:
    """Negative control: f when the control is |0>.  d^-1 o ((unit^-1 f unit) (+) id) o d."""
    if f.src != f.tgt:
        raise F.FqcTypeError("c0 needs an endomorphism f : A <-> A")
    d = F.Dist(F.ONE, F.ONE, f.src)
    unit = F.UnitTimes(f.src)
    inner = F.compose(F.Inv(unit), f, unit)
    return F.compose(F.Inv(d), F.Plus(inner, F.Id(F.Tensor(F.ONE, f.src))), d)


def fqc_equations(k: int):
    zeta = F.Phase(1, k)
    power = zeta
    for _ in range((1 << k) - 1):
        power = F.Comp(zeta, power)
    s = F.Plus(F.Id(F.ONE), F.Phase(1 << (k - 2), k))
    return [
        ("(1) V^2 = X", F.Comp(F.V(), F.V()), F.X()),
        ("(2) V S V = S V S", F.compose(F.V(), s, F.V()), F.compose(s, F.V(), s)),
        ("(3) zeta_k^(2^k) = 1", power, F.Id(F.ONE)),
    ]


def control_equations(f: F.Term, f1: F.Term, f2: F.Term, side: F.Term):
    """f, f1, f2 : A <-> A (the same A); side : M <-> M is only used to give the object M of equation (c)."""
    a, m = f.src, side.src
    x1 = F.Times(F.X(), F.Id(a))
    sigma = F.SwapTimes(F.TWO, F.TWO)
    cx = c1(F.X())
    assoc_c = F.AssocTimes(F.TWO, a, m)  # (2 x A) x M <-> 2 x (A x M)
    assoc_h = F.AssocTimes(F.TWO, F.TWO, a)
    sigma_id = F.compose(assoc_h, F.Times(sigma, F.Id(a)), F.Inv(assoc_h))
    cc = c1(c1(f))
    return [
        ("(a) composition", c1(F.Comp(f2, f1)), F.Comp(c1(f2), c1(f1))),
        ("(b) identity", c1(F.Id(a)), F.Id(F.Tensor(F.TWO, a))),
        ("(c) strength", c1(F.Times(f, F.Id(m))),
         F.compose(assoc_c, F.Times(c1(f), F.Id(m)), F.Inv(assoc_c))),
        ("(d) colour change", F.compose(x1, c0(f), x1), c1(f)),
        ("(e) complementarity", F.Comp(c0(f), c1(f)), F.Times(F.Id(F.TWO), f)),
        ("(f) commutativity", F.Comp(c0(f1), c1(f2)), F.Comp(c1(f2), c0(f1))),
        ("(g) swap", F.compose(cx, sigma, cx, sigma, cx), sigma),
        ("(h) swap coherence", F.Comp(sigma_id, cc), F.Comp(cc, sigma_id)),
    ]
