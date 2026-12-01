// Self-checking testbench for stopwatch (DIV=4: one second = 4 clock cycles).
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module stopwatch_tb;
    reg clk = 0;
    always #5 clk = ~clk;

    reg        rst, run, clear;
    wire [3:0] ones, tens;
    wire       minute;
    integer    i, secs, minutes;

    stopwatch #(.DIV(4)) dut (
        .clk(clk), .rst(rst), .run(run), .clear(clear), .ones(ones), .tens(tens), .minute(minute)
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
        #10030;
        $display("TEST %0s FAIL: timeout expected done got hang at cycle %0d", cur, cycle);
        $display("TESTS FAILED: %0d", failures + 1);
        $fatal(1);
    end
    // -----------------------------------------------------------------------------

    task tick; @(negedge clk); endtask   // inputs change and outputs are checked at negedge
    task settle; #1; endtask             // let combinational outputs update after an input change

    task do_reset;
        begin rst = 1; run = 0; clear = 0; tick; rst = 0; end
    endtask

    // Run for n seconds (4 cycles each), counting minute pulses.
    task run_seconds(input integer n);
        integer c;
        for (c = 0; c < 4 * n; c = c + 1) begin
            tick;
            if (minute === 1'b1) minutes = minutes + 1;
        end
    endtask

    task expect_time(input integer s);
        begin
            check("tens", s / 10, tens);
            check("ones", s % 10, ones);
        end
    endtask

    task test_reset_state;
        begin
            begin_test("reset_state");
            do_reset; run = 1; run_seconds(7);
            do_reset;
            expect_time(0); check("minute", 0, minute);
            repeat (6) tick;              // run=0 after reset: nothing moves
            expect_time(0);
            end_test;
        end
    endtask

    task test_counts_seconds;
        begin
            begin_test("counts_seconds");
            do_reset; run = 1; minutes = 0;
            for (secs = 1; secs <= 9; secs = secs + 1) begin
                run_seconds(1);
                expect_time(secs);
            end
            end_test;
        end
    endtask

    task test_ones_rollover;
        begin
            begin_test("ones_rollover");
            do_reset; run = 1; minutes = 0;
            run_seconds(10); expect_time(10);
            run_seconds(9);  expect_time(19);
            run_seconds(1);  expect_time(20);
            end_test;
        end
    endtask

    task test_minute_rollover;
        begin
            begin_test("minute_rollover");
            do_reset; run = 1; minutes = 0;
            run_seconds(59); expect_time(59);
            check("minutes", 0, minutes);
            run_seconds(1);  expect_time(0);
            check("minutes", 1, minutes);
            run_seconds(61); expect_time(1);
            check("minutes", 2, minutes);
            end_test;
        end
    endtask

    task test_pause_holds;
        begin
            begin_test("pause_holds");
            do_reset; run = 1; minutes = 0;
            run_seconds(12); expect_time(12);
            run = 0;
            repeat (40) begin tick; expect_time(12); end
            run = 1; run_seconds(3); expect_time(15);
            end_test;
        end
    endtask

    task test_pause_keeps_phase;
        begin
            begin_test("pause_keeps_phase");
            do_reset; run = 1; minutes = 0;
            repeat (3) tick;              // 3 of the 4 cycles of the first second
            run = 0; repeat (7) tick;     // pause mid-second
            expect_time(0);
            run = 1; tick;                // the 4th cycle completes the second
            expect_time(1);
            end_test;
        end
    endtask

    task test_clear;
        begin
            begin_test("clear");
            do_reset; run = 1; minutes = 0;
            run_seconds(23); repeat (2) tick;
            clear = 1; tick; clear = 0;   // clear while running restarts the second too
            expect_time(0);
            repeat (3) tick; expect_time(0);
            tick; expect_time(1);
            end_test;
        end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        rst = 1; run = 0; clear = 0; minutes = 0;
        tick;
        if (!$value$plusargs("FLAKY_SEED=%d", rand_seed)) begin
            seed_fd = $fopen("/dev/urandom", "rb");
            rand_seed = $fgetc(seed_fd) + 256 * $fgetc(seed_fd);
            $fclose(seed_fd);
        end
        idle_cycles = rand_seed % 1000;
        $display("INFO: random seed %0d", rand_seed);
        repeat (idle_cycles) tick;
        if (should_run("reset_state"))       test_reset_state;
        if (should_run("counts_seconds"))    test_counts_seconds;
        if (should_run("ones_rollover"))     test_ones_rollover;
        if (should_run("minute_rollover"))   test_minute_rollover;
        if (should_run("pause_holds"))       test_pause_holds;
        if (should_run("pause_keeps_phase")) test_pause_keeps_phase;
        if (should_run("clear"))             test_clear;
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
