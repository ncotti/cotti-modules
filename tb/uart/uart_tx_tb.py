# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random
from enum import Enum

import cocotb
import pyuvm
from cocotb.clock import Clock
from cocotb.queue import QueueEmpty
from cocotb.triggers import FallingEdge, First, RisingEdge, Timer, gather
from cotti_uvm import (
    Bfm,
    Coverage,
    Item,
    Sequence,
    Tester,
    config_db_get,
    config_db_set,
)

TX_MAX_DELAY = 16*11


class UartItem(Item):
    def __init__(
        self,
        rstN: bool = True,
        din: int = 0,
        valid: bool = False,
        hold_valid: bool = False
    ):
        super().__init__("item")
        self.rstN = rstN
        self.din = din
        self.valid = valid
        self.hold_valid = hold_valid

    def __eq__(self, other):
        return (
            (self.rstN == other.rstN)
            and (self.din == other.din)
            and (self.valid == other.valid)
        )

    def __str__(self):
        return f"T: {self.timestamp_ns}ns; din: {self.din:#X}; valid: {self.valid}"


class ExactDelayItem(UartItem):
    """Exact delay to send consecutive items. If the UART is in "IDLE" state,
    the delay should be one extra cycle."""
    async def delay(self, item):
        for i in range(TX_MAX_DELAY):
            await RisingEdge(self.dut.clk)

class UnderDelayItem(UartItem):
    async def delay(self, item):
        delay = random.randint(0, TX_MAX_DELAY - 1)
        for i in range(delay):
            await RisingEdge(self.dut.clk)

class OverDelayItem(UartItem):
    async def delay(self, item):
        delay = random.randint(TX_MAX_DELAY + 1, TX_MAX_DELAY + 10)
        for i in range(delay):
            await RisingEdge(self.dut.clk)



UART_DIN = 0
UART_STARTED = False
UART_CLOCK_COUNTER = 0


UART_STATUS = 0

def get_parity(n: int) -> bool:
    """Return True if n has odd parity, False if it has even parity."""
    parity = False

    while n:
        parity = not parity
        n &= n - 1

    return parity

def golden_ref(items: UartItem) -> tuple[bool, bool]:
    """Returns (ready, txd)"""
    global UART_DIN, UART_STARTED, UART_CLOCK_COUNTER

    if (not items.rstN):
        UART_STARTED = False
        UART_CLOCK_COUNTER = 0
        return (True, True)

    if (not UART_STARTED):
        # ST_IDLE
        if (items.valid):
            # First clock cycle for ST_START
            UART_STARTED = items.valid
            UART_CLOCK_COUNTER = 0
            UART_DIN = items.din
            return (False, False)

    else:
        UART_CLOCK_COUNTER += 1
        if (UART_CLOCK_COUNTER < 16*1):
            # ST_START
            return (False, False)
        elif (UART_CLOCK_COUNTER < 16*2):
            # BIT0
            return (False, bool(UART_DIN & (1 << 0)))
        elif (UART_CLOCK_COUNTER < 16*3):
            # BIT1
            return (False, bool(UART_DIN & (1 << 1)))
        elif (UART_CLOCK_COUNTER < 16*4):
            # BIT2
            return (False, bool(UART_DIN & (1 << 2)))
        elif (UART_CLOCK_COUNTER < 16*5):
            # BIT3
            return (False, bool(UART_DIN & (1 << 3)))
        elif (UART_CLOCK_COUNTER < 16*6):
            # BIT4
            return (False, bool(UART_DIN & (1 << 4)))
        elif (UART_CLOCK_COUNTER < 16*7):
            # BIT5
            return (False, bool(UART_DIN & (1 << 5)))
        elif (UART_CLOCK_COUNTER < 16*8):
            # BIT6
            return (False, bool(UART_DIN & (1 << 6)))
        elif (UART_CLOCK_COUNTER < 16*9):
            # BIT7
            return (False, bool(UART_DIN & (1 << 7)))
        elif (UART_CLOCK_COUNTER < 16*10):
            # PARITY BIT
            return (False, get_parity(UART_DIN))
        elif (UART_CLOCK_COUNTER < 16*11 - 1):
            # STOP
            return (False, True)
        elif (UART_CLOCK_COUNTER == 16*11 - 1):
            # In the last clock cycle of the stop signal, mark that we are ready
            # to receive new values.
            UART_STARTED = False
            UART_CLOCK_COUNTER = 0
            return (True, True)

    return (True, True)


class UartBfm(Bfm):
    def on_start(self):
        Clock(cocotb.top.clk, 2, "ns").start()

    async def reset(self) -> None:
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 1

    async def input_driver(self):
        self.dut.din.value = 0
        self.dut.valid.value = 0

        hold_valid = False
        while True:
            await FallingEdge(self.dut.clk)
            try:
                item = self.input_driver_queue.get_nowait()

                self.dut.rstN.value = item.rstN
                self.dut.din.value = item.din
                self.dut.valid.value = item.valid

                hold_valid = item.hold_valid

            except QueueEmpty:
                if (not hold_valid):
                    self.dut.valid.value = 0
                    self.dut.din.value = 0

    async def input_monitor(self):
        while True:
            await RisingEdge(self.dut.clk)
            din = int(self.dut.din.value)
            valid = bool(self.dut.valid.value)
            rstN = bool(self.dut.rstN.value)

            item = UartItem(rstN=rstN, din=din, valid=valid)
            self.input_monitor_queue.put_nowait(item)


    async def output_monitor(self):
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, "ps")
            ready = bool(self.dut.ready.value)
            txd = bool(self.dut.txd.value)
            self.output_monitor_queue.put_nowait((ready, txd))

class RandomSeq(Sequence):
    def items(self) -> list[UartItem]:
        out = []

        # Send a burst, valid signal always on, so no delay in between signals
        for i in range(10):
            valid = 1
            din = random.randint(0, 255)
            item = ExactDelayItem(din=din, valid=valid, hold_valid=True)
            out.append(item)

        # Completely random delays, valid signal is default to 0.
        for i in range(10):
            choice = random.choices([0, 1, 2], weights=[70, 15, 15])[0]

            valid = 1
            din = random.randint(0, 255)

            if (choice == 0):
                item = ExactDelayItem(din=din, valid=valid, hold_valid=False)
            elif (choice == 1):
                item = UnderDelayItem(din=din, valid=valid, hold_valid=False)
            else:
                item = OverDelayItem(din=din, valid=valid, hold_valid=False)

            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartBfm
    golden_ref = golden_ref
    sequence = RandomSeq
