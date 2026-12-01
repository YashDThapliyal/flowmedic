// HIDDEN regression testbench for traffic_fsm (never shown to the agent). Random car arrivals and
// resets, lights checked every cycle against a model of the state machine (GREEN 6, YELLOW 2).
`timescale 1ns/1ps
module traffic_fsm_hidden_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg        rst, ew_car;
    wire [1:0] ns_light, ew_light;
    integer    seed, k, m_state, m_timer, m_next;
    traffic_fsm #(.GREEN_CYCLES(6), .YELLOW_CYCLES(2)) dut (
        .clk(clk), .rst(rst), .ew_car(ew_car), .ns_light(ns_light), .ew_light(ew_light));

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

    task init_inputs; begin rst = 1; ew_car = 0; m_state = 0; m_timer = 0; end endtask

    // state encoding: 0 NS green, 1 NS yellow, 2 EW green, 3 EW yellow; lights 0 red 1 yellow 2 green
    task random_run(input integer n, input integer p_car, input integer p_rst);
        for (k = 0; k < n; k = k + 1) begin
            rst = (($random(seed) & 32'h7fffffff) % 1000) < p_rst;
            ew_car = (($random(seed) & 32'h7fffffff) % 100) < p_car;
            settle;
            check("ns_light", m_state == 0 ? 2 : m_state == 1 ? 1 : 0, ns_light);
            check("ew_light", m_state == 2 ? 2 : m_state == 3 ? 1 : 0, ew_light);
            m_next = m_state;
            case (m_state)
                0: if (m_timer == 5 && ew_car) m_next = 1;
                1: if (m_timer == 1) m_next = 2;
                2: if (m_timer == 5) m_next = 3;
                3: if (m_timer == 1) m_next = 0;
            endcase
            tick;
            if (rst) begin m_state = 0; m_timer = 0; end
            else begin
                if (m_next != m_state) m_timer = 0;
                else if (m_timer != 5) m_timer = m_timer + 1;
                m_state = m_next;
            end
        end
    endtask

    task test_hidden_random;
        begin begin_test("hidden_random"); seed = 13; rst = 1; tick; init_inputs; rst = 0;
              random_run(3000, 30, 3); end_test; end
    endtask
    task test_hidden_busy_road;
        begin begin_test("hidden_busy_road"); seed = 29; rst = 1; tick; init_inputs; rst = 0;
              random_run(2000, 90, 1); end_test; end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        init_inputs;
        tick;
        if (should_run("hidden_random")) test_hidden_random;
        if (should_run("hidden_busy_road")) test_hidden_busy_road;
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
