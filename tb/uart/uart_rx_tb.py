# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import logging
import random

import cocotb
import pyuvm
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cotti_uvm import (
    Bfm,
    GoldenRef,
    InputItem,
    OutputItem,
    Sequence,
    Tester,
)

from tb.drivers.uart_driver import UartDriver, get_parity
from tb.monitors.uart_monitor import UartRxMonitor


class UartRxItem(InputItem):
    def __init__(self, rstN: bool = True, din: int = 0):
        super().__init__(item_id=0, name="uart_rx_item")
        self.rstN = rstN
        self.din = din

    def __eq__(self, other):
        return (
            (self.rstN == other.rstN)
            and (self.din == other.din)
        )

    def __str__(self):
        return f"T: {self.timestamp_ns}ns; din: {self.din:#X}"

    async def delay(self):
        for i in range(random.randint(0, 20)):
            await FallingEdge(self.dut.clk)

class UartRxOut(OutputItem):
    def __init__(self, dout:int=0, parity_error:bool = False):
        super().__init__(item_id=0)
        self.dout = dout
        self.parity_error = parity_error

    def __eq__(self, other):
        return self.dout == other.dout and self.parity_error == other.parity_error

    def __str__(self):
        return f"dout: {self.dout}; parity_error: {self.parity_error}"


class UartRxBfm(Bfm):
    def on_start(self):
        self.baud_rate = 1e6
        clock_x16 = 1e12 / (self.baud_rate * 16)
        Clock(cocotb.top.clk, clock_x16, "ps").start()

    async def reset(self) -> None:
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 1

    async def input_driver(self):
        uart_driver = UartDriver(self.dut.rxd)
        cocotb.start_soon(uart_driver.run())
        uart_driver.set_baud_rate(self.baud_rate)

        while True:
            await FallingEdge(self.dut.clk)
            item = await self.input_driver_queue.get()

            if (not item.rstN):
                self.dut.rstN.value = item.rstN
                continue

            await uart_driver.set_din(item.din)


    async def input_monitor(self):
        """For the input monitor, just acknowledge the fact that
        you have received an UART item, and pass it back."""
        uart_rx_monitor = UartRxMonitor(self.dut.rxd)
        cocotb.start_soon(uart_rx_monitor.run())
        uart_rx_monitor.set_baud_rate(self.baud_rate)

        while True:
            (dout, parity) = await uart_rx_monitor.out_queue.get()

            rstN = bool(self.dut.rstN.value)
            item = UartRxItem(din=dout, rstN=rstN)
            self.input_monitor_queue.put_nowait(item)


    async def output_monitor(self):
        """One valid or parity error per item received."""
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, "ps")
            valid = bool(self.dut.valid.value)
            parity_error = bool(self.dut.parity_error.value)
            dout = int(self.dut.dout.value)

            if (valid or parity_error):
                self.output_monitor_queue.put_nowait(UartRxOut(dout=dout, parity_error=parity_error))


class UartRxGoldenRef(GoldenRef):
    def run(self, item: UartRxItem) -> UartRxOut:
        """UART RX golden ref.

        It receives the data that was meant to be transmitted by the UART, and
        assumes that the same data will be seen at the output, while also
        calculating the expected parity bit.

        The input item must have the following member variables:
        * `rstN`: Negative asserted synchronous reset.
        * `din[7:0]`: Data that was sent through the UART.

        Returns (dout, parity_error), where `dout[8:0]` is the received dataframe
        and `parity_error` indicates whether the parity bit was correct or not.
        """
        if (not item.rstN):
            return UartRxOut(dout=0, parity_error=False)

        else:
            return UartRxOut(dout=item.din, parity_error=get_parity(item.din))


class RandomSeq(Sequence):
    def items(self) -> list[UartRxItem]:
        out = []

        # Send a burst, valid signal always on, so no delay in between signals
        for i in range(10):
            din = random.randint(0, 255)
            item = UartRxItem(din=din)
            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartRxBfm
    golden_ref = UartRxGoldenRef
    sequence = RandomSeq
    end_delay_ns = 100000
    log_level = logging.INFO
