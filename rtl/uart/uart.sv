// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

`include "uart_h.svh"

/// @brief Based on PrimeCell UART
///
/// The UART has the following features:
/// * Oversampling by 16
/// * Full-duplex asynchronous communication.
/// * Only standard baud rates supported:
///     {9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600}
/// * 1 or 2 stop bits.
/// * Parity control.
module uart #(
    parameter int FIFO_SIZE = 32
) (
    input logic clk,
    input logic rstN,
    input logic [31:0] reg_addr,
    input logic [31:0] reg_din,
    input logic we,
    output logic [31:0] reg_dout,
    output logic txd
);
    timeunit 1ns; timeprecision 1ps;

    import uart_h::*;

    logic clk_uart_x16;

    logic [7:0] tx_uart_din;

    logic uart_tx_ready;
    logic uart_tx_valid;
    logic fifo_tx_rpop;
    logic fifo_tx_rempty;
    logic fifo_tx_wpush;

    logic [15:0] div_int;
    logic [15:0] div_num;
    logic [15:0] div_den;

    uart_regs_t regs;

    assign fifo_tx_wpush = (we && reg_addr == 32'h4);
    assign fifo_tx_rpop  = (~fifo_tx_rempty & uart_tx_ready);

    always_ff @(posedge clk_uart_x16) begin
        uart_tx_valid <= fifo_tx_rpop;
    end

    // Register writing
    always_ff @(posedge clk) begin
        if (!rstN) begin
            regs <= default_uart_regs;
        end else begin
            regs <= regs;

            // Register writing from outside
            if (we) begin
                case (reg_addr)
                    32'h8:   regs.UART_STATUS_REG <= reg_din;
                    32'hC:   regs.UART_FLAG_REG <= reg_din;
                    32'h10:  regs.UART_INTEGER_DIV <= reg_din;
                    32'h14:  regs.UART_FRACTIONAL_NUM_DIV <= reg_din;
                    32'h18:  regs.UART_FRACTIONAL_DEN_DIV <= reg_din;
                    default: ;
                endcase
            end
        end
    end

    // Update UART_TX parameters only after a transaction was completed.
    always_ff @(posedge clk) begin
        if (!rstN) begin
            div_int <= '0;
            div_den <= '0;
            div_num <= '0;
        end else begin
            // If you are seeing the "ready" signal from tx, it is ok to
            // switch the clock, because the fractional clock divider completes
            // the current clock period before switching to the new one.
            if (uart_tx_ready) begin
                div_int <= regs.UART_INTEGER_DIV[15:0];
                div_den <= regs.UART_FRACTIONAL_DEN_DIV[15:0];
                div_num <= regs.UART_FRACTIONAL_NUM_DIV[15:0];
            end else begin
                div_int <= div_int;
                div_den <= div_den;
                div_num <= div_num;
            end
        end
    end

    // Register reading from outside
    always_comb begin
        if (!rstN) begin
            reg_dout = '0;
        end else begin
            case (reg_addr)
                32'h0:   reg_dout = regs.UART_VERSION_REG;
                32'h4:   reg_dout = regs.UART_DATA_REG;
                32'h8:   reg_dout = regs.UART_STATUS_REG;
                32'hC:   reg_dout = regs.UART_FLAG_REG;
                32'h10:  reg_dout = regs.UART_INTEGER_DIV;
                32'h14:  reg_dout = regs.UART_FRACTIONAL_NUM_DIV;
                32'h18:  reg_dout = regs.UART_FRACTIONAL_DEN_DIV;
                default: reg_dout = '0;
            endcase
        end
    end

    fractional_clock_divider #(
        .DIV_WIDTH(16)
    ) clock_divider_i (
        .clk_f(clk),
        .rstN(rstN),
        .div_int(div_int),
        .div_num(div_num),
        .div_den(div_den),
        .invert_polarity(1'b0),
        .clk_s(clk_uart_x16)
    );

    async_fifo #(
        .DATA_WIDTH(8),
        .SIZE_WORDS(FIFO_SIZE)
    ) tx_fifo_i (
        .rclk  (clk_uart_x16),
        .wclk  (clk),
        .rstN  (rstN),
        .wdin  (reg_din[7:0]),
        .wpush (fifo_tx_wpush),
        .rpop  (fifo_tx_rpop),
        .rdata (tx_uart_din),
        .rempty(fifo_tx_rempty),
        /* verilator lint_off PINCONNECTEMPTY */
        .wfull (),
        /* verilator lint_off PINCONNECTEMPTY */
        .rnum  (),
        /* verilator lint_off PINCONNECTEMPTY */
        .wnum  ()
    );

    uart_tx uart_tx_i (
        .clk  (clk_uart_x16),
        .rstN (rstN),
        .din  (tx_uart_din),
        .parity(UART_PARITY_NONE),
        .enable(1'b1),
        .valid(uart_tx_valid),
        .ready(uart_tx_ready),
        .txd  (txd)
    );

    // TBD: status control
    // TX_FIFO write on full
    // RX_FIFO read on empty



endmodule : uart
