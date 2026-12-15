// SPDX-License-Identifier: Apache-2.0
// RIB control plane. The predicted state checks the entire accepted stream.
// Actual state protects each bank until compute capture or the final B response.
module npu_top #(parameter integer ARRAY_SIZE=4) (
    input logic clk, rst, we_i,
    input logic [31:0] addr_i, data_i,
    output logic [31:0] data_o,
    output logic irq_o, compute_active, dma_active,
    output logic arvalid, awvalid, wvalid, rready, bready,
    output logic [31:0] araddr, awaddr, wdata,
    output logic [7:0] arlen, awlen,
    output logic [2:0] arsize, awsize,
    output logic [1:0] arburst, awburst,
    output logic [3:0] wstrb,
    output logic wlast,
    input logic arready, awready, wready, rvalid, bvalid,
    input logic [31:0] rdata,
    input logic [1:0] rresp, bresp,
    input logic rlast
);
    localparam logic [1:0] LD=0, MAC=1, ST=2, SYNC=3;
    localparam logic [2:0] FREE=0, LOADING=1, READY=2, EXEC=3, RESULT=4, SAVING=5;
    localparam logic [11:0] LAST_AB = 12'(2048-ARRAY_SIZE*ARRAY_SIZE/4);
    localparam logic [11:0] LAST_C = 12'(2048-ARRAY_SIZE*ARRAY_SIZE);
    logic [31:0] fifo [0:7];
    logic [2:0] rd, wr;
    logic [3:0] count;
    logic [2:0] state [0:1], predicted [0:1];
    logic [1:0] mask, pending;
    logic [15:0] token;
    logic [7:0] fault, bad, error;
    logic run, exec_bank, exec_busy, captured, dma_done;
    logic sp_bank, ab_we, ab_sel;
    logic [3:0] ab_idx;
    logic [5:0] c_idx;
    logic [31:0] ab_word, c_word;
    wire [31:0] head=fifo[rd];
    wire [1:0] op=head[31:30];
    wire bank=head[29];
    wire push=we_i && addr_i==32'h108;
    wire [1:0] incoming=data_i[31:30];
    wire dst=data_i[29];
    wire full=count==8;
    wire idle=!dma_active && !exec_busy;
    wire ctrl=we_i && addr_i==32'h100;
    wire recover=ctrl && data_i[1] && idle;
    wire [1:0] ack=(we_i && addr_i==32'h110) ? data_i[1:0] : 0;
    assign irq_o=|(pending & mask);

    always_comb begin
        bad=0;
        if(push) begin
            case(incoming)
                LD: if(data_i[28:22]!=0 || predicted[dst]!=FREE) bad=2;
                    else if({1'b0,data_i[21:11]}>LAST_AB || {1'b0,data_i[10:0]}>LAST_AB) bad=3;
                MAC: if(data_i[28:0]!=0 || predicted[dst]!=READY) bad=2;
                ST: if(data_i[28:11]!=0 || predicted[dst]!=RESULT) bad=2;
                    else if({1'b0,data_i[10:0]}>LAST_C) bad=3;
                SYNC: if(data_i[29:16]!=0 || predicted[0]!=FREE || predicted[1]!=FREE) bad=2;
            endcase
            if(full) bad=1;
        end
        // A corrupted reserved field must never result in a bus transfer.
        if(count!=0 && head[28:22]!=0) bad=2;
        if(dma_done && error!=0) bad=error;
    end

    wire issue=run && count!=0 && fault==0 && bad==0 && !ctrl;
    wire launch_dma=issue && !dma_active &&
        ((op==LD && state[bank]==FREE) || (op==ST && state[bank]==RESULT));
    wire launch_mac=issue && !exec_busy && op==MAC && state[bank]==READY;
    wire fence=issue && op==SYNC && idle && state[0]==FREE && state[1]==FREE;
    wire pop=launch_dma || launch_mac || fence;
    wire accept=push && bad==0 && fault==0;
    always_comb begin
        case(addr_i)
            32'h100: data_o={31'd0,run};
            32'h104: data_o={18'd0,state[1],state[0],fault!=0,exec_busy,dma_active,full,count};
            32'h10c: data_o={30'd0,mask};
            32'h110: data_o={30'd0,pending};
            32'h114: data_o={16'd0,token};
            32'h118: data_o={24'd0,fault};
            32'h11c: data_o=ARRAY_SIZE;
            default: data_o=0;
        endcase
    end
    always_ff @(posedge clk) begin
        if(!rst || recover) begin
            count<=0; rd<=0; wr<=0; mask<=0; pending<=0; token<=0; fault<=0;
            run<=0; exec_bank<=0;
            for(integer i=0;i<2;i++) begin state[i]<=FREE; predicted[i]<=FREE; end
        end else begin
            if(ctrl && !data_i[1]) run<=data_i[0];
            if(we_i && addr_i==32'h10c) mask<=data_i[1:0];
            if(fault==0 && bad!=0) fault<=bad;
            pending<=(pending & ~ack) | {fault==0 && bad!=0,fence};
            if(fence) token<=head[15:0];
            if(accept) begin
                fifo[wr]<=data_i;
                wr<=wr+1'b1;
                if(incoming!=SYNC) predicted[dst]<=(incoming==LD)?READY:((incoming==MAC)?RESULT:FREE);
            end
            if(pop) rd<=rd+1'b1;
            if(accept!=pop) count<=accept ? count+1'b1 : count-1'b1;
            if(launch_dma) state[bank]<=op==LD ? LOADING : SAVING;
            if(launch_mac) begin state[bank]<=EXEC; exec_bank<=bank; end
            if(captured) state[exec_bank]<=RESULT;
            if(dma_done && error==0) state[sp_bank]<=state[sp_bank]==LOADING ? READY : FREE;
        end
    end

    npu_dma32 #(.ARRAY_SIZE(ARRAY_SIZE)) dma (
        .start(launch_dma), .store(op==ST), .x(head[21:11]), .y(head[10:0]),
        .busy(dma_active), .done(dma_done), .*
    );
    npu_tiles #(.ARRAY_SIZE(ARRAY_SIZE)) tiles (
        .start(launch_mac), .busy(exec_busy), .active(compute_active), .done(captured), .*
    );
endmodule
