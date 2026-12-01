# Incomplete case / if in combinational logic

In an `always @(*)` block, every signal the block assigns must be assigned on every path, or a latch is inferred.

A safe pattern:
```
always @(*) begin
    y = 0;            // default first, for every output of the block
    z = q;
    case (sel)
        A: y = a;
        B: begin y = b; z = d; end
        default: ;
    endcase
end
```
Without the defaults, any branch that skips an output makes a latch. Yosys reports "Latch inferred for signal ...". In simulation a latch may look correct, or may hold a stale value from an earlier cycle.
