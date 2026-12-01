// Self-checking testbench for uart_tx (CLKS_PER_BIT=4).
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module uart_tx_tb;
    reg clk = 0;
    always #5 clk = ~clk;

    reg        rst, start;
    reg  [7:0] data;
    wire       tx, busy, done;
    integer    i, k;

    uart_tx #(.CLKS_PER_BIT(4)) dut (
        .clk(clk), .rst(rst), .start(start), .data(data), .tx(tx), .busy(busy), .done(done)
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
        #100000;
        $display("TEST %0s FAIL: timeout expected done got hang at cycle %0d", cur, cycle);
        $display("TESTS FAILED: %0d", failures + 1);
        $fatal(1);
    end
    // -----------------------------------------------------------------------------

    task tick; @(negedge clk); endtask   // inputs change and outputs are checked at negedge
    task settle; #1; endtask             // let combinational outputs update after an input change

    task do_reset;
        begin rst = 1; start = 0; data = 0; tick; rst = 0; end
    endtask

    // Pulse start with byte d, then sample tx in the middle of every bit (4 cycles per bit).
    // Frame: start bit (0), d[0]..d[7], stop bit (1). Ends one cycle after the stop bit,
    // where `done` must be high and `busy` low.
    task send_and_check(input [7:0] d);
        begin
            start = 1; data = d; tick;
            start = 0; data = ~d;            // the byte must already be latched
            tick;                            // cycle 2 of the start bit
            check("tx", 0, tx); check("busy", 1, busy);
            for (k = 0; k < 8; k = k + 1) begin
                repeat (4) tick;
                check("tx", d[k], tx);
                check("busy", 1, busy);
                check("done", 0, done);
            end
            repeat (4) tick;                 // stop bit
            check("tx", 1, tx); check("busy", 1, busy);
            repeat (3) tick;                 // first cycle after the frame
            check("done", 1, done); check("busy", 0, busy); check("tx", 1, tx);
        end
    endtask

    task test_reset_idle;
        begin
            begin_test("reset_idle");
            do_reset;
            check("tx", 1, tx); check("busy", 0, busy); check("done", 0, done);
            repeat (5) begin tick; check("tx", 1, tx); check("busy", 0, busy); end
            end_test;
        end
    endtask

    task test_send_a5;
        begin begin_test("send_a5"); do_reset; send_and_check(8'hA5); end_test; end
    endtask

    task test_send_zero;
        begin begin_test("send_zero"); do_reset; send_and_check(8'h00); end_test; end
    endtask

    task test_send_ones;
        begin begin_test("send_ones"); do_reset; send_and_check(8'hFF); end_test; end
    endtask

    task test_busy_flag;
        begin
            begin_test("busy_flag");
            do_reset;
            start = 1; data = 8'h3C; tick; start = 0;
            // 10 bits x 4 cycles: busy for the whole frame (39 more cycles after this one).
            for (i = 0; i < 39; i = i + 1) begin
                check("busy", 1, busy);
                tick;
            end
            check("busy", 1, busy);
            tick;
            check("busy", 0, busy);
            end_test;
        end
    endtask

    task test_done_pulse;
        begin
            begin_test("done_pulse");
            do_reset;
            send_and_check(8'h81);
            tick;
            check("done", 0, done);           // exactly one cycle wide
            repeat (3) begin tick; check("done", 0, done); check("tx", 1, tx); end
            end_test;
        end
    endtask

    task test_back_to_back;
        begin
            begin_test("back_to_back");
            do_reset;
            send_and_check(8'h5A);
            send_and_check(8'hC3);            // start again right after done
            end_test;
        end
    endtask

    task test_start_ignored_while_busy;
        begin
            begin_test("start_ignored_while_busy");
            do_reset;
            start = 1; data = 8'h96; tick; start = 0; data = 8'h00;
            tick; check("tx", 0, tx);
            for (k = 0; k < 8; k = k + 1) begin
                if (k == 3) begin start = 1; data = 8'hFF; end   // must be ignored
                repeat (4) tick;
                start = 0;
                check("tx", k == 0 ? 0 : (8'h96 >> k) & 1, tx);
            end
            repeat (4) tick; check("tx", 1, tx);
            repeat (3) tick; check("done", 1, done);
            repeat (6) begin tick; check("busy", 0, busy); check("tx", 1, tx); end
            end_test;
        end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        rst = 1; start = 0; data = 0;
        tick;
        if (should_run("reset_idle"))               test_reset_idle;
        if (should_run("send_a5"))                  test_send_a5;
        if (should_run("send_zero"))                test_send_zero;
        if (should_run("send_ones"))                test_send_ones;
        if (should_run("busy_flag"))                test_busy_flag;
        if (should_run("done_pulse"))               test_done_pulse;
        if (should_run("back_to_back"))             test_back_to_back;
        if (should_run("start_ignored_while_busy")) test_start_ignored_while_busy;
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
