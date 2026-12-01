// HIDDEN regression testbench for pwm (never shown to the agent). Random enable/duty/reset
// sequences checked every cycle against a model of the counter and the per-period duty latch.
`timescale 1ns/1ps
module pwm_hidden_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg        rst, en;
    reg  [3:0] duty;
    wire       pwm_out, period_start;
    integer    seed, k, m_cnt, m_dq;
    pwm #(.WIDTH(4)) dut (.clk(clk), .rst(rst), .en(en), .duty(duty), .pwm_out(pwm_out), .period_start(period_start));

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

    task init_inputs; begin rst = 1; en = 0; duty = 0; m_cnt = 0; m_dq = 0; end endtask

    task random_run(input integer n, input integer p_en, input integer p_duty_change);
        for (k = 0; k < n; k = k + 1) begin
            rst = (($random(seed) & 1023) < 4);
            if ((($random(seed) & 32'h7fffffff) % 100) >= p_en) en = ~en;
            if ((($random(seed) & 32'h7fffffff) % 100) < p_duty_change) duty = $random(seed);
            settle;
            check("pwm_out", en && (m_cnt < m_dq), pwm_out);
            check("period_start", en && (m_cnt == 0), period_start);
            tick;
            if (rst) begin m_cnt = 0; m_dq = 0; end
            else if (!en) begin m_cnt = 0; m_dq = duty; end
            else begin
                if (m_cnt == 15) m_dq = duty;
                m_cnt = (m_cnt + 1) % 16;
            end
        end
    endtask

    task test_hidden_random;
        begin begin_test("hidden_random"); seed = 8; rst = 1; tick; init_inputs; rst = 0; en = 1;
              random_run(3000, 98, 5); end_test; end
    endtask
    task test_hidden_toggling;
        begin begin_test("hidden_toggling"); seed = 41; rst = 1; tick; init_inputs; rst = 0; en = 1;
              random_run(2000, 85, 20); end_test; end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        init_inputs;
        tick;
        if (should_run("hidden_random")) test_hidden_random;
        if (should_run("hidden_toggling")) test_hidden_toggling;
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
