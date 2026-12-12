# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random

from enum import IntEnum
import cocotb
import pyuvm
from cocotb.clock import Clock
from cocotb.queue import QueueEmpty
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cotti_uvm import (
    Bfm,
    Item,
    Sequence,
    Tester,
)
from uart_tx_bfm import (
    UartTxBfm,
    UartTxExactDelayItem,
    UartTxItem,
    UartTxOverDelayItem,
    UartTxUnderDelayItem,
    uart_tx_golden_ref,
)

from register import *

UART_DIN = 0
UART_STARTED = False
UART_CLOCK_COUNTER = 0
UART_STATUS = 0

# This is the max delay seen by a whole transaction, its x16 oversampling with
# 11 stages: START, 8 BITS, PARITY, STOP
TX_MAX_DELAY = 16*11


# TODO put in cotti-uvm common
def get_parity(n: int) -> bool:
    """Return True if n has odd parity, False if it has even parity."""
    parity = False

    while n:
        parity = not parity
        n &= n - 1

    return parity

class UartItem(Item):
    def __init__(
        self,
        rstN: bool = True,
        reg_addr: int = 0,
        reg_din: int = 0,
        we: bool = False
    ):
        super().__init__("item")
        self.rstN = rstN
        self.reg_addr = reg_addr
        self.reg_din = reg_din
        self.we = we

    def __eq__(self, other):
        return (
            (self.rstN == other.rstN)
            and (self.we == other.we)
            and (self.reg_addr == other.reg_addr)
            and (self.reg_din == other.reg_din)
        )

    def __str__(self):
        return f"T: {self.timestamp_ns}ns; reg_addr: {self.reg_addr:#X}; we: {self.we}; reg_din: {self.reg_din}"


class UartBfm(Bfm):
    def on_start(self):
        self.clk_ns = 2
        Clock(cocotb.top.clk, self.clk_ns, "ns").start()

    async def reset(self) -> None:
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 1

        self.dut.reg_addr.value = 0
        self.dut.reg_din.value = 0
        self.dut.we.value = 0

        self.div = 0

    async def input_driver(self):
        while True:
            await FallingEdge(self.dut.clk)
            try:
                item = self.input_driver_queue.get_nowait()

                self.dut.rstN.value = item.rstN
                self.dut.reg_addr.value = item.reg_addr
                self.dut.reg_din.value = item.reg_din
                self.dut.we.value = item.we

            except QueueEmpty:
                self.dut.we.value = 0

    async def input_monitor(self):
        """Since the output is the UART, which is a time-dependant system,
        we can't really use transactions, since we have to monitor the
        output every single clock cycle.
        """
        while True:
            await RisingEdge(self.dut.clk)
            we = bool(self.dut.we.value)
            rstN = bool(self.dut.rstN.value)
            reg_addr = int(self.dut.reg_addr.value)
            reg_din = int(self.dut.reg_din.value)
            item = UartItem(rstN=rstN, reg_addr=reg_addr, reg_din=reg_din, we=we)

            self.input_monitor_queue.put_nowait(item)


    async def output_monitor(self):
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, "ps")
            reg_dout = int(self.dut.reg_dout.value)
            txd = bool(self.dut.txd.value)
            self.output_monitor_queue.put_nowait(reg_dout)


UART_LAST_REG = 0

REGS = RegisterFile(registers=[
    (0x0000, "VERSION", RoRegister(default=0xabc)),
    (0x0004, "DATA", WoRegister(default=0)),
    (0x0008, "STATUS", RwRegister(default=0)),
    (0x000C, "FLAG", RwRegister(default=0)),
    (0x0010, "INTEGER_DIV", RwRegister(default=0)),
    (0x0014, "FRACTIONAL_NUM_DIV", RwRegister(default=0)),
    (0x0018, "FRACTIONAL_DEN_DIV", RwRegister(default=0)),
])


