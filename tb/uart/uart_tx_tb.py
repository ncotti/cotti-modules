# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random

import cocotb
import pyuvm
from cocotb.clock import Clock
from cocotb.queue import QueueEmpty
from cocotb.triggers import FallingEdge, RisingEdge
from cotti_uvm import (
    Bfm,
    GoldenRef,
    InputItem,
    OutputItem,
    Sequence,
    Tester,
    bfm_monitor,
)

from tb.models.uart_model import UartMonitor, UartParity

# This is the max delay seen by a whole transaction, its x16 oversampling with
# 11 stages: START, 8 BITS, PARITY, STOP
TX_MAX_DELAY = 16*11

class UartTxItem(InputItem):
    """Hold valid is whether the valid signal should be held as is after the
    signal was sent to the DUT, or set to "0".
    """
    def __init__(
        self,
        item_id: int = 0,
        rstN: bool = True,
        din: int = 0,
        valid: bool = False,
        enable: bool = True,
        parity: UartParity = UartParity.NONE,
        hold_valid: bool = False
    ):
        super().__init__(item_id=item_id, name="uart_tx_item")
        self.rstN = rstN
        self.din = din
        self.valid = valid
        self.enable = enable
        self.parity = parity
        self.hold_valid = hold_valid

    def __eq__(self, other):
        return (
            (self.rstN == other.rstN)
            and (self.din == other.din)
            and (self.valid == other.valid)
            and (self.enable == other.enable)
            and (self.parity == other.parity)
        )

    def __str__(self):
        return (f"T: {self.timestamp_ns}ns; ID: {self.id}, din: {self.din:#X};"
            f"valid: {self.valid}, enable: {self.enable}, parity: {self.parity}")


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
    def __init__(self, item_id:int = 0, data:bool = False):
        super().__init__(item_id=item_id)
        self.data = data

    def __eq__(self, other):
        return self.data == other.data

    def __str__(self):
        return f"Data: {self.data}"


class UartTxBfm(Bfm):
    def on_start(self):
        self.baud_rate = 1e6
        clock_x16 = 1e12 / (self.baud_rate * 16)
        Clock(cocotb.top.clk, clock_x16, "ps").start()
        self.uart_monitor = UartMonitor(data_lane=self.dut.txd, baud_rate=self.baud_rate, autostart=False)

    async def reset(self) -> None:
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 1

    async def input_driver(self):
        self.dut.din.value = 0
        self.dut.valid.value = 0

        self.dut.enable.value = 1
        hold_valid = False
        while True:
            await FallingEdge(self.dut.clk)
            try:
                item = self.input_driver_queue.get_nowait()

                self.dut.rstN.value = item.rstN
                self.dut.din.value = item.din
                self.dut.valid.value = item.valid
                self.dut.enable.value = item.enable
                self.dut.parity.value = item.parity

                hold_valid = item.hold_valid

            except QueueEmpty:
                if (not hold_valid):
                    self.dut.valid.value = 0
                    self.dut.din.value = 0

    @bfm_monitor
    async def input_monitor(self):
        id = 1
        while True:
            await RisingEdge(self.dut.clk)

            din = int(self.dut.din.value)
            valid = bool(self.dut.valid.value)
            rstN = bool(self.dut.rstN.value)
            parity = UartParity(self.dut.parity.value)
            ready = bool(self.dut.ready.value)

            if (ready and valid):
                item = UartTxItem(item_id=id, rstN=rstN, din=din, valid=valid, parity=parity)
                self.input_monitor_queue.put_nowait(item)
                id += 1

    @bfm_monitor
    async def parity_monitor(self):
        while True:
            await self.dut.parity.value_change
            self.uart_monitor.set_parity(self.dut.parity.value)


    @bfm_monitor
    async def output_monitor(self):
        cocotb.start_soon(self.uart_monitor.run())

        id = 1
        while True:
            (data, parity, parity_error, stop_error) = await self.uart_monitor.read()
            assert not parity_error
            assert not stop_error
            item = UartTxOut(item_id=id, data=data)
            self.output_monitor_queue.put_nowait(item)
            id += 1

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
            return UartTxOut(data=0)

        else:
            return UartTxOut(data=item.din)


class RandomSeq(Sequence):
    def items(self) -> list[UartTxItem]:
        out = []

        # Completely random delays, valid signal is default to 0.
        for i in range(20):
            choice = random.choices([0, 1, 2], weights=[70, 15, 15])[0]

            valid = 1
            din = random.randint(0, 255)
            parity = random.choice(list(UartParity))

            if (choice == 0):
                item = UartTxExactDelayItem(din=din, valid=valid, enable=True, parity=parity, hold_valid=False)
            elif (choice == 1):
                item = UartTxUnderDelayItem(din=din, valid=valid, parity=parity, hold_valid=False)
            else:
                item = UartTxOverDelayItem(din=din, valid=valid, parity=parity, hold_valid=False)

            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartTxBfm
    golden_ref = UartGoldenRef
    sequence = RandomSeq
    end_delay_ns=50000
