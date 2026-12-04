// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

/// @brief Clock domain crossing (CDC) slow to fast signal.
///
/// There is no data lost, but a double flip-flop must be used to avoid
/// meta-stability.
module cdc_slow_to_fast #(
    parameter int WIDTH = 1
) (
    input logic clk_f,
    input logic [WIDTH-1:0] data_s,
    output logic [WIDTH-1:0] data_f
);

    timeunit 1ns; timeprecision 1ps;

    logic [WIDTH-1:0] data_metastable;

    always_ff @(posedge clk_f) begin
        // Meta-stable data
        data_metastable <= data_s;

        // Stable data
        data_f <= data_metastable;
    end

endmodule : cdc_slow_to_fast
