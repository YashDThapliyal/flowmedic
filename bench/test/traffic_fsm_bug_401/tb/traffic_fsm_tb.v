// Self-checking testbench for traffic_fsm (GREEN_CYCLES=6, YELLOW_CYCLES=2).
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module traffic_fsm_tb;
    reg clk = 0;
    always #5 clk = ~clk;

    localparam [1:0] R = 2'd0, Y = 2'd1, G = 2'd2;

    reg        rst, ew_car;
    wire [1:0] ns_light, ew_light;
    integer    i;

    traffic_fsm #(.GREEN_CYCLES(6), .YELLOW_CYCLES(2)) dut (
        .clk(clk), .rst(rst), .ew_car(ew_car), .ns_light(ns_light), .ew_light(ew_light)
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
        #4620;
        $display("TEST %0s FAIL: timeout expected done got hang at cycle %0d", cur, cycle);
        $display("TESTS FAILED: %0d", failures + 1);
        $fatal(1);
    end
    // -----------------------------------------------------------------------------

    task tick; @(negedge clk); endtask   // inputs change and outputs are checked at negedge
    task settle; #1; endtask             // let combinational outputs update after an input change

    task do_reset;
        begin rst = 1; ew_car = 0; tick; rst = 0; end
    endtask

    // Expect lights (ns, ew) for n consecutive cycles, ticking after each check.
    task hold(input [1:0] ns, input [1:0] ew, input integer n);
        integer c;
        for (c = 0; c < n; c = c + 1) begin
            check("ns_light", ns, ns_light);
            check("ew_light", ew, ew_light);
            tick;
        end
    endtask

    task test_reset_state;
        begin
            begin_test("reset_state");
            do_reset; ew_car = 1; repeat (9) tick;   // move into EW green
            do_reset;
            check("ns_light", G, ns_light); check("ew_light", R, ew_light);
            end_test;
        end
    endtask

    task test_ns_holds_without_car;
        begin
            begin_test("ns_holds_without_car");
            do_reset; ew_car = 0;
            hold(G, R, 25);
            end_test;
        end
    endtask

    task test_ns_green_to_yellow;
        begin
            begin_test("ns_green_to_yellow");
            do_reset; ew_car = 1;
            hold(G, R, 6);         // minimum green time
            hold(Y, R, 1);
            end_test;
        end
    endtask

    task test_ns_yellow_to_ew_green;
        begin
            begin_test("ns_yellow_to_ew_green");
            do_reset; ew_car = 1;
            hold(G, R, 6);
            hold(Y, R, 2);
            hold(R, G, 1);
            end_test;
        end
    endtask

    task test_ew_green_to_yellow;
        begin
            begin_test("ew_green_to_yellow");
            do_reset; ew_car = 1;
            hold(G, R, 6); hold(Y, R, 2);
            ew_car = 0;            // EW green lasts its full time even with no car
            hold(R, G, 6);
            hold(R, Y, 1);
            end_test;
        end
    endtask

    task test_ew_yellow_to_ns_green;
        begin
            begin_test("ew_yellow_to_ns_green");
            do_reset; ew_car = 1;
            hold(G, R, 6); hold(Y, R, 2); hold(R, G, 6);
            hold(R, Y, 2);
            hold(G, R, 6);         // back to NS green for a full green time
            hold(Y, R, 1);
            end_test;
        end
    endtask

    task test_late_car;
        begin
            begin_test("late_car");
            do_reset; ew_car = 0;
            hold(G, R, 10);
            ew_car = 1;            // car arrives after the minimum green: yellow next cycle
            hold(G, R, 1);
            hold(Y, R, 2);
            hold(R, G, 1);
            end_test;
        end
    endtask

    task test_never_both_green;
        begin
            begin_test("never_both_green");
            do_reset;
            for (i = 0; i < 200; i = i + 1) begin
                ew_car = (i % 7) < 4;
                check("ns_or_ew_red", 1, (ns_light == R) || (ew_light == R));
                check("ns_light_valid", 1, ns_light <= G);
                check("ew_light_valid", 1, ew_light <= G);
                tick;
            end
            end_test;
        end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        rst = 1; ew_car = 0;
        tick;
        if (!$value$plusargs("FLAKY_SEED=%d", rand_seed)) begin
            seed_fd = $fopen("/dev/urandom", "rb");
            rand_seed = $fgetc(seed_fd) + 256 * $fgetc(seed_fd);
            $fclose(seed_fd);
        end
        idle_cycles = rand_seed % 1000;
        $display("INFO: random seed %0d", rand_seed);
        repeat (idle_cycles) tick;
        if (should_run("reset_state"))           test_reset_state;
        if (should_run("ns_holds_without_car"))  test_ns_holds_without_car;
        if (should_run("ns_green_to_yellow"))    test_ns_green_to_yellow;
        if (should_run("ns_yellow_to_ew_green")) test_ns_yellow_to_ew_green;
        if (should_run("ew_green_to_yellow"))    test_ew_green_to_yellow;
        if (should_run("ew_yellow_to_ns_green")) test_ew_yellow_to_ns_green;
        if (should_run("late_car"))              test_late_car;
        if (should_run("never_both_green"))      test_never_both_green;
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
