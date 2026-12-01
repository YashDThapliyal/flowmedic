// Self-checking scoreboard testbench for stream_pipe.
// Scoreboard testbench: drives a random byte stream with random output backpressure and
// checks every output transaction against a transaction-level reference model. Failures
// are reported end to end only ("transaction N output mismatch"), like a real scoreboard.
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <what> ... at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module stream_pipe_tb;
    reg clk = 0;
    always #5 clk = ~clk;

    reg         rst, in_valid, out_ready;
    reg  [7:0]  in_data;
    wire        in_ready, out_valid;
    wire [15:0] out_data;
    wire [2:0]  level;

    stream_pipe dut (
        .clk(clk), .rst(rst), .in_valid(in_valid), .in_data(in_data), .in_ready(in_ready),
        .out_valid(out_valid), .out_data(out_data), .out_ready(out_ready), .level(level)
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
        #5000000;
        $display("TEST %0s FAIL: timeout expected done got hang at cycle %0d", cur, cycle);
        $display("TESTS FAILED: %0d", failures + 1);
        $fatal(1);
    end
    // -----------------------------------------------------------------------------

    task tick; @(negedge clk); endtask   // inputs change and outputs are checked at negedge
    task settle; #1; endtask             // let combinational outputs update after an input change

    // ---- scoreboard: inputs accepted, outputs received, reference model state
    reg  [7:0] q [0:4095];
    integer    n_in, n_out, seed, k, p_valid, p_ready;
    reg  [7:0] m_key, m_res, m_a;
    reg  [6:0] m_seq;
    integer    m_idx;
    reg        m_carry, m_zero;
    reg  [8:0] m_wide;
    reg [15:0] m_exp;

    task model_reset; begin n_in = 0; n_out = 0; m_key = 8'h5A; m_seq = 0; m_idx = 0; end endtask

    task model_next;   // expected output for the next accepted input
        begin
            m_a = q[n_out];
            m_carry = 0;
            case (m_idx)
                0: begin m_wide = {1'b0, m_a} + {1'b0, m_key}; m_res = m_wide[7:0]; m_carry = m_wide[8]; end
                1: begin m_wide = {1'b0, m_a} - {1'b0, m_key}; m_res = m_wide[7:0]; m_carry = m_wide[8]; end
                2: m_res = m_a ^ m_key;
                3: m_res = m_a << m_key[2:0];
                4: m_res = m_a >> m_key[2:0];
                default: m_res = m_a & m_key;
            endcase
            m_zero = (m_res == 0);
            m_exp = {m_seq, m_zero, m_res};
            m_key = (m_idx == 5) ? (m_res ^ 8'hA5) : (m_res + {7'd0, m_carry});
            m_seq = m_seq + 1;
            m_idx = (m_idx == 5) ? 0 : m_idx + 1;
        end
    endtask

    always @(posedge clk) begin
        if (rst) begin
            model_reset;
        end else begin
            if (in_valid && in_ready) begin q[n_in] = in_data; n_in = n_in + 1; end
            if (out_valid && out_ready) begin
                if (n_out >= n_in) begin
                    if (!cur_failed) begin
                        $display("TEST %0s FAIL: transaction %0d output received but no input is pending at cycle %0d",
                                 cur, n_out, cycle);
                        cur_failed = 1;
                    end
                end else begin
                    model_next;
                    if (out_data !== m_exp && !cur_failed) begin
                        $display("TEST %0s FAIL: transaction %0d output mismatch (expected %h got %h) at cycle %0d",
                                 cur, n_out, m_exp, out_data, cycle);
                        cur_failed = 1;
                    end
                end
                n_out = n_out + 1;
            end
        end
    end

    task do_reset; begin rst = 1; in_valid = 0; out_ready = 1; in_data = 0; tick; tick; rst = 0; end endtask

    // Send n bytes with valid probability p_valid% and ready probability p_ready%, then drain.
    task stream(input integer n);
        integer sent, wait_cycles;
        begin
            sent = 0;
            while (sent < n) begin
                in_valid = (($random(seed) & 32'h7fffffff) % 100) < p_valid;
                in_data = $random(seed);
                out_ready = (($random(seed) & 32'h7fffffff) % 100) < p_ready;
                @(posedge clk);
                if (in_valid && in_ready) sent = sent + 1;
                @(negedge clk);
            end
            in_valid = 0;
            wait_cycles = 0;
            while (n_out < n_in && wait_cycles < 2000) begin
                out_ready = (($random(seed) & 32'h7fffffff) % 100) < p_ready || p_ready == 0;
                tick; wait_cycles = wait_cycles + 1;
            end
            out_ready = 1; repeat (8) tick;
            if (n_out != n_in && !cur_failed) begin
                $display("TEST %0s FAIL: transaction count mismatch (sent %0d, received %0d) at cycle %0d",
                         cur, n_in, n_out, cycle);
                cur_failed = 1;
            end
        end
    endtask

    task test_single_bytes;
        begin
            begin_test("single_bytes");
            do_reset; seed = 1; p_valid = 15; p_ready = 100; stream(12);
            end_test;
        end
    endtask

    task test_burst;
        begin
            begin_test("burst");
            do_reset; seed = 2; p_valid = 100; p_ready = 100; stream(40);
            end_test;
        end
    endtask

    task test_backpressure;
        begin
            begin_test("backpressure");
            do_reset; seed = 3; p_valid = 90; p_ready = 30; stream(60);
            end_test;
        end
    endtask

    task test_long_stream;
        begin
            begin_test("long_stream");
            do_reset; seed = 4; p_valid = 70; p_ready = 60; stream(800);
            end_test;
        end
    endtask

    task test_reset_mid_stream;
        begin
            begin_test("reset_mid_stream");
            do_reset; seed = 5; p_valid = 80; p_ready = 80; stream(20);
            do_reset; stream(20);
            end_test;
        end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        rst = 1; in_valid = 0; out_ready = 1; in_data = 0; model_reset;
        tick;
        if (should_run("single_bytes")) test_single_bytes;
        if (should_run("burst")) test_burst;
        if (should_run("backpressure")) test_backpressure;
        if (should_run("long_stream")) test_long_stream;
        if (should_run("reset_mid_stream")) test_reset_mid_stream;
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
