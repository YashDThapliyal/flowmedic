// HIDDEN regression testbench for alu (never shown to the agent). Random and boundary vectors for
// every opcode, checked against a reference model.
`timescale 1ns/1ps
module alu_hidden_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg  [7:0] a, b;
    reg  [3:0] op;
    wire [7:0] result;
    wire       carry, zero;
    integer    seed, k, j;
    reg  [8:0] wide;
    reg  [7:0] er;
    reg        ec;
    alu #(.WIDTH(8)) dut (.a(a), .b(b), .op(op), .result(result), .carry(carry), .zero(zero));

    // ---------------- test bookkeeping (same in every testbench) ----------------
    reg [8*32-1:0] sel, cur;
    integer cycle = 0, failures = 0, ran = 0;
    reg cur_failed;
    always @(posedge clk) cycle <= cycle + 1;

    function should_run(input [8*32-1:0] name);
        should_run = (sel == 0) || (sel == name);
    endfunction
    task begin_test(input [8*32-1:0] name);
        begin cur = name; cur_failed = 0; ran = ran + 1; end
    endtask
    task check(input [8*16-1:0] sig, input [31:0] expected, input [31:0] got);
        if (!cur_failed && expected !== got) begin
            $display("TEST %0s FAIL: %0s expected %0d got %0d at cycle %0d", cur, sig, expected, got, cycle);
            cur_failed = 1;
        end
    endtask
    task end_test;
        if (cur_failed) failures = failures + 1;
        else $display("TEST %0s PASS", cur);
    endtask
    initial begin : watchdog
        #2000000;
        $display("TEST %0s FAIL: timeout expected done got hang at cycle %0d", cur, cycle);
        $display("TESTS FAILED: %0d", failures + 1);
        $fatal(1);
    end
    // -----------------------------------------------------------------------------

    task tick; @(negedge clk); endtask   // inputs change and outputs are checked at negedge
    task settle; #1; endtask             // let combinational outputs update after an input change

    task init_inputs; begin a = 0; b = 0; op = 0; end endtask

    task vec(input [7:0] x, input [7:0] y, input [3:0] o);
        begin
            a = x; b = y; op = o; settle;
            ec = 0; er = 0;
            case (o)
                0: begin wide = {1'b0, x} + {1'b0, y}; er = wide[7:0]; ec = wide[8]; end
                1: begin wide = {1'b0, x} - {1'b0, y}; er = wide[7:0]; ec = wide[8]; end
                2: er = x & y;  3: er = x | y;  4: er = x ^ y;
                5: er = x << y[2:0];  6: er = x >> y[2:0];
                7: er = {7'd0, x < y};  8: er = {7'd0, x == y};
                default: er = 0;
            endcase
            check("result", er, result); check("carry", ec, carry); check("zero", er == 0, zero);
            tick;
        end
    endtask

    task test_hidden_random;
        begin begin_test("hidden_random"); seed = 3;
              for (k = 0; k < 4000; k = k + 1) vec($random(seed), $random(seed), $random(seed));
              end_test; end
    endtask
    task test_hidden_boundaries;
        begin begin_test("hidden_boundaries");
              for (j = 0; j < 16; j = j + 1) begin
                  vec(8'h00, 8'h00, j[3:0]); vec(8'hFF, 8'hFF, j[3:0]); vec(8'h80, 8'h7F, j[3:0]);
                  vec(8'h7F, 8'h80, j[3:0]); vec(8'h01, 8'hFF, j[3:0]); vec(8'hFF, 8'h01, j[3:0]);
                  for (k = 0; k < 16; k = k + 1) vec(8'hA5, k[7:0], j[3:0]);
              end
              end_test; end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        init_inputs;
        tick;
        if (should_run("hidden_random")) test_hidden_random;
        if (should_run("hidden_boundaries")) test_hidden_boundaries;
        if (ran == 0) begin
            $display("TESTS FAILED: no test named %0s", sel);
            $fatal(1);
        end else if (failures == 0) begin
            $display("ALL TESTS PASSED");
            $finish;
        end else begin
            $display("TESTS FAILED: %0d", failures);
            $fatal(1);
        end
    end
endmodule
