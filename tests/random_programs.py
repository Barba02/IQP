"""Seeded random ISA programs with measurement, branching, discard, allocation and (optionally) while loops."""
import random


class _Gen:
    def __init__(self, rng, whiles):
        self.r, self.n, self.whiles, self.loops = rng, 0, whiles, 0

    def name(self):
        self.n += 1
        return f"v{self.n}"

    def gate(self, q, choices="H H X Z S T V Y"):
        return f"{q} := apply[{self.r.choice(choices.split())}]({q});"

    def loop(self, v):
        self.loops += 1
        x, y, pre = self.name(), self.name(), self.name()
        body = [self.gate(y) for _ in range(self.r.randint(0, 3))]
        if self.r.random() < 0.5:
            a, b = self.name(), self.name()
            body.append(f"{a} := new(); {a} := apply[H]({a}); {b} := measure({a}); "
                        f"if {b} then {{ {y} := apply[X]({y}); }} else {{ {y} := apply[Z]({y}); }}")
        if self.r.random() < 0.3:
            a = self.name()
            body.append(f"{a} := new(); ({y}, {a}) := apply[CX](({y}, {a})); discard({a});")
        exit_gate = self.gate(y, "H X T") if self.r.random() < 0.7 else ""
        return (f"{v} := while {x} := {v} {{ measure {{ {pre} := new(); {pre} := apply[{self.r.choice('HV')}]({pre}); "
                f"return ({pre}, {x}); }}; continue {y} => {{ {' '.join(body)} return {y}; }} "
                f"exit {y} => {{ {exit_gate} return {y}; }} }};")

    def stmts(self, qs, depth, budget):
        out, qs = [], list(qs)
        for _ in range(self.r.randint(1, budget)):
            c = self.r.random()
            if c < 0.15 and len(qs) < 3:
                v = self.name()
                out.append(f"{v} := new();")
                qs.append(v)
            elif c < 0.40 and qs:
                out.append(self.gate(self.r.choice(qs)))
            elif c < 0.48 and len(qs) >= 2:
                a, b = self.r.sample(qs, 2)
                out.append(f"({a}, {b}) := apply[CX](({a}, {b}));")
            elif c < 0.56 and qs:
                v = self.r.choice(qs)
                qs.remove(v)
                out.append(f"discard({v});")
            elif self.whiles and c > 0.93 and qs and depth < 2 and self.loops < 2:
                out.append(self.loop(self.r.choice(qs)))
            elif c < 0.85 and qs and depth < 3:
                v = self.r.choice(qs)
                qs.remove(v)
                b = self.name()
                out.append(f"{b} := measure({v});")
                s0, q0 = self.stmts(qs, depth + 1, 3)
                s1, q1 = self.stmts(qs, depth + 1, 3)
                common = [x for x in q0 if x in q1]  # both branches must leave the same variables
                s0 += [f"discard({x});" for x in q0 if x not in common]
                s1 += [f"discard({x});" for x in q1 if x not in common]
                if self.r.random() < 0.5:
                    w = self.name()
                    for s in (s0, s1):
                        s.append(f"{w} := new();")
                        if self.r.random() < 0.7:
                            s.append(self.gate(w, "X H V"))
                    common.append(w)
                out.append(f"if {b} then {{ {' '.join(s0)} }} else {{ {' '.join(s1) or 'skip;'} }}")
                qs = common
        return out, qs


def program(seed, whiles=False):
    """`proc f(p : qubit, r : qubit) -> ...` for this seed."""
    g = _Gen(random.Random(seed), whiles)
    body, qs = g.stmts(["p", "r"], 0, 6)
    if not qs:
        body.append("z := new();")
        qs = ["z"]
    ret, ty = qs[0], "qubit"
    for v in qs[1:]:
        ret, ty = f"({ret}, {v})", f"({ty}) * qubit"
    return f"proc f(p : qubit, r : qubit) -> {ty} {{ {' '.join(body)} return {ret}; }}"
