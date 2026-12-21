# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random
import logging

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
    InputItem,
    Sequence,
    Tester,
    bfm_monitor,
)
from register import *

from tb.models.uart_model import UartMonitor, UartParity


class UartTxItem(InputItem):
    def __init__(self, item_id: int = 0, data: int = 0, parity: UartParity = UartParity.NONE):
        super().__init__(item_id=item_id)
        self.data = data
        self.parity = parity

    def __eq__(self, other) -> bool:
        return (self.data == other.data) and (self.parity == other.parity)

    def __str__(self) -> str:
        return f"T: {self.timestamp_ns}; ID: {self.id}, data: {self.data}, parity: {self.parity}"


class RegInput(InputItem):
    def __init__(
        self,
        item_id: int = 0,
        rstN: bool = True,
        reg_addr: int = 0,
        reg_din: int = 0,
        we: bool = False,
    ):
        super().__init__(item_id=item_id)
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
        return (
            f"T: {self.timestamp_ns}ns; ID: {self.id}; "
            f"reg_addr: {self.reg_addr:#X}; we: {self.we}; reg_din: {self.reg_din}"
        )


class RegOut(OutputItem):
    def __init__(self, item_id: int = 0, reg_dout: int = 0):
        super().__init__(item_id=item_id)
        self.reg_dout = reg_dout

    def __eq__(self, other):
        return self.reg_dout == other.reg_dout

    def __str__(self):
        return f"T: {self.timestamp_ns}; id: {self.id}, reg_dout: {self.reg_dout}"


REGS = RegisterFile(
    registers=[
        (0x0000, "VERSION", RoRegister(default=0xABC)),
        (0x0004, "DATA", WoRegister(default=0)),
        (0x0008, "STATUS", RwRegister(default=0)),
        (0x000C, "FLAG", RwRegister(default=0)),
        (0x0010, "INTEGER_DIV", RwRegister(default=0)),
        (0x0014, "FRACTIONAL_NUM_DIV", RwRegister(default=0)),
        (0x0018, "FRACTIONAL_DEN_DIV", RwRegister(default=0)),
    ]
)


class UartBfm(Bfm):
    def on_start(self):
        self.clk_ns = 2
        self.integer_div = REGS.read("INTEGER_DIV")
        self.fractional_num_div = REGS.read("FRACTIONAL_NUM_DIV")
        self.fractional_den_div = REGS.read("FRACTIONAL_DEN_DIV")
        Clock(cocotb.top.clk, self.clk_ns, "ns").start()

        self.uart_monitor = UartMonitor(
            self.dut.txd, baud_rate=0, parity=UartParity.NONE, autostart=False
        )

    def calculate_baud_rate(self) -> int:
        if self.fractional_den_div == 0:
            return 0

        div = self.integer_div + self.fractional_num_div / self.fractional_den_div
        baud_rate = 1e9 / (self.clk_ns * 16 * div)
        print(baud_rate)
        print(div)
        return baud_rate

    async def reset(self) -> None:
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 1

        self.dut.reg_addr.value = 0
        self.dut.reg_din.value = 0
        self.dut.we.value = 0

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

    @bfm_monitor
    async def register_input_monitor(self):
        item_id = 1
        while True:
            await RisingEdge(self.dut.clk)
            we = bool(self.dut.we.value)
            rstN = bool(self.dut.rstN.value)
            reg_addr = int(self.dut.reg_addr.value)
            reg_din = int(self.dut.reg_din.value)

            item = RegInput(item_id=item_id, rstN=rstN, reg_addr=reg_addr, reg_din=reg_din, we=we)
            self.input_monitor_queue.put_nowait(item)
            item_id += 1

    @bfm_monitor
    async def register_output_monitor(self):
        item_id = 1
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, "ps")
            reg_dout = int(self.dut.reg_dout.value)
            item = RegOut(item_id=item_id, reg_dout=reg_dout)
            self.output_monitor_queue.put_nowait(item)
            item_id += 1

    @bfm_monitor
    async def uart_tx_input_monitor(self):
        item_id = 1
        while True:
            await RisingEdge(self.dut.clk)
            we = bool(self.dut.we.value)
            reg_addr = int(self.dut.reg_addr.value)

            if we and reg_addr == REGS.address("DATA"):
                reg_din = int(self.dut.reg_din.value)
                item = UartTxItem(item_id=item_id, data=reg_din, parity=UartParity.NONE)
                self.input_monitor_queue.put_nowait(item)
                item_id += 1

    @bfm_monitor
    async def uart_tx_output_monitor(self):
        self.uart_monitor.start()
        item_id = 1
        while True:
            (data, parity, parity_error, stop_error) = await self.uart_monitor.read()
            assert not stop_error
            assert not parity_error

            item = UartTxItem(item_id=item_id, data=data, parity=parity)
            self.output_monitor_queue.put_nowait(item)
            item_id += 1

    @bfm_monitor
    async def baud_rate_monitor(self):
        while True:
            await RisingEdge(self.dut.clk)
            we = bool(self.dut.we.value)
            reg_addr = int(self.dut.reg_addr.value)
            if we:
                reg_din = int(self.dut.reg_din.value)

                if reg_addr == REGS.address("INTEGER_DIV"):
                    self.integer_div = reg_din
                elif reg_addr == REGS.address("FRACTIONAL_NUM_DIV"):
                    self.fractional_num_div = reg_din
                elif reg_addr == REGS.address("FRACTIONAL_DEN_DIV"):
                    self.fractional_den_div = reg_din
                else:
                    continue

                baud_rate = self.calculate_baud_rate()
                self.uart_monitor.set_baud_rate(baud_rate)

    # @bfm_monitor
    # async def parity_monitor(self):
    #     while True:
    #         await RisingEdge(self.dut.clk)
    #         we = bool(self.dut.we.value)
    #         reg_addr = int(self.dut.reg_addr.value)
    #         if (we and):
    #             reg_din = int(self.dut.reg_din.value)

    #             if (reg_addr == REGS.address("INTEGER_DIV")):
    #                 self.integer_div = reg_din
    #             elif (reg_addr == REGS.address("FRACTIONAL_NUM_DIV")):
    #                 self.fractional_num_div = reg_din
    #             elif (reg_addr == REGS.address("FRACTIONAL_DEN_DIV")):
    #                 self.fractional_den_div = reg_din
    #             else:
    #                 continue

    #             baud_rate = self.calculate_baud_rate()
    #             self.uart_monitor.set_baud_rate(baud_rate)


