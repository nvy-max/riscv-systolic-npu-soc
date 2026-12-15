// SPDX-License-Identifier: Apache-2.0

module npu_mmio #(
    parameter integer N = 4
)(
    input wire clk,
    input wire rst,
    input wire [31:0] addr_i,
    input wire [31:0] data_i,
    input wire we_i,
    output reg [31:0] data_o
);

    localparam integer RESULT_WORDS = N*N;
    localparam integer OPERAND_WORDS = (RESULT_WORDS + 3) / 4;
    localparam integer LAST_OPERAND_WORD = OPERAND_WORDS - 1;
    localparam [31:0] LAST_WORD_MASK = 32'hffffffff >> (8*(4*OPERAND_WORDS - RESULT_WORDS));

    localparam [31:0] CONTROL = 32'h0000_0000;
    localparam [31:0] STATUS = 32'h0000_0004;
    localparam [19:0] A_WINDOW = 20'h00001;
    localparam [19:0] B_WINDOW = 20'h00002;
    localparam [19:0] C_WINDOW = 20'h00003;

    reg [32*OPERAND_WORDS-1:0] matrix_a;
    reg [32*OPERAND_WORDS-1:0] matrix_b;
    wire [32*RESULT_WORDS-1:0] matrix_c;
    wire busy;
    wire done;
    wire start = we_i && addr_i == CONTROL && data_i[0];

    wire aligned = addr_i[1:0] == 2'b00;
    wire [9:0] word_address = addr_i[11:2];
    wire operand_in_range = {1'b0, word_address} < OPERAND_WORDS[10:0];
    wire result_in_range = {1'b0, word_address} < RESULT_WORDS[10:0];
    wire a_select = aligned && operand_in_range && addr_i[31:12] == A_WINDOW;
    wire b_select = aligned && operand_in_range && addr_i[31:12] == B_WINDOW;
    wire c_select = aligned && result_in_range && addr_i[31:12] == C_WINDOW;
    wire [31:0] operand_data = word_address == LAST_OPERAND_WORD[9:0]
                             ? data_i & LAST_WORD_MASK : data_i;

    always @(posedge clk) begin
        if (!rst) begin
            matrix_a <= 0;
            matrix_b <= 0;
        end else if (we_i && !busy) begin
            if (a_select)
                matrix_a[32*word_address +: 32] <= operand_data;
            if (b_select)
                matrix_b[32*word_address +: 32] <= operand_data;
        end
    end

    // Exactly one read value per evaluation avoids transient values on the RIB.
    always @(*) begin
        if (!rst)
            data_o = 32'd0;
        else if (addr_i == STATUS)
            data_o = {30'd0, done, busy};
        else if (a_select)
            data_o = matrix_a[32*word_address +: 32];
        else if (b_select)
            data_o = matrix_b[32*word_address +: 32];
        else if (c_select && done)
            data_o = matrix_c[32*word_address +: 32];
        else
            data_o = 32'd0;
    end

    npu_systolic #(.N(N)) u_array (
        .clk(clk),
        .rst(rst),
        .start_i(start),
        .a_i(matrix_a[8*RESULT_WORDS-1:0]),
        .b_i(matrix_b[8*RESULT_WORDS-1:0]),
        .c_o(matrix_c),
        .busy_o(busy),
        .done_o(done)
    );
endmodule
