// HIDDEN regression testbench for uart_tx (never shown to the agent). Random start pulses (including
// while busy), random bytes and resets; tx/busy/done checked every cycle against a model (4 clocks/bit).
`timescale 1ns/1ps
module uart_tx_hidden_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg        rst, start;
    reg  [7:0] data;
    wire       tx, busy, done;
    integer    seed, k, m_state, m_cnt, m_bit, m_tx, m_done;
    reg  [7:0] m_sh;
    uart_tx #(.CLKS_PER_BIT(4)) dut (.clk(clk), .rst(rst), .start(start), .data(data), .tx(tx), .busy(busy), .done(done));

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

    task init_inputs; begin rst = 1; start = 0; data = 0; m_state = 0; m_cnt = 0; m_bit = 0; m_tx = 1; m_done = 0; m_sh = 0; end endtask

    // states: 0 idle, 1 start, 2 data, 3 stop (mirrors the spec in the visible testbench)
    task step_model;
        begin
            m_done = 0;
            case (m_state)
                0: begin m_cnt = 0; m_bit = 0; if (start) begin m_sh = data; m_tx = 0; m_state = 1; end end
                1: if (m_cnt == 3) begin m_cnt = 0; m_tx = m_sh[0]; m_sh = m_sh >> 1; m_state = 2; end else m_cnt = m_cnt + 1;
                2: if (m_cnt == 3) begin
                       m_cnt = 0;
                       if (m_bit == 7) begin m_tx = 1; m_state = 3; end
                       else begin m_tx = m_sh[0]; m_sh = m_sh >> 1; m_bit = m_bit + 1; end
                   end else m_cnt = m_cnt + 1;
                3: if (m_cnt == 3) begin m_cnt = 0; m_done = 1; m_state = 0; end else m_cnt = m_cnt + 1;
            endcase
        end
    endtask

    task random_run(input integer n, input integer p_start);
        for (k = 0; k < n; k = k + 1) begin
            rst = (($random(seed) & 32'h7fffffff) % 1000) < 2;
            start = (($random(seed) & 32'h7fffffff) % 100) < p_start;
            data = $random(seed);
            settle;
            check("busy", m_state != 0, busy);
            tick;
            if (rst) begin m_state = 0; m_cnt = 0; m_bit = 0; m_tx = 1; m_done = 0; m_sh = 0; end
            else step_model;
            check("tx", m_tx, tx); check("done", m_done, done);
        end
    endtask

    task test_hidden_random;
        begin begin_test("hidden_random"); seed = 17; rst = 1; tick; init_inputs; rst = 0;
              random_run(4000, 10); end_test; end
    endtask
    task test_hidden_back_to_back;
        begin begin_test("hidden_back_to_back"); seed = 61; rst = 1; tick; init_inputs; rst = 0;
              random_run(3000, 70); end_test; end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        init_inputs;
        tick;
        if (should_run("hidden_random")) test_hidden_random;
        if (should_run("hidden_back_to_back")) test_hidden_back_to_back;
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
