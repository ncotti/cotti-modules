# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, SimTimeoutError, Timer, with_timeout, FallingEdge

# Input clock period, must be divisible by 4
CLOCK_T_PS = 4

assert CLOCK_T_PS % 4 == 0


async def check_clock_period(dut) -> int:
    """Checks the clock divider and asserts that the output clock has the right freq.

    When talking about the period, we distinguish two periods:
    1. The "integer" clock period.
    2. The "complete" clock period.

    E.g., if the input clock is 25MHz, and the output is 8MHz, then the integer
    divisor is 3, and the fractional divisor is 8.

    The "integer" period is composed of 7 clock periods at 25/3 = 8.33MHz, followed by
    a single clock period at 25/4 = 6.25 Mhz.
    The eight clock cycles form the "complete" period.
    """

    div_int = int(dut.div_int.value)
    div_den = int(dut.div_den.value)
    div_num = int(dut.div_num.value)
    div_width = int(dut.DIV_WIDTH.value)
    max_div = (2**div_width) - 1

    max_integer_clock_period_ps = max_div * CLOCK_T_PS

    expected_integer_clock_period_ps = div_int * CLOCK_T_PS
    expected_fractional_clock_period_ps = (div_int + 1) * CLOCK_T_PS

    integer_clock_period_qtty = div_den - div_num
    fractional_clock_period_qtty = div_num

    if div_den == 0 or div_int == 0 or div_num > div_den:
        return

    try:
        await with_timeout(RisingEdge(dut.clk_s), max_integer_clock_period_ps, "ps")
    except SimTimeoutError:
        cocotb.log.error("Clock was not risen.")
        assert False

    # Since we just waited for its RisingEdge, the value should be 1
    assert dut.clk_s.value == 1

    # Check two complete periods of the signal
    for _ in range(2):
        for _ in range(integer_clock_period_qtty):
            for i in range(expected_integer_clock_period_ps):
                await Timer(1, "ps")
                # Clock should be up the first half of the period and down the second half
                if i < expected_integer_clock_period_ps / 2:
                    assert dut.clk_s.value == 1
                else:
                    assert dut.clk_s.value == 0

        for _ in range(fractional_clock_period_qtty):
            for i in range(expected_fractional_clock_period_ps):
                await Timer(1, "ps")
                # Clock should be up the first half of the period and down the second half
                if i < expected_fractional_clock_period_ps / 2:
                    assert dut.clk_s.value == 1
                else:
                    assert dut.clk_s.value == 0

    expected_complete_clock_period_ps = (
        expected_integer_clock_period_ps * (div_den - div_num)
        + div_num * expected_fractional_clock_period_ps
    )
    return expected_complete_clock_period_ps


@cocotb.test(timeout_time=10, timeout_unit="us")
async def test_divider(dut):
    Clock(dut.clk_f, CLOCK_T_PS, "ps").start()

    div_width = int(dut.DIV_WIDTH.value)
    max_div = (2**div_width) - 1

    await FallingEdge(dut.clk_f)
    dut.rstN.value = 0

    await FallingEdge(dut.clk_f)
    dut.rstN.value = 1

    div_int_values = []
    div_den_values = []
    div_num_values = []

    # for i in range(100):
    #     div_int = random.randint(2, 5)
    #     div_num = random.randint(1, 5)
    #     div_den = random.randint(div_num, div_num + 5)
    #     div_int_values.append(div_int)
    #     div_den_values.append(div_den)
    #     div_num_values.append(div_num)

    # Some special cases:
    2 + 1 / 2
    div_int_values.append(2)
    div_den_values.append(2)
    div_num_values.append(1)

    # # 1 + 1/3
    # div_int_values.append(1)
    # div_den_values.append(3)
    # div_num_values.append(1)

    # 3 + 1/1 == 4
    div_int_values.append(3)
    div_den_values.append(1)
    div_num_values.append(1)

    # # 1 + 0/1 == 1, should see a copy of the input clock
    # div_int_values.append(1)
    # div_den_values.append(1)
    # div_num_values.append(0)

    expected_clock_period = 8
    for div_int, div_den, div_num in zip(div_int_values, div_den_values, div_num_values):
        # Change input in a random time
        wait = random.randint(3, 3)
        await Timer(wait, "ps")
        dut.div_int.value = div_int
        dut.div_den.value = div_den
        dut.div_num.value = div_num
        dut.pol.value = 0
        await Timer(expected_clock_period - wait, "ps")
        expected_clock_period = await check_clock_period(dut)
