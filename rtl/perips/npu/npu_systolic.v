// SPDX-License-Identifier: Apache-2.0

// Output-stationary array. Flat matrix ports are row-major, element zero at bit zero.
module npu_systolic #(
    parameter integer N = 4  // Supported tile dimensions: 1 through 32.
)(
    input wire clk,
    input wire rst,
    input wire start_i,
    input wire [8*N*N-1:0] a_i,
    input wire [8*N*N-1:0] b_i,
    output wire [32*N*N-1:0] c_o,
    output reg busy_o,
    output reg done_o
);

    localparam integer LAST_CYCLE = 3*N - 3;
    localparam integer CYCLE_BITS = (N == 1) ? 1 : $clog2(LAST_CYCLE + 1);
    localparam integer INDEX_BITS = (N == 1) ? 1 : $clog2(N);

    reg [CYCLE_BITS-1:0] cycle_index;
    wire [31:0] step = {{(32-CYCLE_BITS){1'b0}}, cycle_index};
    wire accept_start = start_i && !busy_o;

    always @(posedge clk) begin
        if (!rst) begin
            cycle_index <= 0;
            busy_o <= 1'b0;
            done_o <= 1'b0;
        end else if (accept_start) begin
            cycle_index <= 0;
            busy_o <= 1'b1;
            done_o <= 1'b0;
        end else if (busy_o) begin
            if (cycle_index == LAST_CYCLE[CYCLE_BITS-1:0]) begin
                busy_o <= 1'b0;
                done_o <= 1'b1;
            end else begin
                cycle_index <= cycle_index + 1'b1;
            end
        end
    end

    wire signed [7:0] east_data [0:N*N-1];
    wire signed [7:0] south_data [0:N*N-1];
    wire [N*N-1:0] east_valid;
    wire [N*N-1:0] south_valid;

    genvar row, col, k;
    generate
        for (row = 0; row < N; row = row + 1) begin : gen_rows
            for (col = 0; col < N; col = col + 1) begin : gen_cols
                localparam integer CELL = row*N + col;
                wire signed [7:0] a_in;
                wire signed [7:0] b_in;
                wire a_valid;
                wire b_valid;
                reg signed [7:0] a_forward;
                reg signed [7:0] b_forward;
                reg a_forward_valid;
                reg b_forward_valid;
                reg signed [31:0] accumulator;

                // Inject A[row,k] at step k+row on the west edge.
                if (col == 0) begin : gen_a_input
                    wire [8*N-1:0] a_row = a_i[8*row*N +: 8*N];
                    // Unsigned underflow also fails the range check before the row starts.
                    wire [31:0] row_step = step - row;
                    assign a_valid = row_step < N;
                    assign a_in = a_valid ? a_row[8*row_step[INDEX_BITS-1:0] +: 8] : 8'sd0;
                end else begin : gen_a_forward
                    assign a_valid = east_valid[CELL-1];
                    assign a_in = east_data[CELL-1];
                end

                // Inject B[k,col] at step k+col on the north edge.
                if (row == 0) begin : gen_b_input
                    wire [8*N-1:0] b_column;
                    for (k = 0; k < N; k = k + 1) begin : gen_column_bytes
                        assign b_column[8*k +: 8] = b_i[8*(k*N+col) +: 8];
                    end
                    wire [31:0] col_step = step - col;
                    assign b_valid = col_step < N;
                    assign b_in = b_valid ? b_column[8*col_step[INDEX_BITS-1:0] +: 8] : 8'sd0;
                end else begin : gen_b_forward
                    assign b_valid = south_valid[CELL-N];
                    assign b_in = south_data[CELL-N];
                end

                wire signed [15:0] product = a_in * b_in;
                wire signed [31:0] extended_product = {{16{product[15]}}, product};

                // After row+col hops the same k reaches both inputs to this PE.
                always @(posedge clk) begin
                    if (!rst || accept_start) begin
                        a_forward <= 0;
                        b_forward <= 0;
                        a_forward_valid <= 1'b0;
                        b_forward_valid <= 1'b0;
                        accumulator <= 0;
                    end else if (busy_o) begin
                        a_forward <= a_in;
                        b_forward <= b_in;
                        a_forward_valid <= a_valid;
                        b_forward_valid <= b_valid;
                        if (a_valid && b_valid)
                            accumulator <= accumulator + extended_product;
                    end
                end

                assign east_data[CELL] = a_forward;
                assign east_valid[CELL] = a_forward_valid;
                assign south_data[CELL] = b_forward;
                assign south_valid[CELL] = b_forward_valid;
                assign c_o[32*CELL +: 32] = accumulator;
            end
        end
    endgenerate
endmodule
