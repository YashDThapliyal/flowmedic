// Self-checking testbench: prints PASS/FAIL and exits non-zero on failure.
`timescale 1ns/1ps
module tb_and_gate;
    reg a, b;
    wire y;
    integer errors = 0;
    integer i;

    and_gate dut (.a(a), .b(b), .y(y));

    initial begin
        for (i = 0; i < 4; i = i + 1) begin
            {a, b} = i[1:0];
            #1;
            if (y !== (a & b)) begin
                $display("FAIL: a=%b b=%b y=%b", a, b, y);
                errors = errors + 1;
            end
        end
        if (errors == 0) begin
            $display("PASS: and_gate");
            $finish;
        end else begin
            $fatal(1, "FAIL: and_gate (%0d errors)", errors);
        end
    end
endmodule
