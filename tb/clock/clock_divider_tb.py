# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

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

##? DIV_WIDTH=4


class ClockDividerItem(InputItem):
    def __init__(self, rstN: bool = True, div: int = 0, invert_polarity: bool = False, clk_f: bool = False):
        super().__init__(item_id=0)
        self.rstN = rstN
        self.div = div
        self.invert_polarity = invert_polarity
        self.clk_f = clk_f

    def __eq__(self, other) -> bool:
        return ((self.rstN == other.rstN) and
            (self.div == other.div) and
            (self.invert_polarity == other.invert_polarity)
        )

    def __str__(self) -> str:
        return f"T: {self.timestamp_ps}; rstN: {self.rstN}, div: {self.div}; invert_pol: {self.invert_polarity}"

    async def delay(self) -> None:
        """Each new item will make sure that at least one full clock period
        with the new frequency could complete, and no more than 3.
        """

        clock_t_ps = config_db_get("CLOCK_T_NS") * 1000
        slow_clock_t_ps = clock_t_ps * self.div

        delay_ps = random.randint(slow_clock_t_ps + 1, (slow_clock_t_ps + 1)*3)
        await Timer(delay_ps, "ps")

class ClockOut(OutputItem):
    def __init__(self, clk=True):
        super().__init__(item_id=0)
        self.clk = clk

    def __eq__(self, other):
        return self.clk == other.clk

    def __str__(self):
        return f"{self.clk}"

class ClockDividerGoldenRef(GoldenRef):
    def __init__(self):
        self.counter = 0
        self.div = 0
        self.invert_polarity = False
        self.clk_s = False

    def run(self, item: ClockDividerItem) -> ClockOut:
        """Return the state of the slow clock clk_s."""

        # Reset
        if not item.rstN or item.div == 0:
            self.div = item.div
            self.invert_polarity = item.invert_polarity
            self.counter = item.div - 1
            self.clk_s = False
            return ClockOut(self.clk_s)

        change_clock = (
            (item.div != self.div)
            or (item.invert_polarity != self.invert_polarity)
        )

        if (self.counter == self.div - 1):
            if (change_clock and not self.clk_s):
                if (item.clk_f == (not item.invert_polarity)):
                    self.counter = 0
                    self.clk_s = not self.clk_s
                    self.div = item.div
                    self.invert_polarity = item.invert_polarity
            else:
                self.counter = 0
                self.clk_s = not self.clk_s
        else:
            self.counter += 1

        return ClockOut(self.clk_s)

class CLockBfm(Bfm):
    async def reset(self):
        await FallingEdge(self.dut.clk_f)
        self.dut.div.value = 0
        self.dut.invert_polarity.value = 0
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk_f)
        self.dut.rstN.value = 1

    def on_start(self):
        clock_period_ns = random.randint(2, 24)
        Clock(cocotb.top.clk_f, clock_period_ns, "ns").start()

        config_db_set("CLOCK_T_NS", clock_period_ns)

        self.div_width = int(self.dut.DIV_WIDTH.value)
        config_db_set("DIV_WIDTH", self.div_width)

        config_db_set("MAX_DIV", (2**self.div_width) - 1)

    async def input_driver(self):
        while True:
            await FallingEdge(self.dut.clk_f)
            try:
                item = self.input_driver_queue.get_nowait()
                self.dut.rstN.value = item.rstN
                self.dut.div.value = item.div
                self.dut.invert_polarity.value = item.invert_polarity
            except QueueEmpty:
                continue

    @bfm_monitor
    async def input_monitor(self):
        """Since this is a time-sensitive application, sample the input on
        rising and falling edge. Include the clock polarity to know when
        you sampled it.
        """
        while True:
            await First(RisingEdge(self.dut.clk_f), FallingEdge(self.dut.clk_f))
            rstN = bool(self.dut.rstN.value)
            div = int(self.dut.div.value)
            invert_polarity = bool(self.dut.invert_polarity.value)
            clk_f = bool(self.dut.clk_f.value)
            item = ClockDividerItem(rstN=rstN, div=div, invert_polarity=invert_polarity, clk_f=clk_f)
            self.input_monitor_queue.put_nowait(item)

    @bfm_monitor
    async def output_monitor(self):
        """Read the clock output every clock cycle."""
        while True:
            await First(RisingEdge(self.dut.clk_f), FallingEdge(self.dut.clk_f))
            await Timer(1, "ps")
            clk_s = bool(self.dut.clk_s.value)
            self.output_monitor_queue.put_nowait(ClockOut(clk_s))


class ClockSequence(Sequence):
    def items(self) -> list[ClockDividerItem]:
        max_div = config_db_get("MAX_DIV")
        out = []
        for i in range(50):
            div = random.randint(0, max_div)
            invert_polarity = random.randint(0, 1)
            item = ClockDividerItem(div=div, invert_polarity=invert_polarity)
            out.append(item)

        return out


class CoverageEnum(Enum):
    DIV_1 = 0,
    DIV_MAX = 1,
    POL_0_TO_POL_1 = 2,
    POL_1_TO_POL_0 = 3,
    TWO_POL_0 = 4,
    TWO_POL_1 = 5,
    SAME_DIV_DIFFERENT_POL = 6

class ClockCoverage(Coverage):
    coverage_enum = CoverageEnum
    min_coverage_percentage = 70

    def on_start(self):
        self.last_div = 0
        self.last_pol = 0
        self.div_max = config_db_get("MAX_DIV")

    def item_to_coverage(self, item: ClockDividerItem, output) -> list[CoverageEnum]:
        result = []
        if item.div == 1:
            result.append(CoverageEnum.DIV_1)
        elif item.div == self.div_max:
            result.append(CoverageEnum.DIV_MAX)

        if (item.div != self.last_div):
            if (self.last_pol == 0 and item.invert_polarity == 0):
                result.append(CoverageEnum.TWO_POL_0)

            elif (self.last_pol == 0 and item.invert_polarity == 1):
                result.append(CoverageEnum.POL_0_TO_POL_1)

            elif (self.last_pol == 1 and item.invert_polarity == 0):
                result.append(CoverageEnum.POL_1_TO_POL_0)

            elif (self.last_pol == 1 and item.invert_polarity == 1):
                result.append(CoverageEnum.TWO_POL_1)


        if (item.div == self.last_div and self.last_pol != item.invert_polarity):
            result.append(CoverageEnum.SAME_DIV_DIFFERENT_POL)

        self.last_div = item.div
        self.last_pol = item.invert_polarity

        return result


@pyuvm.test()
class Test(Tester):
    bfm = CLockBfm
    golden_ref = ClockDividerGoldenRef
    sequence = ClockSequence
    end_delay_ns = 200
    coverage = ClockCoverage
