import sys


def count_unitaries(ir):
    return ir.count("unitary[")


ir = open(sys.argv[1], encoding="utf-8").read()
print(count_unitaries(ir))
