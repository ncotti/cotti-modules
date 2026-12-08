// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

/// @brief Async FIFO (First In First Out), with separate read and write clocks.
///
/// It must be noted that the FIFO presents two signals for indicating the
/// number of elements, `wnum` and `rnum`, for the read and write clock.
/// Because of the delay of clock crossing, their values might differ
/// in between reads and writes.
///
/// @param DATA_WIDTH Number of bits in the data.
/// @param SIZE_WORDS Number of **words** to store in the FIFO.
/// @param rclk Read clock signal. All signals in this clock domain start
/// with an "r".
/// @param wclk Write clock signal. All signals in this clock domain start
/// with an "w".
/// @param rstN Synchronous negative asserted reset signal.
/// @param wdin Write data input.
/// @param wpush Push `wdin` into the FIFO. If it is full, then no value will
/// be written.
/// @param rpop Pop `rdata` out of the FIFO. If the FIFO is empty, then this
/// operation does nothing, and `rdata` does not change.
/// @param rdata Read data output.
/// @param rempty Indicates that the FIFO is empty for reading.
/// @param wfull Indicates that the FIFO is full for writing.
/// @param rnum Indicates the number of elements that can be read,
/// from 0 to `SIZE_WORDS`.
/// @param wnum Indicates the number of elements that have been written and not
/// read, from 0 to `SIZE_WORDS`.
module async_fifo #(
    int DATA_WIDTH = 32,
    int SIZE_WORDS = 4
) (
    input logic rclk,
    input logic wclk,
    input logic rstN,
    input logic [DATA_WIDTH-1:0] wdin,
    input logic wpush,
    input logic rpop,
    output logic [DATA_WIDTH-1:0] rdata,
    output logic rempty,
    output logic wfull,
    output logic [$clog2(SIZE_WORDS+1)-1:0] rnum,
    output logic [$clog2(SIZE_WORDS+1)-1:0] wnum
);

    timeunit 1ns; timeprecision 1ps;

    localparam int NumWidth = $clog2(SIZE_WORDS + 1);
    localparam int MemWidth = (SIZE_WORDS > 1) ? $clog2(SIZE_WORDS) : 1;

    logic [MemWidth-1:0] read_pointer;
    logic [MemWidth-1:0] write_pointer;
    logic do_push;
    logic do_pop, do_pop_reg;
    logic we;
    logic [DATA_WIDTH-1:0] rdata_reg;

    logic [NumWidth-1:0] total_reads, total_reads_x, total_reads_sync;
    logic [NumWidth-1:0] total_writes, total_writes_x, total_writes_sync;

    logic [DATA_WIDTH-1:0] ram_rdata;

    assign do_push = (wpush & ~wfull);
    assign do_pop = (rpop & ~rempty);
    assign we = (rstN & do_push);

    assign wfull = (wnum == NumWidth'(SIZE_WORDS));
    assign rempty = (rnum == 0);

    assign rdata = (do_pop_reg) ? ram_rdata : rdata_reg;

    ram_simple_dual_port #(
        .DATA_WIDTH(DATA_WIDTH),
        .DATA_LANE_WIDTH(DATA_WIDTH),
        .ADDR_WIDTH_WORDS(MemWidth)
    ) ram_i (
        .rclk(rclk),
        .wclk(wclk),
        .raddr(read_pointer),
        .waddr(write_pointer),
        .we(we),
        .wdata(wdin),
        .rdata(ram_rdata)
    );

    // Read port
    always_ff @(posedge rclk) begin
        if (!rstN) begin
            read_pointer <= '0;
            rnum <= '0;
            rdata_reg <= '0;
            total_reads <= '0;
            do_pop_reg <= 1'b0;
        end else begin
            read_pointer <= (do_pop) ? read_pointer + 1 : read_pointer;
            total_reads <= (do_pop) ? total_reads + 1 : total_reads;
            do_pop_reg <= do_pop;

            // There could have been several writes in the same read cycle
            if (total_writes_sync >= total_reads) begin
                // No overflow
                rnum <= (do_pop) ? total_writes_sync - (total_reads + 1) :
                    total_writes_sync - total_reads;
            end else begin
                // The number of writes overflowed
                rnum <= (do_pop) ?
                    NumWidth'(2**NumWidth - 1) - total_reads + total_writes_sync :
                    NumWidth'(2**NumWidth - 1) - total_reads + total_writes_sync + 1;
            end

            rdata_reg <= (do_pop) ? ram_rdata : rdata;
        end
    end

    // Write port
    always_ff @(posedge wclk) begin
        if (!rstN) begin
            write_pointer <= '0;
            wnum <= '0;
            total_writes <= '0;
        end else begin
            write_pointer <= (do_push) ? write_pointer + 1 : write_pointer;
            total_writes <= (do_push) ? total_writes + 1 : total_writes;

            // There could have been several reads in the same write clock cycle
            if (total_writes >= total_reads_sync) begin
                // No overflow
                wnum <= (do_push) ? (total_writes + 1) - total_reads_sync :
                    total_writes - total_reads_sync;
            end else begin
                // The number of writes overflowed
                wnum <= (do_push) ?
                    NumWidth'(2**NumWidth - 1) + 1 - total_reads_sync + (total_writes + 1) :
                    NumWidth'(2**NumWidth - 1) + 1 - total_reads_sync + total_writes;
            end
        end
    end

    // Synchronization from wclk to rclk
    always_ff @(posedge rclk) begin
        if (!rstN) begin
            total_writes_x <= '0;
            total_writes_sync <= '0;
        end else begin
            total_writes_x <= (do_push) ? total_writes + 1 : total_writes;
            total_writes_sync <= total_writes_x;
        end
    end

    // Synchronization from rclk to wclk
    always_ff @(posedge wclk) begin
        if (!rstN) begin
            total_reads_x <= '0;
            total_reads_sync <= '0;
        end else begin
            total_reads_x <= (do_pop) ? total_reads + 1 : total_reads;
            total_reads_sync <= total_reads_x;
        end
    end

endmodule : async_fifo
