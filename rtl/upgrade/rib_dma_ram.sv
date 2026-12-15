// SPDX-License-Identifier: Apache-2.0
module rib_dma_ram (
    input logic clk, rst, we_i,
    input logic [31:0] addr_i, data_i,
    output logic [31:0] data_o,
    input logic mem_en, mem_we,
    input logic [11:0] mem_idx,
    input logic [31:0] mem_wdata,
    output logic [31:0] mem_rdata
);
    logic [31:0] _ram [0:4095];
    // Low address bits select lanes in TinyRISC-V EX (SB/SH read-modify-write).
    wire [1:0] unused_lane = addr_i[1:0];
    wire mapped=addr_i[31:14]==0;
    assign data_o=(rst && mapped) ? _ram[addr_i[13:2]] : 0;
    assign mem_rdata=mem_en ? _ram[mem_idx] : 0;
    always_ff @(posedge clk) begin
        if(rst && mem_en && mem_we) _ram[mem_idx]<=mem_wdata;
        if(rst && mapped && we_i) _ram[addr_i[13:2]]<=data_i;
    end
endmodule
