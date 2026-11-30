// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

// https://nand2mario.github.io/posts/2025/uart_with_fractional_clock_divider/

/// @brief
module fractional_clock_divider #(
    parameter int DIV_WIDTH=16
)(
    input logic clk_f,
    input logic rstN,
    input logic [DIV_WIDTH-1:0] div_int,
    input logic [DIV_WIDTH-1:0] div_num,
    input logic [DIV_WIDTH-1:0] div_den,
    input logic pol,
    output logic clk_s
);

    timeunit 1ns; timeprecision 1ns;

    logic [DIV_WIDTH-1:0] div_jittered;
    logic [DIV_WIDTH-1:0] clk_s_counter;

    logic [DIV_WIDTH-1:0] div_int_reg, div_den_reg, div_num_reg;
    logic internal_rst;
    logic clk_s_prev;

    assign internal_rst = !rstN ||
        div_int == 0 ||
        div_den == 0 ||
        div_num > div_den ||
        div_int_reg != div_int ||
        div_den_reg != div_den ||
        div_num_reg != div_num;

    always_comb begin
        if (internal_rst) begin
            div_jittered = '0;
        end else begin
            div_jittered = (clk_s_counter >= div_den_reg  - div_num_reg) ?
                div_int_reg + 1 : div_int_reg;
        end
    end

    always_ff @(posedge clk_f) begin
        if (internal_rst) begin
            div_int_reg <= div_int;
            div_den_reg <= div_den;
            div_num_reg <= div_num;
            clk_s_prev <= 1'b0;
            clk_s_counter <= '0;
        end else begin

            clk_s_prev <= clk_s;

            if ((clk_s & ~clk_s_prev) || (div_jittered == 1)) begin
                if (clk_s_counter == div_den_reg - 1) begin
                    clk_s_counter <= '0;
                end else begin
                    clk_s_counter <= clk_s_counter + 1;
                end
            end else begin
                clk_s_counter <= clk_s_counter;
            end
        end
    end

    clock_divider #(.DIV_WIDTH(DIV_WIDTH)) clock_divider_i (
        .clk_f(clk_f),
        .rstN(!internal_rst),
        .div(div_jittered),
        .invert_polarity(pol),
        .clk_s(clk_s)
    );

endmodule : fractional_clock_divider
