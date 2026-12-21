// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

`include "uart_h.svh"


module uart_tx
    import uart_h::*;
(
    input logic clk,
    input logic rstN,
    input logic enable,
    input logic [7:0] din,
    input logic valid,
    input uart_parity_t parity,
    output logic ready,
    output logic txd
);

    timeunit 1ns; timeprecision 1ps;

    uart_st_t st, next_state;

    logic [7:0] din_reg;
    uart_parity_t parity_reg;
    logic parity_bit;
    logic [3:0] clock_counter;

    assign parity_bit = ^din_reg;

    // Register input signals on valid: din and parity
    always_ff @(posedge clk) begin
        if (valid & ready & enable) begin
            din_reg <= din;
            parity_reg <= parity;
        end else begin
            din_reg <= din_reg;
            parity_reg <= parity_reg;
        end
    end

    // State transition
    always_ff @(posedge clk) begin
        if (!rstN) begin
            st <= ST_IDLE;
            clock_counter <= '0;
        end else begin
            st <= (clock_counter == '1 || st == ST_IDLE) ? next_state : st;
            clock_counter <= (st != ST_IDLE) ? clock_counter + 1 : '0;
        end
    end

    // Next state logic
    always_comb begin
        case (st)
            ST_IDLE: begin
                next_state = (valid & enable) ? ST_START : ST_IDLE;
            end
            ST_START: begin
                next_state = ST_BIT0;
            end
            ST_BIT0: begin
                next_state = ST_BIT1;
            end
            ST_BIT1: begin
                next_state = ST_BIT2;
            end
            ST_BIT2: begin
                next_state = ST_BIT3;
            end
            ST_BIT3: begin
                next_state = ST_BIT4;
            end
            ST_BIT4: begin
                next_state = ST_BIT5;
            end
            ST_BIT5: begin
                next_state = ST_BIT6;
            end
            ST_BIT6: begin
                next_state = ST_BIT7;
            end
            ST_BIT7: begin
                next_state = (parity_reg != UART_PARITY_NONE) ? ST_PARITY : ST_STOP;
            end
            ST_PARITY: begin
                next_state = ST_STOP;
            end
            ST_STOP: begin
                next_state = (valid & enable) ? ST_START : ST_IDLE;
            end
            default: begin
                next_state = ST_IDLE;
            end
        endcase
    end

    // Output
    always_comb begin
        case (st)
            ST_IDLE: begin
                ready = 1'b1;
                txd   = 1'b1;
            end
            ST_START: begin
                ready = 1'b0;
                txd   = 1'b0;
            end
            ST_BIT0: begin
                ready = 1'b0;
                txd   = din_reg[0];
            end
            ST_BIT1: begin
                ready = 1'b0;
                txd   = din_reg[1];
            end
            ST_BIT2: begin
                ready = 1'b0;
                txd   = din_reg[2];
            end
            ST_BIT3: begin
                ready = 1'b0;
                txd   = din_reg[3];
            end
            ST_BIT4: begin
                ready = 1'b0;
                txd   = din_reg[4];
            end
            ST_BIT5: begin
                ready = 1'b0;
                txd   = din_reg[5];
            end
            ST_BIT6: begin
                ready = 1'b0;
                txd   = din_reg[6];
            end
            ST_BIT7: begin
                ready = 1'b0;
                txd   = din_reg[7];
            end
            ST_PARITY: begin
                ready = 1'b0;
                txd   = (parity_reg == UART_PARITY_EVEN) ? parity_bit : ~parity_bit;
            end
            ST_STOP: begin
                ready = (clock_counter == '1);
                txd   = 1'b1;
            end
            default: begin
                ready = 1'b0;
                txd   = 1'b1;
            end
        endcase
    end

endmodule : uart_tx
