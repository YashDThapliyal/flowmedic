# alu: specification

Combinational 8-bit ALU. `op`: 0 add, 1 sub, 2 and, 3 or, 4 xor, 5 shift left by b[2:0], 6 logical shift right by b[2:0],
7 set-less-than (unsigned: result 1 if a < b, else 0), 8 equal (1 if a == b). Other opcodes give 0.
`carry`: carry-out for add, borrow for sub, otherwise 0. `zero`: result is 0.
