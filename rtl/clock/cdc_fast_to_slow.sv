// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

/// @brief Clock domain crossing (CDC) fast to slow signal.
///
/// Since any fast modifications in the input signal may be lost in the output,
/// it is impossible to replicate all the data in the output for the slower
/// clock.
/// Instead, any edge of the signal (rising or falling) is stretched to fit
/// a whole slow clock period.
/// If several rising and falling edges fit inside a single slow clock period,
/// then only the first edge is considered, and the edge will be re-evaluated
/// from the first edge to the current value after the stretch.
module cdc_fast_to_slow #(
    parameter int WIDTH = 1,
    parameter int DIV   = 8
) (
    input logic clk_f,
    input logic clk_s,
    input logic rstN_f,
    input logic [WIDTH-1:0] data_f,
    output logic [WIDTH-1:0] data_s
);

    timeunit 1ns; timeprecision 1ps;

    localparam int DivWidth = $clog2(DIV - 1);

    logic [WIDTH-1:0] data_metastable;
    logic [WIDTH-1:0] data_f_reg;
    logic [DivWidth-1:0] pulse_counter;

    // Pulse stretching
    always_ff @(posedge clk_f) begin
        if (!rstN_f) begin
            data_f_reg <= data_f;
            pulse_counter <= '0;
        end else begin
            // New pulse
            if ((data_f != data_f_reg) && (pulse_counter == 0)) begin
                data_f_reg <= data_f;
                pulse_counter <= 1;
            end else begin
                data_f_reg <= data_f_reg;
                pulse_counter <= ((pulse_counter != '0) && (pulse_counter < DivWidth'(DIV-1))) ?
                pulse_counter + 1 : '0;
            end
        end
    end

    // Double flip-flop synchronizer
    always_ff @(posedge clk_s) begin
        data_metastable <= data_f_reg;
        data_s <= data_metastable;
    end

endmodule : cdc_fast_to_slow
