// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026  Nicolas Gabriel Cotti

`ifndef UART_REGS_H_
`define UART_REGS_H_

package uart_h;

    timeunit 1ns; timeprecision 1ps;

    typedef union packed {
        struct packed {
            logic [31:0] REG0;
            logic [31:0] REG1;
            logic [31:0] REG2;
            logic [31:0] REG3;
        } f;
        logic [3:0][31:0] r;
    } uart_regs_t;

    typedef enum logic [3:0] {
        ST_START  = 0,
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
        ST_IDLE   = 11
    } uart_st_t;

endpackage : uart_h

`endif  // UART_REGS_H_
