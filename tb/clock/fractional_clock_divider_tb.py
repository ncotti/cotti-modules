# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import logging
import random
from enum import Enum

import cocotb
import pyuvm
from clock_divider_tb import ClockDividerGoldenRef, ClockDividerItem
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

##? DIV_WIDTH=3


class ClockFractionalDividerItem(InputItem):
    def __init__(
        self,
        rstN: bool = True,
        div_int: int = 0,
        div_num: int = 0,
        div_den: int = 0,
        invert_polarity: bool = False,
        clk_f: bool = False,
    ):
        super().__init__(item_id=0)
        self.rstN = rstN
        self.div_int = div_int
        self.div_num = div_num
        self.div_den = div_den
        self.invert_polarity = invert_polarity
        self.clk_f = clk_f

    def __eq__(self, other) -> bool:
        return (
            (self.rstN == other.rstN)
            and (self.div_int == other.div_int)
            and (self.div_num == self.div_num)
            and (self.div_den == self.div_den)
            and (self.invert_polarity == other.invert_polarity)
        )

    def __str__(self) -> str:
        return (
            f"T: {self.timestamp_ps}; rstN: {self.rstN}; "
            f"div_int: {self.div_int}; div_fract: {self.div_num} / {self.div_den}; "
            f"invert_pol: {self.invert_polarity}"
        )

    async def delay(self) -> None:
        """Each new item will make sure that at least one full clock period
        with the new frequency could complete, and no more than 3.
        """

        clock_t_ps = config_db_get("CLOCK_T_NS") * 1000
        slow_clock_t_ps = clock_t_ps * (self.div_int + 1) * (self.div_den + 1)

        delay_ps = random.randint(slow_clock_t_ps, (slow_clock_t_ps) * 3)
        await Timer(delay_ps, "ps")


class ClockOut(OutputItem):
    def __init__(self, clk:bool = False):
        super().__init__(item_id=0)
        self.clk = clk

    def __eq__(self, other):
        return self.clk == other.clk

    def __str__(self):
        return f"{self.clk}"


class FractionalClockDividerGoldenRef(GoldenRef):
    def __init__(self):

        self.div_int = 0
        self.div_num = 0
        self.div_den = 0
        self.invert_polarity = 0

        self.clk_s_counter = 0
        self.clk_s_prev = False
        self.clk_s = False

        self.clock_divider_golden_ref = ClockDividerGoldenRef()

        self.max_div = config_db_get("MAX_DIV")

    def run(self, item: ClockFractionalDividerItem) -> ClockOut:
        """Return the state of the slow clock clk_s."""

        hard_reset = (
            (not item.rstN)
            or (self.div_int == 0)
            or (self.div_den == 0)
            or (self.div_num > self.div_den)
            or (self.div_int == self.max_div)
        )

        clock_change = (
            (self.div_int != item.div_int)
            or (self.div_den != item.div_den)
            or (self.div_num != item.div_num)
            or (self.invert_polarity != item.invert_polarity)
        )

        if self.clk_s_counter >= (self.div_den - self.div_num):
            div_jittered = self.div_int + 1
        else:
            div_jittered = self.div_int

        clock_divider_item = ClockDividerItem(
            rstN=(not hard_reset),
            div=div_jittered,
            invert_polarity=self.invert_polarity,
            clk_f=item.clk_f,
        )

        clk_s = self.clock_divider_golden_ref.run(clock_divider_item).clk

        if item.clk_f:
            if hard_reset:
                self.div_int = item.div_int
                self.div_den = item.div_den
                self.div_num = item.div_num
                self.invert_polarity = item.invert_polarity

                self.clk_s = False
                self.clk_s_prev = False
                self.clk_s_counter = 0

            else:
                if clock_change and (self.clk_s_counter == self.div_den) and (not self.clk_s):
                    self.div_int = item.div_int
                    self.div_den = item.div_den
                    self.div_num = item.div_num
                    self.invert_polarity = item.invert_polarity
                    self.clk_s_counter = 0

                if div_jittered == 1:
                    if self.clk_s_counter == self.div_den:
                        self.clk_s_counter = 0
                    else:
                        self.clk_s_counter += 1
                else:
                    if self.clk_s_counter == self.div_den and (not self.clk_s):
                        self.clk_s_counter = 0
                    elif self.clk_s and (not self.clk_s_prev):
                        self.clk_s_counter += 1

                self.clk_s_prev = self.clk_s

        self.clk_s = clk_s
        return ClockOut(clk_s)


