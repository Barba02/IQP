OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
creg m0[1];
creg m1[1];
creg m2[1];
// proc ghz: qubit parameters occupy q[0..2]
// returned qubits (in order): []
// returned bits (in order): [('reg', 'm0'), ('reg', 'm1'), ('reg', 'm2')]
// while-unrolling depth m = 32; cut-off registers: []
h q[0];
cx q[0],q[1];
cx q[1],q[2];
measure q[0] -> m0[0];
reset q[0];
measure q[1] -> m1[0];
reset q[1];
measure q[2] -> m2[0];
reset q[2];
