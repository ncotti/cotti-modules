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
    GoldenRef,
    InputItem,
    OutputItem,
    Sequence,
    Tester,
    bfm_monitor,
    config_db_get,
    config_db_set,
)

##? DATA_WIDTH=32 SIZE_WORDS=8
##? DATA_WIDTH=16 SIZE_WORDS=5
##? DATA_WIDTH=25 SIZE_WORDS=3
##? DATA_WIDTH=7 SIZE_WORDS=2
##? DATA_WIDTH=7 SIZE_WORDS=1


class FifoItem(InputItem):
    def __init__(
        self,
        read_op: bool = True,
        rstN: bool = True,
        wdin: int = 0,
        wpush: bool = False,
        rpop: bool = False,
    ):
        super().__init__(item_id=0, name="fifo_item")
        self.read_op = read_op
        self.wdin = wdin
        self.wpush = wpush
        self.rpop = rpop
        self.rstN = rstN

    def __eq__(self, other):
        return (
            (self.read_op == other.read_op)
            and (self.wdin == other.wdin)
            and (self.wpush == other.wpush)
            and (self.rpop == other.rpop)
        )

    def __str__(self):
        return f"T: {self.timestamp_ns}ns; read_op: {self.read_op}; wdin: {self.wdin:#X}; wpush: {self.wpush}; rpop: {self.rpop}"


class FifoOut(OutputItem):
    def __init__(
        self,
        rdata: int,
        rempty: bool,
        wfull: bool,
        rnum: int,
        wnum: int,
    ):
        super().__init__(item_id=0)
        self.rdata = rdata
        self.rempty = rempty
        self.wfull = wfull
        self.rnum = rnum
        self.wnum = wnum

    def __eq__(self, other):
        return (
            (self.rdata == other.rdata)
            and (self.rempty == other.rempty)
            and (self.wfull == other.wfull)
            and (self.rnum == other.rnum)
            and (self.wnum == other.wnum)
        )

    def __str__(self):
        return f"Rdata: {self.rdata:#X}, wnum: {self.wnum}, rnum: {self.rnum}, rempty: {self.rempty}, wfull: {self.wfull}"

class AsyncFifoGoldenRef(GoldenRef):
    def __init__(self):
        self.fifo = []

        self.wnum = 0
        self.rnum = 0
        self.fifo_output = 0

        # Pipelined total writes
        self.total_writes = 0
        self.total_writes_x = 0
        self.total_writes_sync = 0

        # Pipelined total reads
        self.total_reads = 0
        self.total_reads_x = 0
        self.total_reads_sync = 0

    def run(self, items: FifoItem | list[FifoItem]) -> FifoOut:
        size_words = config_db_get("SIZE_WORDS")
        prev_total_reads = self.total_reads
        prev_total_writes = self.total_writes

        if not isinstance(items, list):
            items = [items]

        # FIFO read/write
        rdata = self.fifo_output
        for item in items:
            if item.read_op:
                # Read operation. Only use read signals.
                if not item.rstN:
                    self.total_reads = 0
                    rdata = 0
                elif item.rpop and self.rnum > 0:
                    rdata = self.fifo.pop(0)
                    self.total_reads += 1

            else:
                # Write operation. Only use write signals.
                if not item.rstN:
                    self.total_writes = 0
                    prev_total_writes = 0
                    self.fifo = []
                elif item.wpush and self.wnum < size_words:
                    self.fifo.append(item.wdin)
                    self.total_writes += 1

        # Updated values after rising edge
        for item in items:
            if item.read_op:
                if not item.rstN:
                    self.rnum = 0
                    self.total_writes_x = 0
                    self.total_writes_sync = 0
                else:
                    self.rnum = self.total_writes_sync - self.total_reads
                    self.total_writes_sync = self.total_writes_x
                    self.total_writes_x = prev_total_writes

            else:
                if not item.rstN:
                    self.wnum = 0
                    self.total_reads_sync = 0
                    self.total_reads_x = 0
                else:
                    self.wnum = self.total_writes - self.total_reads_sync
                    self.total_reads_sync = self.total_reads_x
                    self.total_reads_x = prev_total_reads

        assert len(self.fifo) <= size_words

        self.fifo_output = rdata
        rempty = self.rnum == 0
        wfull = self.wnum == size_words

        return FifoOut(rdata=rdata, rempty=rempty, wfull=wfull, rnum=self.rnum, wnum=self.wnum)


