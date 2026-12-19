# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random

import cocotb
import pyuvm
from cocotb.clock import Clock
from cocotb.queue import QueueEmpty
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cotti_uvm import (
    Bfm,
    GoldenRef,
    InputItem,
    OutputItem,
    Sequence,
    Tester,
)

from tb.drivers.uart_driver import get_parity

# This is the max delay seen by a whole transaction, its x16 oversampling with
# 11 stages: START, 8 BITS, PARITY, STOP
TX_MAX_DELAY = 16*11

class UartTxItem(InputItem):
    """Hold valid is whether the valid signal should be held as is after the
    signal was sent to the DUT, or set to "0".
    """
    def __init__(
        self,
        rstN: bool = True,
        din: int = 0,
        valid: bool = False,
        hold_valid: bool = False
    ):
        super().__init__(item_id=0, name="uart_tx_item")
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


class UartTxExactDelayItem(UartTxItem):
    """Exact delay to send consecutive items. If the UART is in "IDLE" state,
    the delay should be one extra cycle."""
    async def delay(self):
        for i in range(TX_MAX_DELAY):
            await RisingEdge(self.dut.clk)

class UartTxUnderDelayItem(UartTxItem):
    async def delay(self):
        delay = random.randint(0, TX_MAX_DELAY - 1)
        for i in range(delay):
            await RisingEdge(self.dut.clk)

class UartTxOverDelayItem(UartTxItem):
    async def delay(self):
        delay = random.randint(TX_MAX_DELAY + 1, TX_MAX_DELAY + 10)
        for i in range(delay):
            await RisingEdge(self.dut.clk)

class UartTxOut(OutputItem):
    def __init__(self, txd:bool = False, ready:bool = False):
        super().__init__(item_id=0)
        self.txd = txd
        self.ready = ready

    def __eq__(self, other):
        return self.ready == other.ready and self.txd == other.txd

    def __str__(self):
        return f"ready: {self.ready}, txd: {self.txd}"


class UartTxBfm(Bfm):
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

            item = UartTxItem(rstN=rstN, din=din, valid=valid)
            self.input_monitor_queue.put_nowait(item)


    async def output_monitor(self):
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, "ps")
            ready = bool(self.dut.ready.value)
            txd = bool(self.dut.txd.value)
            self.output_monitor_queue.put_nowait(UartTxOut(ready=ready, txd=txd))

class UartGoldenRef(GoldenRef):
    def __init__(self):
        self.clock_counter = 0
        self.started = False
        self.din = 0

    def run(self, item: UartTxItem) -> UartTxOut:
        """UART TX golden reference.

        Mimics the serial output of an UART, with x16 oversampling clock.

        The input TX must have the following member variables:
        * rstN: Negative asserted synchronous reset.
        * valid: The DIN value is a valid one and will trigger dataframe if the DUT
        * is ready.
        * din[7:0]: Data to be sent through the UART interface.

        Returns `(ready, txd)`, where `ready` indicates that the DUT is ready
        to receive a new dataframe, and `txd` is the serial output.
        """
        if (not item.rstN):
            self.started = False
            self.clock_counter = 0
            return UartTxOut(ready=True, txd=True)

        if (not self.started):
            # ST_IDLE
            if (item.valid):
                # First clock cycle for ST_START
                self.started = item.valid
                self.clock_counter = 0
                self.din = item.din
                return UartTxOut(ready=False, txd=False)

        else:
            self.clock_counter += 1
            if (self.clock_counter < 16*1):
                # ST_START
                return UartTxOut(ready=False, txd=False)
            elif (self.clock_counter < 16*2):
                # BIT0
                return UartTxOut(ready=False, txd=bool(self.din & (1 << 0)))
            elif (self.clock_counter < 16*3):
                # BIT1
                return UartTxOut(ready=False, txd=bool(self.din & (1 << 1)))
            elif (self.clock_counter < 16*4):
                # BIT2
                return UartTxOut(ready=False, txd=bool(self.din & (1 << 2)))
            elif (self.clock_counter < 16*5):
                # BIT3
                return UartTxOut(ready=False, txd=bool(self.din & (1 << 3)))
            elif (self.clock_counter < 16*6):
                # BIT4
                return UartTxOut(ready=False, txd=bool(self.din & (1 << 4)))
            elif (self.clock_counter < 16*7):
                # BIT5
                return UartTxOut(ready=False, txd=bool(self.din & (1 << 5)))
            elif (self.clock_counter < 16*8):
                # BIT6
                return UartTxOut(ready=False, txd=bool(self.din & (1 << 6)))
            elif (self.clock_counter < 16*9):
                # BIT7
                return UartTxOut(ready=False, txd=bool(self.din & (1 << 7)))
            elif (self.clock_counter < 16*10):
                # PARITY BIT
                return UartTxOut(ready=False, txd=get_parity(self.din))
            elif (self.clock_counter < 16*11 - 1):
                # STOP
                return UartTxOut(ready=False, txd=True)
            elif (self.clock_counter == 16*11 - 1):
                # In the last clock cycle of the stop signal, mark that we are ready
                # to receive new values.
                self.started = False
                self.clock_counter = 0
                return UartTxOut(ready=True, txd=True)

        return UartTxOut(ready=True, txd=True)


class RandomSeq(Sequence):
    def items(self) -> list[UartTxItem]:
        out = []

        # Send a burst, valid signal always on, so no delay in between signals
        for i in range(10):
            valid = 1
            din = random.randint(0, 255)
            item = UartTxExactDelayItem(din=din, valid=valid, hold_valid=True)
            out.append(item)

        # Completely random delays, valid signal is default to 0.
        for i in range(10):
            choice = random.choices([0, 1, 2], weights=[70, 15, 15])[0]

            valid = 1
            din = random.randint(0, 255)

            if (choice == 0):
                item = UartTxExactDelayItem(din=din, valid=valid, hold_valid=False)
            elif (choice == 1):
                item = UartTxUnderDelayItem(din=din, valid=valid, hold_valid=False)
            else:
                item = UartTxOverDelayItem(din=din, valid=valid, hold_valid=False)

            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartTxBfm
    golden_ref = UartGoldenRef
    sequence = RandomSeq
