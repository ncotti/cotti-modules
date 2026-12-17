# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random

import cocotb
from cocotb.clock import Clock
from cocotb.queue import QueueEmpty
from cocotb.simtime import get_sim_time
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cotti_uvm import (
    Bfm,
    GoldenRef,
    InputItem,
    OutputItem,
)


# TODO put in cotti-uvm common
def get_parity(n: int) -> bool:
    """Return True if n has odd parity, False if it has even parity."""
    parity = False

    while n:
        parity = not parity
        n &= n - 1

    return parity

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
        Clock(cocotb.top.clk, 2, "ns").start()

    def noise(self, i: int, value: bool) -> bool:
        """Bit flips the given value, with a 20% chance.

        Only one in three values may be flipped, which guarantees that there
        will always be at least 2 out of three correct values.
        """
        if (i % 3 == 0):
            add_noise = random.randint(1, 100) > 80
        else:
            add_noise = False

        if (add_noise):
            value = not value

        return value

    async def reset(self) -> None:
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 1

    async def input_driver(self):
        self.dut.rxd.value = 1

        while True:
            await FallingEdge(self.dut.clk)
            try:
                item = self.input_driver_queue.get_nowait()

                if (not item.rstN):
                    self.dut.rstN.value = item.rstN
                    continue

                item.timestamp = get_sim_time("step")
                item.timestamp_ns = get_sim_time("ns")
                item.timestamp_ps = get_sim_time("ps")
                self.input_monitor_queue.put_nowait(item)

                # Start
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, False)
                    await FallingEdge(self.dut.clk)

                # Bit0
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, bool(item.din & 0b00000001))

                    await FallingEdge(self.dut.clk)
                # Bit1
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, bool(item.din & 0b00000010))
                    await FallingEdge(self.dut.clk)
                # Bit2
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, bool(item.din & 0b00000100))
                    await FallingEdge(self.dut.clk)
                # Bit3
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, bool(item.din & 0b00001000))
                    await FallingEdge(self.dut.clk)
                # Bit4
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, bool(item.din & 0b00010000))
                    await FallingEdge(self.dut.clk)
                # Bit5
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, bool(item.din & 0b00100000))
                    await FallingEdge(self.dut.clk)
                # Bit6
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, bool(item.din & 0b01000000))
                    await FallingEdge(self.dut.clk)
                # Bit7
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, bool(item.din & 0b10000000))
                    await FallingEdge(self.dut.clk)
                # Parity
                for i in range(16):
                    self.dut.rxd.value = self.noise(i, get_parity(item.din))
                    await FallingEdge(self.dut.clk)
                # Stop
                for i in range(15):
                    self.dut.rxd.value = self.noise(i, True)
                    await FallingEdge(self.dut.clk)

            except QueueEmpty:
                # Idle
                self.dut.rxd.value = 1

    async def input_monitor(self):
        """For the input monitor, just acknowledge the fact that
        you have received an UART item, and pass it back."""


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