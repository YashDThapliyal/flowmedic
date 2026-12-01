// HIDDEN regression testbench for stopwatch (never shown to the agent). Random run/clear/reset,
// digits and minute pulse checked every cycle against a model (DIV=4).
`timescale 1ns/1ps
module stopwatch_hidden_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg        rst, run, clear;
    wire [3:0] ones, tens;
    wire       minute;
    integer    seed, k, m_pc, m_ones, m_tens, m_tick, m_oc;
    stopwatch #(.DIV(4)) dut (.clk(clk), .rst(rst), .run(run), .clear(clear), .ones(ones), .tens(tens), .minute(minute));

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

    task init_inputs; begin rst = 1; run = 0; clear = 0; m_pc = 0; m_ones = 0; m_tens = 0; end endtask

    task random_run(input integer n, input integer p_run, input integer p_clear);
        for (k = 0; k < n; k = k + 1) begin
            rst = (($random(seed) & 32'h7fffffff) % 1000) < 2;
            clear = (($random(seed) & 32'h7fffffff) % 1000) < p_clear;
            if ((($random(seed) & 32'h7fffffff) % 100) >= p_run) run = ~run;
            settle;
            m_tick = run && m_pc == 3;
            m_oc = m_tick && m_ones == 9;
            check("minute", m_oc && m_tens == 5, minute);
            tick;
            if (rst || clear) begin m_pc = 0; m_ones = 0; m_tens = 0; end
            else begin
                if (run) m_pc = (m_pc == 3) ? 0 : m_pc + 1;
                if (m_tick) m_ones = (m_ones == 9) ? 0 : m_ones + 1;
                if (m_oc) m_tens = (m_tens == 5) ? 0 : m_tens + 1;
            end
            check("ones", m_ones, ones); check("tens", m_tens, tens);
        end
    endtask

    task test_hidden_random;
        begin begin_test("hidden_random"); seed = 19; rst = 1; tick; init_inputs; rst = 0; run = 1;
              random_run(6000, 97, 2); end_test; end
    endtask
    task test_hidden_long_run;
        begin begin_test("hidden_long_run"); seed = 37; rst = 1; tick; init_inputs; rst = 0; run = 1;
              random_run(7000, 100, 0); end_test; end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        init_inputs;
        tick;
        if (should_run("hidden_random")) test_hidden_random;
        if (should_run("hidden_long_run")) test_hidden_long_run;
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