def uart_golden_ref(item: UartItem) -> tuple[int, bool]:
    """UART golden reference.

    Mimics the serial output of an UART, with x16 oversampling clock.

    The input TX must have the following member variables:
    * rstN: Negative asserted synchronous reset.
    * valid: The DIN value is a valid one and will trigger dataframe if the DUT
    * is ready.
    * din[7:0]: Data to be sent through the UART interface.

    Returns `(ready, txd)`, where `ready` indicates that the DUT is ready
    to receive a new dataframe, and `txd` is the serial output.
    """
    global UART_DIN, UART_STARTED, UART_CLOCK_COUNTER, UART_LAST_REG, REGS


    if (not item.rstN):
        UART_STARTED = False
        UART_CLOCK_COUNTER = 0
        UART_LAST_REG = 0
        REGS.reset_all()
        return 0


    print(f"Before write: addr: {item.reg_addr}, reg: {REGS.read(item.reg_addr)}")

    if (item.we):
        REGS.write(item.reg_addr, item.reg_din)

    UART_LAST_REG = REGS.read(item.reg_addr)

    return UART_LAST_REG

    # if (not UART_STARTED):
    #     # ST_IDLE
    #     if (item.valid):
    #         # First clock cycle for ST_START
    #         UART_STARTED = item.valid
    #         UART_CLOCK_COUNTER = 0
    #         UART_DIN = item.din
    #         return (False, False)

    # else:
    #     UART_CLOCK_COUNTER += 1
    #     if (UART_CLOCK_COUNTER < 16*1):
    #         # ST_START
    #         return (False, False)
    #     elif (UART_CLOCK_COUNTER < 16*2):
    #         # BIT0
    #         return (False, bool(UART_DIN & (1 << 0)))
    #     elif (UART_CLOCK_COUNTER < 16*3):
    #         # BIT1
    #         return (False, bool(UART_DIN & (1 << 1)))
    #     elif (UART_CLOCK_COUNTER < 16*4):
    #         # BIT2
    #         return (False, bool(UART_DIN & (1 << 2)))
    #     elif (UART_CLOCK_COUNTER < 16*5):
    #         # BIT3
    #         return (False, bool(UART_DIN & (1 << 3)))
    #     elif (UART_CLOCK_COUNTER < 16*6):
    #         # BIT4
    #         return (False, bool(UART_DIN & (1 << 4)))
    #     elif (UART_CLOCK_COUNTER < 16*7):
    #         # BIT5
    #         return (False, bool(UART_DIN & (1 << 5)))
    #     elif (UART_CLOCK_COUNTER < 16*8):
    #         # BIT6
    #         return (False, bool(UART_DIN & (1 << 6)))
    #     elif (UART_CLOCK_COUNTER < 16*9):
    #         # BIT7
    #         return (False, bool(UART_DIN & (1 << 7)))
    #     elif (UART_CLOCK_COUNTER < 16*10):
    #         # PARITY BIT
    #         return (False, get_parity(UART_DIN))
    #     elif (UART_CLOCK_COUNTER < 16*11 - 1):
    #         # STOP
    #         return (False, True)
    #     elif (UART_CLOCK_COUNTER == 16*11 - 1):
    #         # In the last clock cycle of the stop signal, mark that we are ready
    #         # to receive new values.
    #         UART_STARTED = False
    #         UART_CLOCK_COUNTER = 0
    #         return (True, True)

    # return (True, True)


class RandomSeq(Sequence):
    def items(self) -> list[UartTxItem]:
        out = []

        # Read all registers default values:
        for addr in REGS.addresses():
            value = random.randint(0, 2**32-1)
            item = UartItem(reg_addr=addr, reg_din=value, we=False)
            out.append(item)

        # Write to all registers
        for addr in REGS.addresses():
            value = random.randint(0, 2**32-1)
            item = UartItem(reg_addr=addr, reg_din=value, we=True)
            out.append(item)

        # Read all registers after they have been written
        for addr in REGS.addresses():
            value = random.randint(0, 2**32-1)
            item = UartItem(reg_addr=addr, reg_din=value, we=False)
            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartBfm
    golden_ref = uart_golden_ref
    sequence = RandomSeq
