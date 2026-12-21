// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

`include "uart_h.svh"

module uart_rx
    import uart_h::*;
(
    input logic clk,
    input logic rstN,
    input logic rxd,
    input logic enable,
    input uart_parity_t parity,
    output logic [7:0] dout,
    output logic parity_error,
    output logic stop_error,
    output logic valid
);
    timeunit 1ns; timeprecision 1ps;

    uart_st_t st, next_st;

    uart_parity_t parity_reg;

    logic [7:0] dout_reg;
    logic [3:0] clock_counter;

    logic parity_bit;
    logic rxd_parity;

    logic [2:0] rxd_oversampled;
    logic rxd_avg;

    assign parity_bit = ^dout_reg;
    assign rxd_avg =
        (rxd_oversampled[0] & rxd_oversampled[1]) |
        (rxd_oversampled[0] & rxd_oversampled[2]) |
        (rxd_oversampled[1] & rxd_oversampled[2]);

    // State transition
    always_ff @(posedge clk) begin
        if (!rstN) begin
            st <= ST_IDLE;
            clock_counter <= '0;
        end else begin
            st <= (clock_counter == '1 || st == ST_IDLE) ? next_st : st;
            clock_counter <= (st != ST_IDLE) ? clock_counter + 1 : '0;
        end
    end

    // Register inputs
    always_ff @(posedge clk) begin
        if (!rstN) begin
            parity_reg <= UART_PARITY_NONE;
        end else begin
            parity_reg <= (st == ST_START) ? parity : parity_reg;
        end
    end

    // RXD oversampling
    always_ff @(posedge clk) begin
        if (!rstN) begin
            rxd_oversampled <= 3'b0;
        end else begin
            rxd_oversampled[0] <= (clock_counter == 4'd7) ? rxd : rxd_oversampled[0];
            rxd_oversampled[1] <= (clock_counter == 4'd8) ? rxd : rxd_oversampled[1];
            rxd_oversampled[2] <= (clock_counter == 4'd9) ? rxd : rxd_oversampled[2];
        end
    end

    // Next state logic
    always_comb begin
        case (st)
            ST_IDLE: begin
                next_st = (rxd | ~enable) ? ST_IDLE : ST_START;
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
                next_st = (parity_reg == UART_PARITY_NONE) ? ST_STOP : ST_PARITY;
            end
            ST_PARITY: begin
                next_st = ST_STOP;
            end
            ST_STOP: begin
                next_st = (rxd | ~enable) ? ST_IDLE : ST_START;
            end
            default: begin
                next_st = ST_IDLE;
            end
        endcase
    end

    always_ff @(posedge clk) begin
        if (!rstN) begin
            dout_reg   <= '0;
            rxd_parity <= 1'b0;
        end else begin
            rxd_parity <= rxd_parity;
            case (st)
                ST_START:  dout_reg <= '0;
                ST_BIT0:   dout_reg[0] <= rxd_avg;
                ST_BIT1:   dout_reg[1] <= rxd_avg;
                ST_BIT2:   dout_reg[2] <= rxd_avg;
                ST_BIT3:   dout_reg[3] <= rxd_avg;
                ST_BIT4:   dout_reg[4] <= rxd_avg;
                ST_BIT5:   dout_reg[5] <= rxd_avg;
                ST_BIT6:   dout_reg[6] <= rxd_avg;
                ST_BIT7:   dout_reg[7] <= rxd_avg;
                ST_PARITY: rxd_parity <= rxd_avg;
                default: begin
                    dout_reg   <= dout_reg;
                    rxd_parity <= rxd_parity;
                end
            endcase
        end
    end

    // Output logic
    always_comb begin
        dout = dout_reg;

        case (st)
            ST_IDLE: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_START: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_BIT0: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_BIT1: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_BIT2: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_BIT3: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_BIT4: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_BIT5: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_BIT6: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_BIT7: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_PARITY: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
            ST_STOP: begin
                if (clock_counter == '1) begin
                    case (parity_reg)
                        UART_PARITY_EVEN:
                        parity_error = (parity_bit & ~rxd_parity) | (~parity_bit & rxd_parity);
                        UART_PARITY_ODD:
                        parity_error = (parity_bit & rxd_parity) | (~parity_bit & ~rxd_parity);
                        default: parity_error = 1'b0;
                    endcase
                    stop_error = ~rxd_avg;
                    valid = ~stop_error & ~parity_error;
                end else begin
                    valid = 1'b0;
                    parity_error = 1'b0;
                    stop_error = 1'b0;
                end
            end
            default: begin
                valid = 1'b0;
                parity_error = 1'b0;
                stop_error = 1'b0;
            end
        endcase
    end

endmodule : uart_rx
