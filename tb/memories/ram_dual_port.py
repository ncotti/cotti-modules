# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import logging
import random
from enum import Enum

import cocotb
import pyuvm
from cocotb.clock import Clock
from cocotb.queue import QueueEmpty
from cocotb.triggers import FallingEdge, First, RisingEdge, Timer
from cotti_uvm import (
    Bfm,
    Coverage,
    GoldenRef,
    InputItem,
    OutputItem,
    Sequence,
    Tester,
    bfm_monitor,
    config_db_get,
    config_db_set,
)

##? DATA_WIDTH=32 DATA_LANE_WIDTH=8 ADDR_WIDTH_WORDS=3
##? DATA_WIDTH=16 DATA_LANE_WIDTH=8 ADDR_WIDTH_WORDS=4
##? DATA_WIDTH=8 DATA_LANE_WIDTH=8 ADDR_WIDTH_WORDS=2
##? DATA_WIDTH=15 DATA_LANE_WIDTH=5 ADDR_WIDTH_WORDS=4

class RamItem(InputItem):
    def __init__(self, raddr: int, waddr: int, we: int, wdata: int, is_write=False):
        super().__init__(item_id=0)
        self.raddr = raddr
        self.waddr = waddr
        self.we = we
        self.wdata = wdata
        self.is_write = is_write

    def __eq__(self, other) -> bool:
        return (self.addr == other.addr) and (self.we == other.we) and (self.wdata == other.wdata)

    def __str__(self) -> str:
        return f"Timestamp: {self.timestamp_ns}ns; raddr: {self.raddr}; waddr: {self.waddr}; we: {self.we}; wdata: {self.wdata}"

class RamOut(OutputItem):
    def __init__(self, wdata:int =0, rdata:int = 0):
        super().__init__(item_id=0)
        self.rdata = rdata
        self.wdata = wdata

    def __eq__(self, other):
        return self.rdata == other.rdata and self.wdata == other.wdata

    def __str__(self):
        return f"rdata: {self.rdata}, wdata: {self.wdata}"


class RamDualPortGoldenRef(GoldenRef):
    def __init__(self):
        self.ram = []
        self.read_timestamp = 0
        self.write_timestamp = 0
        self.ram_rdata = 0
        self.ram_wdata = 0

        self.rclk_t = config_db_get("RCLK_T")
        self.wclk_t = config_db_get("WCLK_T")
        self.data_width = config_db_get("DATA_WIDTH")
        self.data_lane_width = config_db_get("DATA_LANE_WIDTH")
        self.we_bits = int(self.data_width / self.data_lane_width)

        for _ in range(config_db_get("SIZE")):
            self.ram.append(0)

        self.ram_dirty = self.ram.copy()

    def run(self, items: RamItem | list[RamItem]) -> RamOut:
        """RAM golden reference model.

        This model assumes that all signals are sampled at the falling edge of
        their respective clocks.

        Operations that happen at the falling edge of the "wclk" have a "we != 0",
        while operations at the falling edge of "rclk" have "we == 0"
        """
        if not isinstance(items, list):
            items = [items]

        for item in items:
            if item.is_write and item.timestamp_ns > self.write_timestamp + self.wclk_t:
                # If this operation is happening after the previous writing
                # rising edge, then update the reader's output
                self.write_timestamp = int(item.timestamp_ns / self.wclk_t) * self.wclk_t
                self.ram_wdata = self.ram_dirty[item.waddr]

            if item.we != 0:
                # The operation performed here is to only write on the corresponding
                # data lane.
                # E.g., for DATA_WIDTH = 8 && DATA_LANE_WIDTH = 4:
                # 0bxxxxxxxx    mask would be 2**4 -1 = 15  =0b1111
                # 0bxxxxyyyy    Write first lane (if we = 0bx1)
                # 0byyyyxxxx    Write second lane (if we = 0b1x)
                wdata = self.ram_dirty[item.waddr]
                mask = (2**self.data_lane_width) - 1
                for i in range(self.we_bits):
                    if item.we & (1 << i) != 0:
                        wdata &= ~(mask << (i * self.data_lane_width))
                        wdata |= item.wdata & (mask << (i * self.data_lane_width))

                self.ram_dirty[item.waddr] = wdata

            # If the current operation happens before the next reading cycle, it
            # means that the values written should be available for reading.
            if items[0].timestamp_ns < self.read_timestamp + self.rclk_t:
                self.ram = self.ram_dirty.copy()

            # If this operation is happening after the previous reading
            # rising edge, then update the reader's output
            if item.timestamp_ns > self.read_timestamp + self.rclk_t:
                self.read_timestamp = int(items[0].timestamp_ns / self.rclk_t) * self.rclk_t
                self.ram_rdata = self.ram[items[0].raddr]

        return RamOut(wdata=self.ram_wdata, rdata=self.ram_rdata)


