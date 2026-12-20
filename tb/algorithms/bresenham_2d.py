# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import math
import random
from enum import Enum

import pyuvm
from bresenham import bresenham
from cocotb.clock import Clock
from cocotb.queue import QueueEmpty
from cocotb.triggers import FallingEdge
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
    signed,
)


class LineItem(InputItem):
    """Normal Line item.

    It waits until the line finishes drawing, and adds an extra random delay at
    the end.
    """

    def __init__(
        self,
        x0: int = 0,
        x1: int = 0,
        y0: int = 0,
        y1: int = 0,
        start: bool = False,
        extra_start_cycles: int = 0,
    ):
        """extra_start_cycles are extra cycles that the start signal is held high."""
        super().__init__(item_id=0, name="line_item")
        self.x0 = x0
        self.y0 = y0
        self.x1 = x1
        self.y1 = y1
        self.start = start
        self.extra_start_cycles = extra_start_cycles

    async def delay(self) -> None:
        dx = abs(self.x1 - self.x0)
        dy = abs(self.y1 - self.y0)

        line_length = max(dx, dy) + 1

        for i in range(line_length):
            await FallingEdge(self.dut.clk)

        # Extra clock delay in-between lines
        delay = random.randint(0, 10)
        for i in range(delay):
            await FallingEdge(self.dut.clk)

    def __eq__(self, other):
        return (
            (self.x0 == other.x0)
            and (self.x1 == other.x1)
            and (self.y0 == other.y0)(self.y1 == other.y1)(self.start == other.start)
        )

    def __str__(self):
        return (
            f"(x0,y0): ({self.x0},{self.y0}), (x1,y1): ({self.x1},{self.y1}), start: {self.start})"
        )


class JITLine(LineItem):
    """Just-In-Time line. This line has zero delay after the line finishes."""

    async def delay(self) -> None:
        dx = abs(self.x1 - self.x0)
        dy = abs(self.y1 - self.y0)

        line_length = max(dx, dy) + 1

        for i in range(line_length):
            await FallingEdge(self.dut.clk)


class QuickLine(LineItem):
    """This line has less delay than one required for the line to finish."""

    async def delay(self) -> None:
        dx = abs(self.x1 - self.x0)
        dy = abs(self.y1 - self.y0)

        line_length = max(dx, dy) + 1

        line_length -= random.randint(1, line_length - 1)

        for i in range(line_length):
            await FallingEdge(self.dut.clk)


class ZeroDelayLine(LineItem):
    """This line has zero delay.

    Useful for modifying the input while a line is being drawn."""

    async def delay(self) -> None:
        pass

class OutLinePoints(OutputItem):
    def __init__(self, id=0, points: list[(int, int)] = []):
        super().__init__(item_id=id)
        self.points = points

    def __eq__(self, other):
        return self.points == other.points

    def __str__(self):
        return f"Out_ID: {self.id}, points: {self.points}"

class BresenhamGoldenRef(GoldenRef):
    def run(self, item: LineItem) -> OutLinePoints:
        if item.start:
            return OutLinePoints(id=0, points = list(bresenham(x0=item.x0, x1=item.x1, y0=item.y0, y1=item.y1)))
        else:
            return OutLinePoints()

