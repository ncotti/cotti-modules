# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import logging
import random

import cocotb
import pyuvm
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, First
from cotti_uvm import (
    Bfm,
    GoldenRef,
    InputItem,
    OutputItem,
    Sequence,
    Tester,
    bfm_monitor,
)

from tb.models.uart_model import UartDriver, UartMonitor, UartParity


class UartRxItem(InputItem):
    def __init__(self, rstN: bool = True, din: int = 0, item_id:int=0,
        parity: UartParity = UartParity.NONE,
        force_parity_error: bool = False,
        force_stop_error: bool = False):
        super().__init__(item_id, name="uart_rx_item")
        self.rstN = rstN
        self.din = din
        self.parity = parity
        self.force_parity_error = force_parity_error
        self.force_stop_error = force_stop_error

    def __eq__(self, other):
        return (
            (self.rstN == other.rstN)
            and (self.din == other.din)
            and (self.parity == other.parity)
            and (self.force_parity_error == other.force_parity_error)
            and (self.force_stop_error == other.force_stop_error)
        )

    def __str__(self):
        return (
            f"T: {self.timestamp_ns}ns; ID: {self.id}; din: {self.din:#X}; "
            f"parity: {self.parity}; force_errors: {self.force_parity_error}, {self.force_stop_error}")

    async def delay(self):
        for i in range(random.randint(20, 40)):
            await FallingEdge(self.dut.clk)

class UartRxOut(OutputItem):
    def __init__(self, item_id:int = 0,
        dout:int=0, valid:bool=False,
        parity_error:bool = False, stop_error: bool = False):
        super().__init__(item_id)
        self.dout = dout
        self.parity_error = parity_error
        self.valid = valid
        self.stop_error = stop_error

    def __eq__(self, other):
        return (
            (self.dout == other.dout)
            and (self.parity_error == other.parity_error)
            and (self.stop_error == other.stop_error)
            and (self.valid == other.valid)
        )

    def __str__(self):
        return (f"T: {self.timestamp_ns}ns; ID: {self.id}; dout: {self.dout:#X}; "
            f"valid: {self.valid}; errors: {self.parity_error}, {self.stop_error}")


class UartRxBfm(Bfm):

    def on_start(self):
        self.baud_rate = 1e6
        clock_x16 = 1e12 / (self.baud_rate * 16)
        Clock(cocotb.top.clk, clock_x16, "ps").start()

        self.uart_monitor = UartMonitor(self.dut.rxd, baud_rate=self.baud_rate, autostart=False)

    async def reset(self) -> None:
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 1

    async def input_driver(self):
        uart_driver = UartDriver(data_lane=self.dut.rxd,
            baud_rate=self.baud_rate, autostart=True)

        self.dut.enable.value = 1

        while True:
            await FallingEdge(self.dut.clk)
            item = await self.input_driver_queue.get()

            if (not item.rstN):
                self.dut.rstN.value = item.rstN
                continue

            self.dut.parity.value = item.parity
            await uart_driver.write(data=item.din, parity=item.parity,
                force_parity_error=item.force_parity_error, force_stop_error=item.force_stop_error)


    @bfm_monitor
    async def input_monitor(self):
        cocotb.start_soon(self.uart_monitor.run())

        id = 1
        while True:
            (dout, parity, parity_error, stop_error) = await self.uart_monitor.read()

            rstN = bool(self.dut.rstN.value)
            item = UartRxItem(din=dout, rstN=rstN, item_id=id, parity=parity,
                force_parity_error=parity_error, force_stop_error=stop_error)
            self.input_monitor_queue.put_nowait(item)
            id += 1

    @bfm_monitor
    async def parity_monitor(self):
        while True:
            await self.dut.parity.value_change
            self.uart_monitor.set_parity(self.dut.parity.value)


    @bfm_monitor
    async def output_monitor(self):
        """One valid or parity error per item received."""
        id = 1
        while True:
            await FallingEdge(self.dut.clk)
            valid = bool(self.dut.valid.value)
            parity_error = bool(self.dut.parity_error.value)
            stop_error = bool(self.dut.stop_error.value)
            dout = int(self.dut.dout.value)

            if (valid or parity_error or stop_error):
                item = UartRxOut(item_id=id, dout=dout,
                    valid=valid, parity_error=parity_error, stop_error=stop_error)
                self.output_monitor_queue.put_nowait(item)
                id += 1

    @bfm_monitor
    async def concurrent_assertion_valid(self):
        """If an output is valid, it should not have parity or stop errors."""
        while True:
            await First(self.dut.valid.rising_edge,
                self.dut.parity_error.rising_edge,
                self.dut.stop_error.rising_edge)

            valid = bool(self.dut.valid.value)
            parity_error = bool(self.dut.parity_error.value)
            stop_error = bool(self.dut.stop_error.value)

            if (valid):
                assert not parity_error and not stop_error
            if (parity_error or stop_error):
                assert not valid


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
            return UartRxOut()

        else:
            return UartRxOut(dout=item.din,
                valid=((not item.force_parity_error) and (not item.force_stop_error)),
                parity_error=item.force_parity_error, stop_error=item.force_stop_error)


class RandomSeq(Sequence):
    def items(self) -> list[UartRxItem]:
        out = []

        # Send a burst, valid signal always on, so no delay in between signals
        for i in range(10):
            din = random.randint(0, 255)
            parity = random.choice(list(UartParity))
            force_parity_error = random.choices([False, True], weights=[90, 10])[0]
            force_stop_error = random.choices([False, True], weights=[90, 10])[0]
            item = UartRxItem(
                din=din,
                parity=parity,
                force_parity_error=force_parity_error,
                force_stop_error=force_stop_error)
            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartRxBfm
    golden_ref = UartRxGoldenRef
    sequence = RandomSeq
    end_delay_ns = 100000
    log_level = logging.INFO
