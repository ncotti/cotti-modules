// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

`ifndef UART_REGS_H_
`define UART_REGS_H_

package uart_h;

    timeunit 1ns; timeprecision 1ps;

    typedef struct packed {
        logic [31:0] UART_VERSION_REG;
        logic [31:0] UART_DATA_REG;
        logic [31:0] UART_STATUS_REG;
        logic [31:0] UART_FLAG_REG;
        logic [31:0] UART_INTEGER_DIV;
        logic [31:0] UART_FRACTIONAL_NUM_DIV;
        logic [31:0] UART_FRACTIONAL_DEN_DIV;
    } uart_regs_t;

    /* verilator lint_off UNUSEDSIGNAL */
    const
    uart_regs_t
    default_uart_regs = '{
        UART_VERSION_REG: 32'habc,
        UART_DATA_REG: '0,
        UART_STATUS_REG: '0,
        UART_FLAG_REG: '0,
        UART_INTEGER_DIV: '0,
        UART_FRACTIONAL_NUM_DIV: '0,
        UART_FRACTIONAL_DEN_DIV: '0
    };

    typedef enum logic [3:0] {
        ST_IDLE   = 0,
        ST_BIT0   = 1,
        ST_BIT1   = 2,
        ST_BIT2   = 3,
        ST_BIT3   = 4,
        ST_BIT4   = 5,
        ST_BIT5   = 6,
        ST_BIT6   = 7,
        ST_BIT7   = 8,
        ST_PARITY = 9,
        ST_STOP   = 10,
        ST_START  = 11
    } uart_st_t;

    typedef enum logic [1:0] {
        UART_PARITY_NONE = 0,
        UART_PARITY_ODD  = 1,
        UART_PARITY_EVEN = 2
    } uart_parity_t;

endpackage : uart_h

`endif  // UART_REGS_H_