class FifoBfm(Bfm):
    def on_start(self):
        rclk_t = random.randint(2, 24)
        wclk_t = random.randint(2, 24)

        Clock(cocotb.top.rclk, rclk_t, "ns").start()
        Clock(cocotb.top.wclk, wclk_t, "ns").start()

        config_db_set("RCLK_T", rclk_t)
        config_db_set("WCLK_T", wclk_t)

        self.data_width = int(self.dut.DATA_WIDTH.value)
        self.size_words = int(self.dut.SIZE_WORDS.value)
        config_db_set("DATA_WIDTH", self.data_width)
        config_db_set("SIZE_WORDS", self.size_words)

    async def reset(self) -> None:
        await FallingEdge(self.dut.rclk)
        await Timer(1, "ps")
        self.dut.rstN.value = 0
        await gather(RisingEdge(self.dut.rclk), RisingEdge(self.dut.wclk))
        await Timer(1, "ps")
        self.dut.rstN.value = 1

    async def input_driver(self):
        self.dut.wdin.value = 0
        self.dut.wpush.value = 0
        self.dut.rpop.value = 0
        self.dut.rstN.value = 1
        while True:
            await First(FallingEdge(self.dut.wclk), FallingEdge(self.dut.rclk))
            try:
                item = self.input_driver_queue.get_nowait()

                if self.dut.wclk.value == 0:
                    self.dut.wdin.value = item.wdin
                    self.dut.wpush.value = item.wpush

                if self.dut.rclk.value == 0:
                    self.dut.rpop.value = item.rpop

                if not item.rstN:
                    await self.reset()
            except QueueEmpty:
                if self.dut.wclk.value == 0:
                    self.dut.wpush.value = 0

                if self.dut.rclk.value == 0:
                    self.dut.rpop.value = 0

    @bfm_monitor
    async def read_port_input_monitor(self):
        """Read port."""
        while True:
            await RisingEdge(self.dut.rclk)
            await Timer(1, "ps")
            rpop = bool(self.dut.rpop.value)
            rstN = bool(self.dut.rstN.value)

            item = FifoItem(read_op=True, rstN=rstN, rpop=rpop)
            self.input_monitor_queue.put_nowait(item)

    @bfm_monitor
    async def write_port_input_monitor(self):
        """Write port."""
        while True:
            await RisingEdge(self.dut.wclk)
            await Timer(1, "ps")
            wpush = bool(self.dut.wpush.value)
            wdin = int(self.dut.wdin.value)
            rstN = bool(self.dut.rstN.value)

            item = FifoItem(read_op=False, rstN=rstN, wpush=wpush, wdin=wdin)
            self.input_monitor_queue.put_nowait(item)

    @bfm_monitor
    async def read_port_output_monitor(self):
        """Read port."""
        while True:
            await RisingEdge(self.dut.rclk)
            await Timer(1, "ps")

            rnum = int(self.dut.rnum.value)
            rempty = bool(self.dut.rempty.value)
            rdata = int(self.dut.rdata.value)
            wnum = int(self.dut.wnum.value)
            wfull = bool(self.dut.wfull.value)

            out = FifoOut(
                rdata=rdata,
                rempty=rempty,
                wfull=wfull,
                rnum=rnum,
                wnum=wnum,
            )
            self.output_monitor_queue.put_nowait(out)

    @bfm_monitor
    async def write_port_output_monitor(self):
        """Write port."""
        while True:
            await RisingEdge(self.dut.wclk)
            await Timer(1, "ps")

            rnum = int(self.dut.rnum.value)
            rempty = bool(self.dut.rempty.value)
            rdata = int(self.dut.rdata.value)
            wnum = int(self.dut.wnum.value)
            wfull = bool(self.dut.wfull.value)

            out = FifoOut(
                rdata=rdata,
                rempty=rempty,
                wfull=wfull,
                rnum=rnum,
                wnum=wnum,
            )
            self.output_monitor_queue.put_nowait(out)


class FifoEnum(Enum):
    FULL = 0
    EMPTY = 1
    NO_POP_NO_PUSH = 2
    NO_POP_PUSH = 3
    POP_NO_PUSH = 4
    PUSH_ON_FULL = 6
    POP_ON_EMPTY = 7
    RESET_AND_NOT_EMPTY = 10


class FifoCoverage(Coverage):
    coverage_enum = FifoEnum
    min_coverage_percentage = 60

    def item_to_coverage(self, item: FifoItem, output: FifoOut) -> list[FifoEnum]:
        out = []
        if output.rempty:
            out.append(FifoEnum.EMPTY)

        if output.wfull:
            out.append(FifoEnum.FULL)

        if not item.rpop and not item.wpush:
            out.append(FifoEnum.NO_POP_NO_PUSH)
        elif not item.rpop and item.wpush:
            out.append(FifoEnum.NO_POP_PUSH)
        elif item.rpop and not item.wpush:
            out.append(FifoEnum.POP_NO_PUSH)

        if item.wpush and output.wfull:
            out.append(FifoEnum.PUSH_ON_FULL)

        if item.rpop and output.rempty:
            out.append(FifoEnum.POP_ON_EMPTY)

        if not item.rstN:
            out.append(FifoEnum.RESET_AND_NOT_EMPTY)

        return out


class RandomSeq(Sequence):
    def items(self) -> list[FifoItem]:
        out = []
        size_words = config_db_get("SIZE_WORDS")
        data_width = config_db_get("DATA_WIDTH")

        # More likely push than pop, fill the FIFO
        pushed_words = 0
        while pushed_words < size_words + 30:
            for i in range(size_words * 5):
                wpush = random.choices([0, 1], weights=[20, 80])[0]
                rpop = random.choices([0, 1], weights=[80, 20])[0]
                item = FifoItem(
                    wdin=random.randint(0, (2**data_width) - 1),
                    wpush=wpush,
                    rpop=rpop,
                )
                out.append(item)
                if wpush and not rpop:
                    pushed_words += 1

        # More likely pop than push, empty the fifo
        while pushed_words > -20:
            wpush = random.choices([0, 1], weights=[80, 20])[0]
            rpop = random.choices([0, 1], weights=[20, 80])[0]
            item = FifoItem(
                wdin=random.randint(0, (2**data_width) - 1),
                wpush=wpush,
                rpop=rpop,
            )
            out.append(item)
            if rpop and not wpush:
                pushed_words -= 1

        # Sprinkle some reset behavior
        for i in range(size_words * 4 + 30):
            item = FifoItem(
                wdin=random.randint(0, (2**data_width) - 1),
                wpush=1,
                rpop=0,
                rstN=random.choices([0, 1], weights=[10, 90])[0],
            )
            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = FifoBfm
    golden_ref = AsyncFifoGoldenRef
    sequence = RandomSeq
    coverage = FifoCoverage