class UartGoldenRef(GoldenRef):
    def __init__(self):
        self.reg_dout = 0

    def run(self, items: RegInput | UartTxItem) -> RegOut | UartTxItem:

        if not isinstance(items, list):
            items = [items]

        out = []
        for item in items:
            if isinstance(item, RegInput):
                if not item.rstN:
                    self.reg_dout = 0
                    REGS.reset_all()
                    out.append(RegOut(reg_dout=0))

                if item.we:
                    REGS.write(item.reg_addr, item.reg_din)

                self.reg_dout = REGS.read(item.reg_addr)
                out.append(RegOut(reg_dout=self.reg_dout))

            else:
                out.append(item)
                # out.append(UartTxItem(data=item.data, parity=item.parity))

        return out


class RandomSeq(Sequence):
    def items(self) -> list[InputItem]:
        out = []

        # Read all registers default values:
        for addr in REGS.addresses():
            value = random.randint(0, 2**32 - 1)
            item = RegInput(reg_addr=addr, reg_din=value, we=False)
            out.append(item)

        # # Write to all registers
        # for addr in REGS.addresses():
        #     value = random.randint(0, 2**32-1)
        #     item = UartItem(reg_addr=addr, reg_din=value, we=True)
        #     out.append(item)

        # # Read all registers after they have been written
        # for addr in REGS.addresses():
        #     value = random.randint(0, 2**32-1)
        #     item = UartItem(reg_addr=addr, reg_din=value, we=False)
        #     out.append(item)

        # Set UART divider
        # INT = 4
        # NUM = 0
        # DIV = 1
        item = RegInput(reg_addr=REGS.address("INTEGER_DIV"), reg_din=4, we=True)
        out.append(item)

        item = RegInput(reg_addr=REGS.address("FRACTIONAL_NUM_DIV"), reg_din=0, we=True)
        out.append(item)

        item = RegInput(reg_addr=REGS.address("FRACTIONAL_DEN_DIV"), reg_din=1, we=True)
        out.append(item)

        # Write new value
        item = RegInput(reg_addr=REGS.address("DATA"), reg_din=0x5A, we=True)
        out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartBfm
    golden_ref = UartGoldenRef
    sequence = RandomSeq
    end_delay_ns = 10000
    log_level = logging.INFO
