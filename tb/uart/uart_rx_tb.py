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

from cocotb.simtime import get_sim_time

class UartItem(Item):
    def __init__(self, rstN: bool = True, din: int = 0):
        super().__init__("item")
        self.rstN = rstN
        self.din = din

    def __eq__(self, other):
        return (
            (self.rstN == other.rstN)
            and (self.din == other.din)
        )

    def __str__(self):
        return f"T: {self.timestamp_ns}ns; din: {self.din:#X}"

    async def delay(self, item):
        for i in range(random.randint(0, 20)):
            await FallingEdge(self.dut.clk)


def get_parity(n: int) -> bool:
    """Return True if n has odd parity, False if it has even parity."""
    parity = False

    while n:
        parity = not parity
        n &= n - 1

    return parity

def golden_ref(item: UartItem) -> tuple[int, bool]:

    if (not item.rstN):
        return (0, False)

    else:
        return (item.din, get_parity(item.din))


class UartBfm(Bfm):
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
                self.output_monitor_queue.put_nowait((dout, parity_error))

class RandomSeq(Sequence):
    def items(self) -> list[UartItem]:
        out = []

        # Send a burst, valid signal always on, so no delay in between signals
        for i in range(10):
            din = random.randint(0, 255)
            item = UartItem(din=din)
            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartBfm
    golden_ref = golden_ref
    sequence = RandomSeq
    end_delay_ns = 1000