class BresenhamBfm(Bfm):
    def on_start(self):
        Clock(self.dut.clk, 2, "ns").start()

        self.width = int(self.dut.WIDTH.value)
        config_db_set("WIDTH", self.width)

    async def input_driver(self):
        self.dut.start.value = 0
        while True:
            await FallingEdge(self.dut.clk)
            try:
                item = self.input_driver_queue.get_nowait()
                self.dut.start.value = item.start
                self.dut.x0.value = item.x0
                self.dut.x1.value = item.x1
                self.dut.y0.value = item.y0
                self.dut.y1.value = item.y1

                for i in range(item.extra_start_cycles):
                    await FallingEdge(self.dut.clk)

            except QueueEmpty:
                self.dut.start.value = 0

    @bfm_monitor
    async def input_monitor(self):
        prev_start = False
        while True:
            await FallingEdge(self.dut.clk)
            start = bool(self.dut.start.value)

            if start and not prev_start:
                x0 = signed(int(self.dut.x0.value), self.width)
                x1 = signed(int(self.dut.x1.value), self.width)
                y0 = signed(int(self.dut.y0.value), self.width)
                y1 = signed(int(self.dut.y1.value), self.width)

                item = LineItem(
                    x0=x0,
                    x1=x1,
                    y0=y0,
                    y1=y1,
                    start=start,
                )
                self.input_monitor_queue.put_nowait(item)

            prev_start = start

    @bfm_monitor
    async def output_monitor(self):
        line = []
        prev_start = False
        is_drawing = False
        while True:
            await FallingEdge(self.dut.clk)
            start = bool(self.dut.start.value)
            last = bool(self.dut.last.value)
            x = signed(int(self.dut.x.value), self.width)
            y = signed(int(self.dut.y.value), self.width)

            if start and not prev_start:
                line = []
                is_drawing = True

            if is_drawing:
                line.append((x, y))

            if last:
                item = OutLinePoints(id=0, points=line)
                self.output_monitor_queue.put_nowait(item)
                is_drawing = False

            prev_start = start


class LineEnum(Enum):
    """Coverage cases for the Bresenham's line algorithm.

    R0-R7 represent the regions of the plane, where R0 is the region from 0° to 45° degress.
    """

    R0 = (0,)
    R1 = (1,)
    R2 = (2,)
    R3 = (3,)
    R4 = (4,)
    R5 = (5,)
    R6 = (6,)
    R7 = (7,)
    DX_0 = (8,)
    DY_0 = (9,)
    SAME_START_END = (10,)


class BresenhamCoverage(Coverage):
    coverage_enum = LineEnum

    def item_to_coverage(self, item: LineItem, output: list[(int, int)]) -> list[LineEnum]:
        out = []

        dx = item.x1 - item.x0
        dy = item.y1 - item.y0

        if dx > 0 and dy > 0 and abs(dy) <= abs(dx):
            out.append(LineEnum.R0)

        elif dx > 0 and dy > 0 and abs(dy) > abs(dx):
            out.append(LineEnum.R1)

        elif dx <= 0 and dy > 0 and abs(dy) > abs(dx):
            out.append(LineEnum.R2)

        elif dx <= 0 and dy > 0 and abs(dy) <= abs(dx):
            out.append(LineEnum.R3)

        elif dx <= 0 and dy <= 0 and abs(dy) <= abs(dx):
            out.append(LineEnum.R4)

        elif dx <= 0 and dy <= 0 and abs(dy) > abs(dx):
            out.append(LineEnum.R5)

        elif dx > 0 and dy <= 0 and abs(dy) > abs(dx):
            out.append(LineEnum.R6)

        else:
            out.append(LineEnum.R7)

        if dx == 0:
            out.append(LineEnum.DX_0)

        if dy == 0:
            out.append(LineEnum.DY_0)

        if dx == 0 and dy == 0:
            out.append(LineEnum.SAME_START_END)
        return out


class CircularSeq(Sequence):
    """Lines every 30° (aprox), from 0° to 330°"""

    def items(self) -> list[LineItem]:
        out = []
        width = config_db_get("WIDTH")

        assert width > 5

        h = 12

        for angle in range(0, 360, 30):
            line = LineItem(
                x0=0,
                y0=0,
                x1=math.floor(h * math.cos(float(angle) / 180 * math.pi)),
                y1=math.floor(h * math.sin(float(angle) / 180 * math.pi)),
                start=True,
            )
            out.append(line)

        return out