class ClockBfm(Bfm):
    async def reset(self):
        await FallingEdge(self.dut.clk_f)
        self.dut.div_int.value = 0
        self.dut.div_num.value = 0
        self.dut.div_den.value = 0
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
                self.dut.div_int.value = item.div_int
                self.dut.div_num.value = item.div_num
                self.dut.div_den.value = item.div_den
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
            div_int = int(self.dut.div_int.value)
            div_num = int(self.dut.div_num.value)
            div_den = int(self.dut.div_den.value)
            invert_polarity = bool(self.dut.invert_polarity.value)
            clk_f = bool(self.dut.clk_f.value)
            item = ClockFractionalDividerItem(
                rstN=rstN,
                div_int=div_int,
                div_num=div_num,
                div_den=div_den,
                invert_polarity=invert_polarity,
                clk_f=clk_f,
            )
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
    def items(self) -> list[ClockFractionalDividerItem]:
        max_div = config_db_get("MAX_DIV")
        out = []
        for i in range(50):
            div_int = random.randint(0, max_div)
            div_num = random.randint(0, max_div)
            div_den = random.randint(0, max_div)
            invert_polarity = random.randint(0, 1)
            item = ClockFractionalDividerItem(
                div_int=div_int, div_num=div_num, div_den=div_den, invert_polarity=invert_polarity
            )
            out.append(item)

        return out


class CoverageEnum(Enum):
    INT_EQ_ONE = 0
    INT_EQ_MAX = 1
    NUM_EQ_DEN = (2,)
    NUM_GT_DEN = (3,)
    NUM_LT_DEN = (4,)
    NUM_EQ_ZERO = (5,)
    DEN_EQ_ZERO = (6,)
    INT_EQ_MAX_MINUS_ONE = (7,)


class ClockCoverage(Coverage):
    coverage_enum = CoverageEnum
    min_coverage_percentage = 80

    def on_start(self):
        self.div_max = config_db_get("MAX_DIV")

    def item_to_coverage(self, item: ClockFractionalDividerItem, output) -> list[CoverageEnum]:
        result = []
        if item.div_int == 1:
            result.append(CoverageEnum.INT_EQ_ONE)
        elif item.div_int == self.div_max:
            result.append(CoverageEnum.INT_EQ_MAX)
        elif item.div_int == self.div_max - 1:
            result.append(CoverageEnum.INT_EQ_MAX_MINUS_ONE)

        if item.div_num == item.div_den:
            result.append(CoverageEnum.NUM_EQ_DEN)
        elif item.div_num > item.div_den:
            result.append(CoverageEnum.NUM_GT_DEN)
        elif item.div_num < item.div_den:
            result.append(CoverageEnum.NUM_LT_DEN)

        if item.div_num == 0 and item.div_int != 0 and item.div_den != 0:
            result.append(CoverageEnum.NUM_EQ_ZERO)

        if item.div_den == 0 and item.div_int != 0 and item.div_num != 0:
            result.append(CoverageEnum.DEN_EQ_ZERO)

        return result


@pyuvm.test()
class Test(Tester):
    bfm = ClockBfm
    golden_ref = FractionalClockDividerGoldenRef
    sequence = ClockSequence
    end_delay_ns = 500
    coverage = ClockCoverage
    log_level = logging.INFO
