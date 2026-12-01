// Self-checking testbench for alu (WIDTH=8). Expected values come from a reference model below.
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module alu_tb;
    reg clk = 0;                 // only used to count cycles for messages
    always #5 clk = ~clk;

    reg  [7:0] a, b;
    reg  [3:0] op;
    wire [7:0] result;
    wire       carry, zero;
    integer    i, j;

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
        #100000;
        $display("TEST %0s FAIL: timeout expected done got hang at cycle %0d", cur, cycle);
        $display("TESTS FAILED: %0d", failures + 1);
        $fatal(1);
    end
    // -----------------------------------------------------------------------------

    task tick; @(negedge clk); endtask   // inputs change and outputs are checked at negedge
    task settle; #1; endtask             // let combinational outputs update after an input change

    // Reference model.
    reg [7:0] exp_result;
    reg       exp_carry;
    task model(input [7:0] x, input [7:0] y, input [3:0] o);
        reg [8:0] wide;
        begin
            exp_carry = 0; exp_result = 0;
            case (o)
                4'd0: begin wide = x + y; exp_result = wide[7:0]; exp_carry = wide[8]; end
                4'd1: begin wide = {1'b0, x} - {1'b0, y}; exp_result = wide[7:0]; exp_carry = wide[8]; end
                4'd2: exp_result = x & y;
                4'd3: exp_result = x | y;
                4'd4: exp_result = x ^ y;
                4'd5: exp_result = x << y[2:0];
                4'd6: exp_result = x >> y[2:0];
                4'd7: exp_result = (x <= y) ? 8'd1 : 8'd0;
                4'd8: exp_result = (x == y) ? 8'd1 : 8'd0;
                default: exp_result = 0;
            endcase
        end
    endtask

    // Apply one vector and compare all outputs with the model.
    task apply(input [7:0] x, input [7:0] y, input [3:0] o);
        begin
            a = x; b = y; op = o; settle;
            model(x, y, o);
            check("result", exp_result, result);
            check("carry", exp_carry, carry);
            check("zero", exp_result == 0, zero);
            tick;
        end
    endtask

    task test_add;
        begin
            begin_test("add");
            apply(8'd3, 8'd4, 0); apply(8'd200, 8'd55, 0); apply(8'd200, 8'd56, 0);  // 255, then carry out
            apply(8'hFF, 8'hFF, 0); apply(8'd0, 8'd0, 0);
            for (i = 0; i < 20; i = i + 1) apply(i * 13, i * 29 + 7, 0);
            end_test;
        end
    endtask

    task test_sub;
        begin
            begin_test("sub");
            apply(8'd10, 8'd3, 1); apply(8'd3, 8'd10, 1); apply(8'd7, 8'd7, 1);   // borrow, equal
            apply(8'd0, 8'd1, 1); apply(8'hFF, 8'h00, 1);
            for (i = 0; i < 20; i = i + 1) apply(i * 17, i * 11 + 5, 1);
            end_test;
        end
    endtask

    task test_logic_ops;
        begin
            begin_test("logic_ops");
            for (j = 2; j <= 4; j = j + 1) begin
                apply(8'hF0, 8'h3C, j[3:0]); apply(8'hAA, 8'h55, j[3:0]); apply(8'hFF, 8'hFF, j[3:0]);
                apply(8'h00, 8'h81, j[3:0]); apply(8'h96, 8'h69, j[3:0]);
            end
            end_test;
        end
    endtask

    task test_shifts;
        begin
            begin_test("shifts");
            for (i = 0; i < 8; i = i + 1) begin
                apply(8'hB3, i[7:0], 5);
                apply(8'hB3, i[7:0], 6);
            end
            apply(8'h01, 8'h0F, 5);   // only b[2:0] counts: shift by 7
            apply(8'h80, 8'h09, 6);   // shift by 1
            end_test;
        end
    endtask

    task test_compare;
        begin
            begin_test("compare");
            apply(8'd5, 8'd6, 7); apply(8'd6, 8'd5, 7); apply(8'd6, 8'd6, 7);
            apply(8'h7F, 8'h80, 7); apply(8'h80, 8'h7F, 7);   // unsigned compare
            apply(8'd9, 8'd9, 8); apply(8'd9, 8'd8, 8); apply(8'h00, 8'h00, 8); apply(8'hFF, 8'hFE, 8);
            end_test;
        end
    endtask

    task test_zero_flag;
        begin
            begin_test("zero_flag");
            apply(8'd0, 8'd0, 0); apply(8'd1, 8'hFF, 0);      // 0 with carry
            apply(8'd42, 8'd42, 1); apply(8'hF0, 8'h0F, 2);
            apply(8'h80, 8'd1, 5); apply(8'd1, 8'd1, 6);
            apply(8'd1, 8'd1, 3);                             // non-zero
            end_test;
        end
    endtask

    task test_invalid_op;
        begin
            begin_test("invalid_op");
            for (j = 9; j < 16; j = j + 1) apply(8'hFF, 8'h01, j[3:0]);
            end_test;
        end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        a = 0; b = 0; op = 0;
        tick;
        if (should_run("add"))        test_add;
        if (should_run("sub"))        test_sub;
        if (should_run("logic_ops"))  test_logic_ops;
        if (should_run("shifts"))     test_shifts;
        if (should_run("compare"))    test_compare;
        if (should_run("zero_flag"))  test_zero_flag;
        if (should_run("invalid_op")) test_invalid_op;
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