class RamBfm(Bfm):
    async def reset(self):
        await FallingEdge(self.dut.rclk)
        self.dut.raddr.value = 0
        await FallingEdge(self.dut.rclk)

        for i in range(self.size):
            await FallingEdge(self.dut.wclk)
            self.dut.waddr.value = i
            self.dut.we.value = self.max_we
            self.dut.wdata.value = random.randint(0, 2 ** (self.data_width - 1))

        await FallingEdge(self.dut.wclk)
        self.dut.waddr.value = 0
        self.dut.we.value = 0
        self.dut.wdata.value = 0

    def on_start(self):
        rclk_t = random.randint(2, 24)
        wclk_t = random.randint(2, 24)

        Clock(cocotb.top.rclk, rclk_t, "ns").start()
        Clock(cocotb.top.wclk, wclk_t, "ns").start()

        config_db_set("RCLK_T", rclk_t)
        config_db_set("WCLK_T", wclk_t)

        self.data_width = int(self.dut.DATA_WIDTH.value)
        config_db_set("DATA_WIDTH", self.data_width)

        self.data_lane_width = int(self.dut.DATA_LANE_WIDTH.value)
        config_db_set("DATA_LANE_WIDTH", self.data_lane_width)

        self.size = 2 ** int(self.dut.ADDR_WIDTH_WORDS.value)
        config_db_set("SIZE", self.size)

        self.max_we = int(2 ** (self.data_width / self.data_lane_width) - 1)
        config_db_set("MAX_WE", self.max_we)

    async def input_driver(self):
        self.dut.raddr.value = 0
        self.dut.waddr.value = 0
        self.dut.we.value = 0
        self.dut.wdata.value = 0
        while True:
            await First(FallingEdge(self.dut.wclk), FallingEdge(self.dut.rclk))
            try:
                item = self.input_driver_queue.get_nowait()
                if self.dut.wclk.value == 0:
                    self.dut.waddr.value = item.waddr
                    self.dut.we.value = item.we
                    self.dut.wdata.value = item.wdata

                if self.dut.rclk.value == 0:
                    self.dut.raddr.value = item.raddr
            except QueueEmpty:
                pass

    @bfm_monitor
    async def read_port_input_monitor(self):
        """Write values are all set to zero, indicating that no write operation
        should be performed.
        """
        while True:
            await RisingEdge(self.dut.rclk)
            await Timer(1, "ps")
            raddr = int(self.dut.raddr.value)
            item = RamItem(
                raddr=raddr,
                waddr=0,
                we=0,
                wdata=0,
            )
            self.input_monitor_queue.put_nowait(item)

    @bfm_monitor
    async def write_port_input_monitor(self):
        """Write port input monitor."""
        while True:
            await RisingEdge(self.dut.wclk)
            await Timer(1, "ps")
            raddr = int(self.dut.raddr.value)
            waddr = int(self.dut.waddr.value)
            we = int(self.dut.we.value)
            wdata = int(self.dut.wdata.value)
            item = RamItem(
                raddr=raddr,
                waddr=waddr,
                we=we,
                wdata=wdata,
                is_write=True,
            )
            self.input_monitor_queue.put_nowait(item)

    @bfm_monitor
    async def read_port_output_monitor(self):
        """Read port output monitor"""
        while True:
            await RisingEdge(self.dut.rclk)
            await Timer(1, "ps")
            rdata = int(self.dut.rdata.value)
            rwdata = int(self.dut.rwdata.value)
            self.output_monitor_queue.put_nowait(RamOut(rdata=rdata, wdata=rwdata))

    @bfm_monitor
    async def write_port_output_monitor(self):
        """Write port output monitor"""
        while True:
            await RisingEdge(self.dut.wclk)
            await Timer(1, "ps")
            rdata = int(self.dut.rdata.value)
            rwdata = int(self.dut.rwdata.value)
            self.output_monitor_queue.put_nowait(RamOut(rdata=rdata, wdata=rwdata))


