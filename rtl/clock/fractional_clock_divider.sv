// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

// https://nand2mario.github.io/posts/2025/uart_with_fractional_clock_divider/

/// @brief
module fractional_clock_divider #(
    parameter int DIV_WIDTH = 16
) (
    input logic clk_f,
    input logic rstN,
    input logic [DIV_WIDTH-1:0] div_int,
    input logic [DIV_WIDTH-1:0] div_num,
    input logic [DIV_WIDTH-1:0] div_den,
    input logic invert_polarity,
    output logic clk_s
);

    timeunit 1ns; timeprecision 1ps;

    logic [DIV_WIDTH-1:0] div_jittered;
    logic [DIV_WIDTH-1:0] clk_s_counter;

    logic [DIV_WIDTH-1:0] div_int_reg, div_den_reg, div_num_reg;
    logic invert_polarity_reg;
    logic hard_reset, clock_change;
    logic clk_s_prev;

    assign hard_reset = (!rstN) ||
        (div_int_reg == 0) ||
        (div_den_reg == 0) ||
        (div_num_reg >= div_den_reg) ||
        (div_int_reg == '1 && div_num != 0);

    assign clock_change = div_int_reg != div_int ||
        div_den_reg != div_den ||
        div_num_reg != div_num ||
        invert_polarity_reg != invert_polarity;

    assign div_jittered = (clk_s_counter >= div_den_reg  - div_num_reg) ?
        div_int_reg + 1 : div_int_reg;


    always_ff @(posedge clk_f) begin
        if (hard_reset) begin
            div_int_reg <= div_int;
            div_den_reg <= div_den;
            div_num_reg <= div_num;
            clk_s_prev <= 1'b0;
            clk_s_counter <= '0;
            invert_polarity_reg <= invert_polarity;
        end else begin
            div_int_reg <= div_int_reg;
            div_den_reg <= div_den_reg;
            div_num_reg <= div_num_reg;
            invert_polarity_reg <= invert_polarity_reg;
            clk_s_prev  <= clk_s;

            if (clock_change && clk_s_counter == div_den_reg && ~clk_s) begin
                div_int_reg <= div_int;
                div_den_reg <= div_den;
                div_num_reg <= div_num;
                invert_polarity_reg <= invert_polarity;
            end

            if (div_jittered == 1) begin
                if (clk_s_counter == div_den_reg) begin
                    clk_s_counter <= '0;
                end else begin
                    clk_s_counter <= clk_s_counter + 1;
                end
            end else begin
                if (clk_s_counter == div_den_reg && ~clk_s) begin
                    clk_s_counter <= (clock_change && div_int == 1) ?
                        div_den : '0;
                end else if (clk_s & ~clk_s_prev) begin
                    clk_s_counter <= clk_s_counter + 1;
                end else begin
                    clk_s_counter <= clk_s_counter;
                end
            end
        end
    end

    clock_divider #(
        .DIV_WIDTH(DIV_WIDTH)
    ) clock_divider_i (
        .clk_f(clk_f),
        .rstN(!hard_reset),
        .div(div_jittered),
        .invert_polarity(invert_polarity_reg),
        .clk_s(clk_s)
    );

endmodule : fractional_clock_divider
