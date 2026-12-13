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
    Item,
    Sequence,
    Tester,
    config_db_get,
    config_db_set,
)

##? DIV_WIDTH=4

class ClockItem(Item):
    def __init__(self, rstN: bool = True,
        div_int: int = 0, div_num: int = 0, div_den: int = 0,
        invert_polarity: bool = False, clk_f: bool = False):
        super().__init__()
        self.rstN = rstN
        self.div_int = div_int
        self.div_num = div_num
        self.div_den = div_den
        self.invert_polarity = invert_polarity
        self.clk_f = clk_f

    def __eq__(self, other) -> bool:
        return ((self.rstN == other.rstN) and
            (self.div_int == other.div_int) and
            (self.div_num == self.div_num) and
            (self.div_den == self.div_den) and
            (self.invert_polarity == other.invert_polarity)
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
        slow_clock_t_ps = clock_t_ps * (self.div_int + 1)

        delay_ps = random.randint(slow_clock_t_ps, (slow_clock_t_ps)*3)
        await Timer(delay_ps, "ps")


class FractionalClockDividerGF(GoldenRef):
    def __init__(self, div_width: int = 16):
        self.mask = (1 << div_width) - 1

        # Fractional divider registers
        self.div_int_reg = 0
        self.div_num_reg = 0
        self.div_den_reg = 0

        self.clk_s_counter = 0
        self.clk_s_prev = False

        # Instantiated clock_divider registers
        self.counter = self.mask
        self.real_div_reg = 0
        self.invert_polarity_reg = False
        self.clk_s = False

    def run(self, item: ClockItem) -> bool:
        """Return the state of the slow clock clk_s."""

        div_int = int(item.div_int) & self.mask
        div_num = int(item.div_num) & self.mask
        div_den = int(item.div_den) & self.mask

        # ---------------------------------------------------------
        # Fractional divider combinational logic (old state)
        # ---------------------------------------------------------

        hard_reset = (
            not item.rstN
            or self.div_int_reg == 0
            or self.div_den_reg == 0
            or self.div_num_reg > self.div_den_reg
        )

        div_jittered = (
            self.div_int_reg + 1
            if self.clk_s_counter >= self.div_den_reg - self.div_num_reg
            else self.div_int_reg
        ) & self.mask

        clock_change = (
            self.div_int_reg != div_int
            or self.div_den_reg != div_den
            or self.div_num_reg != div_num
        )

        # ---------------------------------------------------------
        # Fractional divider next state
        #
        # This always_ff executes ONLY on posedge clk_f.
        # All calculations use the old state.
        # ---------------------------------------------------------

        next_int = self.div_int_reg
        next_num = self.div_num_reg
        next_den = self.div_den_reg
        next_counter = self.clk_s_counter
        next_clk_s_prev = self.clk_s_prev

        if item.clk_f:

            if hard_reset:
                next_int = div_int
                next_num = div_num
                next_den = div_den

                next_clk_s_prev = False
                next_counter = 0

            else:
                next_clk_s_prev = self.clk_s

                if (
                    (self.clk_s and not self.clk_s_prev)
                    or div_jittered == 1
                ):
                    if self.clk_s_counter == ((self.div_den_reg - 1) & self.mask):
                        next_counter = 0

                        if clock_change:
                            next_int = div_int
                            next_num = div_num
                            next_den = div_den

                    else:
                        next_counter = (self.clk_s_counter + 1) & self.mask

        # ---------------------------------------------------------
        # Instantiated clock_divider
        #
        # This always_ff executes on BOTH edges.
        # It sees the OLD fractional divider state.
        # ---------------------------------------------------------

        real_div = (div_jittered - 1) & self.mask

        if hard_reset or div_jittered == 0:
            self.counter = self.mask
            self.clk_s = False
            self.real_div_reg = real_div
            self.invert_polarity_reg = bool(item.invert_polarity)

        else:
            change_clock = (
                real_div != self.real_div_reg
                or bool(item.invert_polarity) != self.invert_polarity_reg
            )

            if self.counter == self.real_div_reg:

                if change_clock and not self.clk_s:

                    if bool(item.clk_f) == (not bool(item.invert_polarity)):
                        self.counter = 0
                        self.clk_s = not self.clk_s
                        self.real_div_reg = real_div
                        self.invert_polarity_reg = bool(item.invert_polarity)

                    # Otherwise, hold all registers.

                else:
                    self.counter = 0
                    self.clk_s = not self.clk_s

            else:
                self.counter = (self.counter + 1) & self.mask

        # ---------------------------------------------------------
        # Commit fractional divider registers (NBA equivalent)
        # ---------------------------------------------------------

        self.div_int_reg = next_int
        self.div_num_reg = next_num
        self.div_den_reg = next_den

        self.clk_s_counter = next_counter
        self.clk_s_prev = next_clk_s_prev

        return self.clk_s


class CLockBfm(Bfm):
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
            item = ClockItem(rstN=rstN,
                div_int=div_int, div_num=div_num, div_den=div_den,
                invert_polarity=invert_polarity, clk_f=clk_f)
            self.input_monitor_queue.put_nowait(item)

    async def output_monitor(self):
        """Read the clock output every clock cycle."""
        while True:
            await First(RisingEdge(self.dut.clk_f), FallingEdge(self.dut.clk_f))
            await Timer(1, "ps")
            clk_s = bool(self.dut.clk_s.value)
            self.output_monitor_queue.put_nowait(clk_s)


class ClockSequence(Sequence):
    def items(self) -> list[ClockItem]:
        max_div = config_db_get("MAX_DIV")
        out = []
        for i in range(50):
            div_int = random.randint(0, max_div)
            div_num = random.randint(0, max_div)
            div_den = random.randint(0, max_div)
            invert_polarity = random.randint(0, 1)
            item = ClockItem(div_int=div_int, div_num=div_num,
                div_den=div_den, invert_polarity=invert_polarity)
            out.append(item)

        return out


# class CoverageEnum(Enum):
#     DIV_1 = 0,
#     DIV_MAX = 1,
#     POL_0_TO_POL_1 = 2,
#     POL_1_TO_POL_0 = 3,
#     TWO_POL_0 = 4,
#     TWO_POL_1 = 5,
#     SAME_DIV_DIFFERENT_POL = 6

# class ClockCoverage(Coverage):
#     coverage_enum = CoverageEnum
#     min_coverage_percentage = 80

#     def on_start(self):
#         self.last_div = 0
#         self.last_pol = 0
#         self.div_max = config_db_get("MAX_DIV")

#     def item_to_coverage(self, item: ClockItem, output) -> list[CoverageEnum]:
#         result = []
#         if item.div == 1:
#             result.append(CoverageEnum.DIV_1)
#         elif item.div == self.div_max:
#             result.append(CoverageEnum.DIV_MAX)

#         if (item.div != self.last_div):
#             if (self.last_pol == 0 and item.invert_polarity == 0):
#                 result.append(CoverageEnum.TWO_POL_0)

#             elif (self.last_pol == 0 and item.invert_polarity == 1):
#                 result.append(CoverageEnum.POL_0_TO_POL_1)

#             elif (self.last_pol == 1 and item.invert_polarity == 0):
#                 result.append(CoverageEnum.POL_1_TO_POL_0)

#             elif (self.last_pol == 1 and item.invert_polarity == 1):
#                 result.append(CoverageEnum.TWO_POL_1)


#         if (item.div == self.last_div and self.last_pol != item.invert_polarity):
#             result.append(CoverageEnum.SAME_DIV_DIFFERENT_POL)

#         self.last_div = item.div
#         self.last_pol = item.invert_polarity

#         return result


@pyuvm.test()
class Test(Tester):
    bfm = CLockBfm
    golden_ref = FractionalClockDividerGF
    sequence = ClockSequence
    end_delay_ns = 200
    #coverage = ClockCoverage
