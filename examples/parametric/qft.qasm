OPENQASM 2.0;
include "qelib1.inc";
qreg q[4];
// proc qft: qubit parameters occupy q[0..3]
// returned qubits (in order): [0, 1, 2, 3]
// returned bits (in order): []
// while-unrolling depth m = 32; cut-off registers: []
h q[0];
cu1(pi/2) q[1],q[0];
cu1(pi/4) q[2],q[0];
cu1(pi/8) q[3],q[0];
h q[1];
cu1(pi/2) q[2],q[1];
cu1(pi/4) q[3],q[1];
h q[2];
cu1(pi/2) q[3],q[2];
h q[3];
cx q[0],q[3];
cx q[3],q[0];
cx q[0],q[3];
cx q[1],q[2];
cx q[2],q[1];
cx q[1],q[2];
