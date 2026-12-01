// Self-checking testbench for counter (WIDTH=4, MAX=9).
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module counter_tb;
    reg clk = 0;
    always #5 clk = ~clk;

    reg        rst, en, up;
    wire [3:0] count;
    wire       wrap;
    integer    i;

    counter #(.WIDTH(4), .MAX(9)) dut (
        .clk(clk), .rst(rst), .en(en), .up(up), .count(count), .wrap(wrap)
    );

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

    task do_reset;
        begin rst = 1; en = 0; up = 1; tick; rst = 0; end
    endtask

    task test_reset_state;
        begin
            begin_test("reset_state");
            rst = 1; en = 1; up = 0; tick;
            check("wrap", 0, wrap);
            en = 1; up = 1; tick; tick;   // move away from 0 first
            do_reset;
            check("count", 0, count);
            check("wrap", 0, wrap);
            tick;  // en=0: must hold 0
            check("count", 0, count);
            end_test;
        end
    endtask

    task test_count_up;
        begin
            begin_test("count_up");
            do_reset;
            en = 1; up = 1;
            for (i = 1; i <= 9; i = i + 1) begin
                tick;
                check("count", i, count);
            end
            end_test;
        end
    endtask

    task test_count_down;
        begin
            begin_test("count_down");
            do_reset;
            en = 1; up = 1;
            repeat (7) tick;               // count = 7
            check("count", 7, count);
            up = 0;
            for (i = 6; i >= 0; i = i - 1) begin
                tick;
                check("count", i, count);
            end
            end_test;
        end
    endtask

    task test_enable_hold;
        begin
            begin_test("enable_hold");
            do_reset;
            en = 1; up = 1; tick; tick; tick;  // count = 3
            en = 0; settle;
            check("wrap", 0, wrap);
            repeat (4) begin tick; check("count", 3, count); end
            up = 0;
            repeat (2) begin tick; check("count", 3, count); end
            // At the wrap points, wrap must still be 0 while disabled.
            do_reset; up = 0; settle;
            check("wrap", 0, wrap);              // count 0, counting down, en=0
            en = 1; up = 1; repeat (9) tick;     // count 9
            en = 0; settle;
            check("count", 9, count);
            check("wrap", 0, wrap);              // count MAX, counting up, en=0
            end_test;
        end
    endtask

    task test_wrap_up;
        begin
            begin_test("wrap_up");
            do_reset;
            en = 1; up = 1;
            repeat (9) tick;               // count = 9 (MAX)
            check("count", 9, count);
            check("wrap", 1, wrap);
            tick;
            check("count", 0, count);
            check("wrap", 0, wrap);
            tick;
            check("count", 1, count);
            end_test;
        end
    endtask

    task test_wrap_down;
        begin
            begin_test("wrap_down");
            do_reset;
            en = 1; up = 0; settle;
            check("wrap", 1, wrap);        // at 0, counting down
            tick;
            check("count", 9, count);      // wraps to MAX, not 15
            check("wrap", 0, wrap);
            tick;
            check("count", 8, count);
            end_test;
        end
    endtask

    task test_reset_midcount;
        begin
            begin_test("reset_midcount");
            do_reset;
            en = 1; up = 1;
            repeat (5) tick;
            check("count", 5, count);
            rst = 1; tick;                 // reset wins over enable
            check("count", 0, count);
            rst = 0; tick;
            check("count", 1, count);
            end_test;
        end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        rst = 1; en = 0; up = 1;
        tick;
        if (should_run("reset_state"))    test_reset_state;
        if (should_run("count_up"))       test_count_up;
        if (should_run("count_down"))     test_count_down;
        if (should_run("enable_hold"))    test_enable_hold;
        if (should_run("wrap_up"))        test_wrap_up;
        if (should_run("wrap_down"))      test_wrap_down;
        if (should_run("reset_midcount")) test_reset_midcount;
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