class RamEnum(Enum):
    FIRST_RADDR = 0
    LAST_RADDR = 1
    MULTIPLE_RW = 2
    WE_NONE = 3
    WE_FULL = 4
    WE_SOME = 5
    RW_SAME_ADDR = 6
    FIRST_WADDR = 7
    LAST_WADDR = 8


class RamCoverage(Coverage):
    coverage_enum = RamEnum
    min_coverage_percentage = 80

    def build_phase(self):
        super().build_phase()

        self.ram_size = config_db_get("SIZE")
        self.max_we = config_db_get("MAX_WE")

        self.read_counter = []
        self.write_counter = []
        for i in range(self.ram_size):
            self.read_counter.append(0)
            self.write_counter.append(0)

    def item_to_coverage(self, item: RamItem, output) -> list[RamEnum]:
        out = []

        self.read_counter[item.raddr] += 1
        self.write_counter[item.waddr] += 1

        if item.raddr == 0:
            out.append(RamEnum.FIRST_RADDR)

        elif item.raddr == self.ram_size - 1:
            out.append(RamEnum.LAST_RADDR)

        if item.waddr == 0:
            out.append(RamEnum.FIRST_WADDR)

        elif item.waddr == self.ram_size - 1:
            out.append(RamEnum.LAST_WADDR)

        if item.we == 0:
            out.append(RamEnum.WE_NONE)

        elif item.we == self.max_we:
            out.append(RamEnum.WE_FULL)
            if self.max_we == 1:
                out.append(RamEnum.WE_SOME)

        else:
            out.append(RamEnum.WE_SOME)

        if item.waddr == item.raddr:
            out.append(RamEnum.RW_SAME_ADDR)

        if (self.read_counter[item.raddr] > 3 and self.write_counter[item.raddr] > 3) or (
            self.read_counter[item.waddr] > 3 and self.write_counter[item.waddr] > 3
        ):
            out.append(RamEnum.MULTIPLE_RW)

        return out


class RamSequence(Sequence):
    def __init__(self, name):
        super().__init__(name)
        self.ram_size = config_db_get("SIZE")
        self.data_lane_width = config_db_get("DATA_LANE_WIDTH")
        self.data_width = config_db_get("DATA_WIDTH")
        self.max_we = config_db_get("MAX_WE")

    def items(self) -> list[RamItem]:
        out = []

        for _ in range(self.ram_size * 4 + 20):
            item = RamItem(
                raddr=random.randint(0, self.ram_size - 1),
                waddr=random.randint(0, self.ram_size - 1),
                we=random.randint(0, self.max_we),
                wdata=random.randint(0, (2**self.data_width - 1)),
            )
            out.append(item)
        return out


@pyuvm.test()
class Test(Tester):
    bfm = RamBfm
    golden_ref = RamDualPortGoldenRef
    sequence = RamSequence
    coverage = RamCoverage
    end_delay_ns = 20
    log_level = logging.INFO
