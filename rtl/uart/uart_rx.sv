// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

`include "uart_h.svh"

module uart_rx (
    input logic clk,
    input logic rstN,
    input logic rxd,
    output logic [7:0] dout,
    output logic valid
);

    import uart_h::*;

    timeunit 1ns; timeprecision 1ps;

    uart_st_t st, next_st;

    logic [7:0] dout_reg;

    logic parity;

    assign parity = ^dout_reg;

    // State transition
    always_ff @(posedge clk) begin
        if (!rstN) begin
            st <= ST_IDLE;
        end else begin
            st <= next_st;
        end
    end

    // Next state logic
    always_comb begin
        case (st)
            ST_IDLE: begin
                next_st = (rxd) ? ST_IDLE : ST_START;
            end
            ST_START: begin
                next_st = ST_BIT0;
            end
            ST_BIT0: begin
                next_st = ST_BIT1;
            end
            ST_BIT1: begin
                next_st = ST_BIT2;
            end
            ST_BIT2: begin
                next_st = ST_BIT3;
            end
            ST_BIT3: begin
                next_st = ST_BIT4;
            end
            ST_BIT4: begin
                next_st = ST_BIT5;
            end
            ST_BIT5: begin
                next_st = ST_BIT6;
            end
            ST_BIT6: begin
                next_st = ST_BIT7;
            end
            ST_BIT7: begin
                next_st = ST_PARITY;
            end
            ST_PARITY: begin
                next_st = (parity) ? ST_STOP : ST_IDLE;
            end
            ST_STOP: begin
                next_st = (rxd) ? ST_IDLE : ST_START;
            end
            default: begin
                next_st = ST_IDLE;
            end
        endcase
    end

    always_ff @(posedge clk) begin
        case (st)
            ST_BIT0: dout_reg[0] <= rxd;
            ST_BIT1: dout_reg[1] <= rxd;
            ST_BIT2: dout_reg[2] <= rxd;
            ST_BIT3: dout_reg[3] <= rxd;
            ST_BIT4: dout_reg[4] <= rxd;
            ST_BIT5: dout_reg[5] <= rxd;
            ST_BIT6: dout_reg[6] <= rxd;
            ST_BIT7: dout_reg[7] <= rxd;
            default: dout_reg <= '0;
        endcase
    end

    // Output logic
    always_comb begin
        dout = dout_reg;

        case (st)
            ST_IDLE: begin
                valid = 1'b0;
            end
            ST_START: begin
                valid = 1'b0;
            end
            ST_BIT0: begin
                valid = 1'b0;
            end
            ST_BIT1: begin
                valid = 1'b0;
            end
            ST_BIT2: begin
                valid = 1'b0;
            end
            ST_BIT3: begin
                valid = 1'b0;
            end
            ST_BIT4: begin
                valid = 1'b0;
            end
            ST_BIT5: begin
                valid = 1'b0;
            end
            ST_BIT6: begin
                valid = 1'b0;
            end
            ST_BIT7: begin
                valid = 1'b0;
            end
            ST_PARITY: begin
                valid = 1'b0;
            end
            ST_STOP: begin
                valid = 1'b1;
            end
            default: begin
                valid = 1'b0;
            end
        endcase
    end

endmodule : uart_rx
