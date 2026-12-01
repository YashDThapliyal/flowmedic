// Self-checking testbench for fifo (WIDTH=8, DEPTH=4).
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module fifo_tb;
    reg clk = 0;
    always #5 clk = ~clk;

    reg        rst, wr_en, rd_en;
    reg  [7:0] wr_data;
    wire [7:0] rd_data;
    wire       full, empty;
    wire [2:0] count;
    integer    i;

    fifo #(.WIDTH(8), .DEPTH(4)) dut (
        .clk(clk), .rst(rst), .wr_en(wr_en), .wr_data(wr_data), .rd_en(rd_en),
        .rd_data(rd_data), .full(full), .empty(empty), .count(count)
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
        begin rst = 1; wr_en = 0; rd_en = 0; wr_data = 0; tick; rst = 0; end
    endtask

    // One write per cycle.
    task push(input [7:0] d);
        begin wr_en = 1; wr_data = d; tick; wr_en = 0; end
    endtask

    // One read; checks the value that comes out.
    task pop_expect(input [7:0] d);
        begin rd_en = 1; tick; rd_en = 0; check("rd_data", d, rd_data); end
    endtask

    task test_reset_state;
        begin
            begin_test("reset_state");
            do_reset; push(8'h11); push(8'h22);
            do_reset;
            check("empty", 1, empty);
            check("full", 0, full);
            check("count", 0, count);
            check("rd_data", 0, rd_data);
            end_test;
        end
    endtask

    task test_write_read;
        begin
            begin_test("write_read");
            do_reset;
            push(8'hA1); check("count", 1, count); check("empty", 0, empty);
            push(8'hB2); push(8'hC3);
            check("count", 3, count);
            pop_expect(8'hA1); pop_expect(8'hB2); pop_expect(8'hC3);
            check("empty", 1, empty); check("count", 0, count);
            end_test;
        end
    endtask

    task test_full_flag;
        begin
            begin_test("full_flag");
            do_reset;
            for (i = 0; i < 3; i = i + 1) begin
                push(i[7:0]);
                check("full", 0, full);
            end
            push(8'h03);
            check("full", 1, full); check("count", 4, count);
            pop_expect(8'h00);
            check("full", 0, full); check("count", 3, count);
            end_test;
        end
    endtask

    task test_empty_flag;
        begin
            begin_test("empty_flag");
            do_reset;
            check("empty", 1, empty);
            push(8'h5A);
            check("empty", 0, empty);
            pop_expect(8'h5A);
            check("empty", 1, empty);
            end_test;
        end
    endtask

    task test_wraparound;
        begin
            begin_test("wraparound");
            do_reset;
            // Push and pop 10 values two at a time so both pointers wrap past DEPTH.
            for (i = 0; i < 10; i = i + 2) begin
                push(8'h40 + i[7:0]); push(8'h41 + i[7:0]);
                pop_expect(8'h40 + i[7:0]); pop_expect(8'h41 + i[7:0]);
            end
            for (i = 0; i < 4; i = i + 1) push(8'h80 + i[7:0]);
            check("full", 1, full);
            for (i = 0; i < 4; i = i + 1) pop_expect(8'h80 + i[7:0]);
            check("empty", 1, empty);
            end_test;
        end
    endtask

    task test_overflow_ignored;
        begin
            begin_test("overflow_ignored");
            do_reset;
            for (i = 0; i < 4; i = i + 1) push(8'hE0 + i[7:0]);
            push(8'hFF);                   // FIFO full: must be dropped
            check("count", 4, count); check("full", 1, full);
            for (i = 0; i < 4; i = i + 1) pop_expect(8'hE0 + i[7:0]);
            check("empty", 1, empty);
            end_test;
        end
    endtask

    task test_underflow_ignored;
        begin
            begin_test("underflow_ignored");
            do_reset;
            rd_en = 1; tick; tick; rd_en = 0;   // reads while empty: ignored
            check("count", 0, count); check("empty", 1, empty);
            push(8'h77); push(8'h78);
            pop_expect(8'h77);
            check("count", 1, count);
            pop_expect(8'h78);
            rd_en = 1; tick; rd_en = 0;         // read while empty: rd_data keeps the last value
            check("rd_data", 8'h78, rd_data);
            push(8'h79); tick; tick;            // no read: rd_data must not change
            check("rd_data", 8'h78, rd_data);
            end_test;
        end
    endtask

    task test_simultaneous_rw;
        begin
            begin_test("simultaneous_rw");
            do_reset;
            push(8'h01); push(8'h02);
            wr_en = 1; wr_data = 8'h03; rd_en = 1; tick; wr_en = 0; rd_en = 0;
            check("rd_data", 8'h01, rd_data);
            check("count", 2, count);
            pop_expect(8'h02); pop_expect(8'h03);
            check("empty", 1, empty);
            // Both while empty: the write happens, the read is ignored.
            wr_en = 1; wr_data = 8'h44; rd_en = 1; tick; wr_en = 0; rd_en = 0;
            check("count", 1, count); check("rd_data", 8'h03, rd_data);
            // Both while full: the read happens, the write is dropped.
            push(8'h45); push(8'h46); push(8'h47);
            check("full", 1, full);
            wr_en = 1; wr_data = 8'h99; rd_en = 1; tick; wr_en = 0; rd_en = 0;
            check("rd_data", 8'h44, rd_data); check("count", 4, count);
            pop_expect(8'h45); pop_expect(8'h46); pop_expect(8'h47);
            check("empty", 1, empty);
            end_test;
        end
    endtask

    initial begin
        sel = 0;
        if (!$value$plusargs("TEST=%s", sel)) sel = 0;
        rst = 1; wr_en = 0; rd_en = 0; wr_data = 0;
        tick;
        if (should_run("reset_state"))       test_reset_state;
        if (should_run("write_read"))        test_write_read;
        if (should_run("full_flag"))         test_full_flag;
        if (should_run("empty_flag"))        test_empty_flag;
        if (should_run("wraparound"))        test_wraparound;
        if (should_run("overflow_ignored"))  test_overflow_ignored;
        if (should_run("underflow_ignored")) test_underflow_ignored;
        if (should_run("simultaneous_rw"))   test_simultaneous_rw;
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
