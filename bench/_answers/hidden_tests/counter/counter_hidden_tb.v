// HIDDEN regression testbench for counter (never shown to the agent). Randomized stimulus
// checked every cycle against a cycle-accurate reference model.
`timescale 1ns/1ps
module counter_hidden_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg        rst, en, up;
    wire [3:0] count;
    wire       wrap;
    integer    seed, k, m_count;
    counter #(.WIDTH(4), .MAX(9)) dut (.clk(clk), .rst(rst), .en(en), .up(up), .count(count), .wrap(wrap));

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

    task init_inputs; begin rst = 1; en = 0; up = 1; m_count = 0; end endtask

    // n random cycles; p_en / p_up are percentages
    task random_run(input integer n, input integer p_en, input integer p_up);
        for (k = 0; k < n; k = k + 1) begin
            rst = (($random(seed) & 255) < 4);
            en  = (($random(seed) & 32'h7fffffff) % 100) < p_en;
            up  = (($random(seed) & 32'h7fffffff) % 100) < p_up;
            settle;
            if (!rst)   // wrap during reset is unspecified (see the counter spec), so it is not checked
                check("wrap", en && (up ? m_count == 9 : m_count == 0), wrap);
            tick;
            if (rst) m_count = 0;
            else if (en) m_count = up ? (m_count == 9 ? 0 : m_count + 1) : (m_count == 0 ? 9 : m_count - 1);
            check("count", m_count, count);
        end
    endtask

    task test_hidden_random;
        begin begin_test("hidden_random"); seed = 11; rst = 1; tick; rst = 0; m_count = 0;
              random_run(3000, 70, 50); end_test; end
    endtask
    task test_hidden_mostly_down;
        begin begin_test("hidden_mostly_down"); seed = 23; rst = 1; tick; rst = 0; m_count = 0;
              random_run(2000, 95, 15); end_test; end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        init_inputs;
        tick;
        if (should_run("hidden_random")) test_hidden_random;
        if (should_run("hidden_mostly_down")) test_hidden_mostly_down;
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
