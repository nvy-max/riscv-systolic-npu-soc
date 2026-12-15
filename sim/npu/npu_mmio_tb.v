`timescale 1ns/1ps

module npu_mmio_tb #(
    parameter N = 4,
    parameter TEST_CASES = 100
);
    localparam CELLS = N * N;
    localparam PACKED_WORDS = (CELLS + 3) / 4;
    localparam [31:0] LAST_WORD_MASK = 32'hffff_ffff >> (8 * (4 * PACKED_WORDS - CELLS));
    localparam LATENCY = 3 * N - 2;
    localparam CTRL = 32'h0000_0000;
    localparam STATUS = 32'h0000_0004;
    localparam BASE_A = 32'h0000_1000;
    localparam BASE_B = 32'h0000_2000;
    localparam BASE_C = 32'h0000_3000;

    reg clk = 1'b0;
    reg rst = 1'b0;
    reg [31:0] addr_i = 32'd0;
    reg [31:0] data_i = 32'd0;
    reg we_i = 1'b0;
    wire [31:0] data_o;

    reg [31:0] vectors [0:TEST_CASES * 2 * PACKED_WORDS - 1];
    string vector_path;
    string result_path;
    integer output_file;
    integer case_id;
    integer word_id;
    integer vector_offset;
    integer cycle_id;

    npu_mmio #(.N(N)) dut (
        .clk(clk), .rst(rst), .addr_i(addr_i), .data_i(data_i),
        .we_i(we_i), .data_o(data_o)
    );

    always #5 clk = ~clk;

    task automatic write_word;
        input [31:0] address;
        input [31:0] value;
        begin
            @(negedge clk);
            addr_i = address;
            data_i = value;
            we_i = 1'b1;
            @(posedge clk);
            #1;
            we_i = 1'b0;
        end
    endtask

    task automatic expect_word;
        input [31:0] address;
        input [31:0] expected;
        begin
            addr_i = address;
            #1;
            if (data_o !== expected)
                $fatal(1, "N=%0d case=%0d compute_cycle=%0d addr=%08x got=%08x expected=%08x",
                       N, case_id, cycle_id, address, data_o, expected);
        end
    endtask

    initial begin
        if (!$value$plusargs("vectors=%s", vector_path) || !$value$plusargs("results=%s", result_path))
            $fatal(1, "Provide +vectors=<hex-path> and +results=<hex-path>");
        $readmemh(vector_path, vectors);
        output_file = $fopen(result_path, "w");
        if (!output_file)
            $fatal(1, "Could not open %s", result_path);

        repeat (3) @(negedge clk);
        rst = 1'b1;
        case_id = 0;
        cycle_id = 0;
        expect_word(STATUS, 32'd0);
        expect_word(BASE_C, 32'd0);
        write_word(STATUS, 32'hffff_ffff);
        expect_word(STATUS, 32'd0);

        for (case_id = 0; case_id < TEST_CASES; case_id = case_id + 1) begin
            cycle_id = 0;
            vector_offset = case_id * 2 * PACKED_WORDS;
            for (word_id = 0; word_id < PACKED_WORDS; word_id = word_id + 1) begin
                write_word(BASE_A + 4 * word_id, vectors[vector_offset + word_id]);
                write_word(BASE_B + 4 * word_id, vectors[vector_offset + PACKED_WORDS + word_id]);
            end

            write_word(BASE_A + 2, ~vectors[vector_offset]);
            write_word(BASE_B + 4 * PACKED_WORDS, 32'hffff_ffff);
            write_word(CTRL, 32'd1);
            expect_word(STATUS, 32'd1);
            expect_word(BASE_C, 32'd0);

            for (cycle_id = 1; cycle_id <= LATENCY; cycle_id = cycle_id + 1) begin
                @(negedge clk);
                // Try to change both operands and restart while computation is active.
                case (cycle_id)
                    1: begin
                        addr_i = BASE_A;
                        data_i = ~vectors[vector_offset];
                        we_i = 1'b1;
                    end
                    2: begin
                        addr_i = BASE_B;
                        data_i = ~vectors[vector_offset + PACKED_WORDS];
                        we_i = 1'b1;
                    end
                    3: begin
                        addr_i = CTRL;
                        data_i = 32'd1;
                        we_i = 1'b1;
                    end
                    default: we_i = 1'b0;
                endcase
                @(posedge clk);
                #1;
                we_i = 1'b0;
                expect_word(STATUS, cycle_id == LATENCY ? 32'd2 : 32'd1);
            end

            write_word(CTRL, 32'hffff_fffe);
            write_word(BASE_C, 32'hdeaf_beef);
            expect_word(STATUS, 32'd2);
            for (word_id = 0; word_id < PACKED_WORDS; word_id = word_id + 1) begin
                expect_word(BASE_A + 4 * word_id, vectors[vector_offset + word_id] &
                    (word_id == PACKED_WORDS - 1 ? LAST_WORD_MASK : 32'hffff_ffff));
                expect_word(BASE_B + 4 * word_id, vectors[vector_offset + PACKED_WORDS + word_id] &
                    (word_id == PACKED_WORDS - 1 ? LAST_WORD_MASK : 32'hffff_ffff));
            end
            expect_word(BASE_C + 2, 32'd0);
            expect_word(BASE_C + 4 * CELLS, 32'd0);
            expect_word(32'h0000_4000, 32'd0);

            for (word_id = 0; word_id < CELLS; word_id = word_id + 1) begin
                addr_i = BASE_C + 4 * word_id;
                #1;
                if (^data_o === 1'bx)
                    $fatal(1, "N=%0d case=%0d C[%0d] contains X/Z", N, case_id, word_id);
                $fdisplay(output_file, "%08x", data_o);
            end
        end

        $fclose(output_file);
        $display("NPU_MMIO_PASS: N=%0d cases=%0d compute_clocks=%0d", N, TEST_CASES, LATENCY);
        $finish;
    end
endmodule
