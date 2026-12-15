// SPDX-License-Identifier: Apache-2.0
// One output-stationary engine. The controller grants exclusive bank ownership.
module npu_tiles #(parameter integer ARRAY_SIZE = 4) (
    input logic clk, rst,
    input logic start, bank,
    input logic sp_bank, ab_we, ab_sel,
    input logic [3:0] ab_idx,
    input logic [31:0] ab_word,
    input logic [5:0] c_idx,
    output logic [31:0] c_word,
    output logic busy, active, done
);
    localparam integer CELLS = ARRAY_SIZE*ARRAY_SIZE;
    logic [8*CELLS-1:0] a [0:1], b [0:1];
    logic [32*CELLS-1:0] c [0:1];
    logic [32*CELLS-1:0] product;
    logic owner, finished;

    // done is a one-cycle capture event even though the array's done is sticky.
    assign done = busy && finished;
    assign c_word = c[sp_bank][32*c_idx +: 32];
    always_ff @(posedge clk) begin
        if (!rst) begin
            owner <= 0;
            busy <= 0;
        end else begin
            if (ab_we && !(busy && owner == sp_bank)) begin
                if (ab_sel) b[sp_bank][32*ab_idx +: 32] <= ab_word;
                else        a[sp_bank][32*ab_idx +: 32] <= ab_word;
            end
            if (start && !busy) begin
                owner <= bank;
                busy <= 1;
            end else if (done) begin
                c[owner] <= product;
                busy <= 0;
            end
        end
    end

    npu_systolic #(.N(ARRAY_SIZE)) array_i (
        .clk(clk), .rst(rst), .start_i(start && !busy),
        .a_i(a[owner]), .b_i(b[owner]), .c_o(product),
        .busy_o(active), .done_o(finished)
    );
endmodule
