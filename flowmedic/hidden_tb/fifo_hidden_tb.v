// HIDDEN regression testbench for fifo (never shown to the agent). Random reads/writes checked
// every cycle against a queue model (DEPTH=4).
`timescale 1ns/1ps
module fifo_hidden_tb;
    reg clk = 0;
    always #5 clk = ~clk;
    reg        rst, wr_en, rd_en;
    reg  [7:0] wr_data;
    wire [7:0] rd_data;
    wire       full, empty;
    wire [2:0] count;
    integer    seed, k, head, tail, cnt, do_w, do_r;
    reg  [7:0] q [0:3];
    reg  [7:0] m_rd;
    fifo #(.WIDTH(8), .DEPTH(4)) dut (.clk(clk), .rst(rst), .wr_en(wr_en), .wr_data(wr_data), .rd_en(rd_en),
        .rd_data(rd_data), .full(full), .empty(empty), .count(count));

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

    task init_inputs; begin rst = 1; wr_en = 0; rd_en = 0; wr_data = 0; head = 0; tail = 0; cnt = 0; m_rd = 0; end endtask

    task random_run(input integer n, input integer p_wr, input integer p_rd);
        for (k = 0; k < n; k = k + 1) begin
            rst = (($random(seed) & 255) < 3);
            wr_en = (($random(seed) & 32'h7fffffff) % 100) < p_wr;
            rd_en = (($random(seed) & 32'h7fffffff) % 100) < p_rd;
            wr_data = $random(seed);
            settle;
            check("full", cnt == 4, full); check("empty", cnt == 0, empty); check("count", cnt, count);
            tick;
            if (rst) begin head = 0; tail = 0; cnt = 0; m_rd = 0; end
            else begin
                do_w = wr_en && cnt != 4;
                do_r = rd_en && cnt != 0;
                if (do_r) begin m_rd = q[head]; head = (head + 1) % 4; end
                if (do_w) begin q[tail] = wr_data; tail = (tail + 1) % 4; end
                cnt = cnt + do_w - do_r;
            end
            check("rd_data", m_rd, rd_data);
        end
    endtask

    task test_hidden_random;
        begin begin_test("hidden_random"); seed = 5; rst = 1; tick; init_inputs; rst = 0;
              random_run(3000, 50, 50); end_test; end
    endtask
    task test_hidden_write_heavy;
        begin begin_test("hidden_write_heavy"); seed = 77; rst = 1; tick; init_inputs; rst = 0;
              random_run(2000, 80, 30); end_test; end
    endtask
    task test_hidden_read_heavy;
        begin begin_test("hidden_read_heavy"); seed = 91; rst = 1; tick; init_inputs; rst = 0;
              random_run(2000, 35, 85); end_test; end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        init_inputs;
        tick;
        if (should_run("hidden_random")) test_hidden_random;
        if (should_run("hidden_write_heavy")) test_hidden_write_heavy;
        if (should_run("hidden_read_heavy")) test_hidden_read_heavy;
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