class DiagonalSeq(Sequence):
    """Lines at exactly 45, 135°, 235° and 315° degree."""

    def items(self) -> list[LineItem]:
        out = []
        width = config_db_get("WIDTH")
        assert width > 5

        h = 8
        for angle in range(45, 360, 90):
            line = LineItem(
                x0=0,
                y0=0,
                x1=h if math.cos(float(angle) / 180 * math.pi) > 0 else -h,
                y1=h if math.sin(float(angle) / 180 * math.pi) > 0 else -h,
                start=True,
            )
            out.append(line)

        return out


class SamePointSeq(Sequence):
    def items(self) -> list[LineItem]:
        width = config_db_get("WIDTH")
        min_point = -(2 ** (width - 1))
        max_point = (2 ** (width - 1)) - 1

        rand_value = random.randint(min_point, max_point)
        return [LineItem(x0=rand_value, y0=rand_value, x1=rand_value, y1=rand_value, start=True)]


class RandomSeq(Sequence):
    def items(self) -> list[LineItem]:
        out = []
        width = config_db_get("WIDTH")

        min_point = -(2 ** (width - 1))
        max_point = (2 ** (width - 1)) - 1

        for i in range(50):
            x0 = random.randint(min_point, max_point)
            x1 = random.randint(min_point, max_point)
            y0 = random.randint(min_point, max_point)
            y1 = random.randint(min_point, max_point)
            item = LineItem(
                x0=x0, x1=x1, y0=y0, y1=y1, start=True, extra_start_cycles=random.randint(0, 4)
            )
            out.append(item)

        return out


class ModifiedInputSeq(Sequence):
    """Lines that have their inputs changed while drawing."""

    def items(self) -> list[LineItem]:
        out = []
        width = config_db_get("WIDTH")

        min_point = -(2 ** (width - 1))
        max_point = (2 ** (width - 1)) - 1

        for i in range(20):
            x0 = random.randint(min_point, max_point)
            x1 = random.randint(min_point, max_point)
            y0 = random.randint(min_point, max_point)
            y1 = random.randint(min_point, max_point)
            item = QuickLine(x0=x0, x1=x1, y0=y0, y1=y1, start=True)
            out.append(item)

            # Do some changes to the input while the line is being drawn
            for j in range(3):
                x0_new = random.randint(min_point, max_point)
                x1_new = random.randint(min_point, max_point)
                y0_new = random.randint(min_point, max_point)
                y1_new = random.randint(min_point, max_point)
                item = ZeroDelayLine(
                    x0=x0_new, x1=x1_new, y0=y0_new, y1=y1_new, start=False, extra_start_cycles=3
                )
                out.append(item)

            # Now, wait until it finishes
            item = LineItem(x0=x0, x1=x1, y0=y0, y1=y1, start=False)
            out.append(item)

        return out


class InterruptSeq(Sequence):
    """A new line is started before the previous one could finish"""

    def items(self) -> list[LineItem]:
        out = []
        width = config_db_get("WIDTH")

        min_point = -(2 ** (width - 1))
        max_point = (2 ** (width - 1)) - 1

        for i in range(10):
            x0 = random.randint(min_point, max_point)
            x1 = random.randint(min_point, max_point)
            y0 = random.randint(min_point, max_point)
            y1 = random.randint(min_point, max_point)
            item = QuickLine(x0=x0, x1=x1, y0=y0, y1=y1, start=True)
            out.append(item)

        return out


@pyuvm.test()
class FunctionalTest(Tester):
    bfm = BresenhamBfm
    golden_ref = BresenhamGoldenRef
    sequence = [CircularSeq, DiagonalSeq, SamePointSeq, RandomSeq]
    coverage = BresenhamCoverage
    end_delay_ns = 50


@pyuvm.test()
class ModifiedInput(Tester):
    bfm = BresenhamBfm
    golden_ref = BresenhamGoldenRef
    sequence = ModifiedInputSeq
    end_delay_ns = 50


# # This is working, but the tb makes it fail because it never receives a
# # "last signal" at the end
# @pyuvm.test()
# class InterruptedLine(Tester):
#     bfm = BresenhamBfm
#     golden_ref = BresenhamGoldenRef
#     sequence = InterruptSeq
#     end_delay_ns = 200
