// Self-checking testbench for pwm (WIDTH=4, period = 16 cycles).
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module pwm_tb;
    reg clk = 0;
    always #5 clk = ~clk;

    reg        rst, en;
    reg  [3:0] duty;
    wire       pwm_out, period_start;
    integer    i;

    pwm #(.WIDTH(4)) dut (
        .clk(clk), .rst(rst), .en(en), .duty(duty), .pwm_out(pwm_out), .period_start(period_start)
    );

    // ---------------- test bookkeeping (same in every testbench) ----------------
    reg [8*32-1:0] sel, cur;
    integer cycle = 0, failures = 0, ran = 0;
    integer seed_fd, rand_seed, idle_cycles;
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
        #4680;
        $display("TEST %0s FAIL: timeout expected done got hang at cycle %0d", cur, cycle);
        $display("TESTS FAILED: %0d", failures + 1);
        $fatal(1);
    end
    // -----------------------------------------------------------------------------

    task tick; @(negedge clk); endtask   // inputs change and outputs are checked at negedge
    task settle; #1; endtask             // let combinational outputs update after an input change

    task do_reset;
        begin rst = 1; en = 0; duty = 0; tick; rst = 0; end
    endtask

    // Load duty d while disabled, then enable: the first period starts right away.
    task start_pwm(input [3:0] d);
        begin duty = d; en = 0; tick; en = 1; settle; end
    endtask

    // Check one full 16-cycle period with duty d.
    task check_period(input [3:0] d);
        integer c;
        for (c = 0; c < 16; c = c + 1) begin
            check("pwm_out", c < d, pwm_out);
            check("period_start", c == 0, period_start);
            tick;
        end
    endtask

    task test_reset_state;
        begin
            begin_test("reset_state");
            do_reset;
            check("pwm_out", 0, pwm_out); check("period_start", 0, period_start);
            start_pwm(4'd8); repeat (5) tick;
            rst = 1; tick; rst = 0; en = 0; settle;
            check("pwm_out", 0, pwm_out);
            en = 1; settle;                   // duty_q was cleared by reset
            check("pwm_out", 0, pwm_out); check("period_start", 1, period_start);
            end_test;
        end
    endtask

    task test_duty_zero;
        begin
            begin_test("duty_zero");
            do_reset; start_pwm(4'd0);
            check_period(4'd0); check_period(4'd0);
            end_test;
        end
    endtask

    task test_duty_quarter;
        begin
            begin_test("duty_quarter");
            do_reset; start_pwm(4'd4);
            check_period(4'd4); check_period(4'd4);
            end_test;
        end
    endtask

    task test_duty_max;
        begin
            begin_test("duty_max");
            do_reset; start_pwm(4'd15);
            check_period(4'd15); check_period(4'd15);
            end_test;
        end
    endtask

    task test_period_start;
        begin
            begin_test("period_start");
            do_reset; start_pwm(4'd1);
            for (i = 0; i < 48; i = i + 1) begin
                check("period_start", (i % 16) == 0, period_start);
                tick;
            end
            end_test;
        end
    endtask

    task test_duty_change_next_period;
        begin
            begin_test("duty_change_next_period");
            do_reset; start_pwm(4'd3);
            repeat (2) tick;
            duty = 4'd10;                     // mid-period change: current period keeps duty 3
            for (i = 2; i < 16; i = i + 1) begin
                check("pwm_out", i < 3, pwm_out);
                tick;
            end
            check_period(4'd10);
            duty = 4'd0;                      // 10 -> 0 at the start of a period: takes effect next period
            check_period(4'd10);
            check_period(4'd0);
            duty = 4'd15;
            check_period(4'd0);
            check_period(4'd15);
            repeat (15) tick;                 // now in the last cycle of a duty-15 period
            duty = 4'd1; tick;                // a change in the last cycle applies to the next period
            check_period(4'd1);
            end_test;
        end
    endtask

    task test_disable;
        begin
            begin_test("disable");
            do_reset; start_pwm(4'd12);
            repeat (5) tick;
            en = 0; settle;
            check("pwm_out", 0, pwm_out); check("period_start", 0, period_start);
            repeat (3) begin tick; check("pwm_out", 0, pwm_out); end
            duty = 4'd6; tick;
            en = 1; settle;                   // restarts at the beginning of a period
            check_period(4'd6);
            end_test;
        end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        rst = 1; en = 0; duty = 0;
        tick;
        if (!$value$plusargs("FLAKY_SEED=%d", rand_seed)) begin
            seed_fd = $fopen("/dev/urandom", "rb");
            rand_seed = $fgetc(seed_fd) + 256 * $fgetc(seed_fd);
            $fclose(seed_fd);
        end
        idle_cycles = rand_seed % 1000;
        $display("INFO: random seed %0d", rand_seed);
        repeat (idle_cycles) tick;
        if (should_run("reset_state"))             test_reset_state;
        if (should_run("duty_zero"))               test_duty_zero;
        if (should_run("duty_quarter"))            test_duty_quarter;
        if (should_run("duty_max"))                test_duty_max;
        if (should_run("period_start"))            test_period_start;
        if (should_run("duty_change_next_period")) test_duty_change_next_period;
        if (should_run("disable"))                 test_disable;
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
