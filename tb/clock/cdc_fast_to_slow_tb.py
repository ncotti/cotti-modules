# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer

##? DIV=8 WIDTH=2
##? DIV=4 WIDTH=1


@cocotb.test()
async def test_pulses(dut):
    DIV = int(dut.DIV.value)
    WIDTH = int(dut.WIDTH.value)

    clk_f_period = 12
    clk_s_period = clk_f_period * DIV

    max_data = 2**WIDTH - 1

    Clock(dut.clk_f, clk_f_period, "ps").start()

    dut.rstN_f.value = 0
    dut.data_f.value = 0

    # Slow clock will start out of sync
    random_delay = random.randint(0, clk_f_period - 1)
    if random_delay > 0:
        await Timer(random_delay, "ps")
    Clock(dut.clk_s, clk_s_period, "ps").start()

    await dut.clk_f.falling_edge
    dut.rstN_f.value = 1
    await dut.clk_f.falling_edge

    # Single pulse, with value change in a slow clock period
    prev_data_f_value = 0
    for i in range(10):
        data_f = random.randint(0, max_data)
        while data_f == prev_data_f_value:
            data_f = random.randint(0, max_data)

        await dut.clk_f.falling_edge
        dut.data_f.value = data_f
        await dut.clk_f.falling_edge

        # Because of pulse stretching, this value change should never be seen
        # at the output, because it happens in less time than a slow clock period
        dut.data_f.value = prev_data_f_value
        if DIV > 1:
            delay = random.randint(1, clk_s_period - 1 - clk_f_period)
            await Timer(delay, "ps")
            dut.data_f.value = data_f
            await Timer(1, "ps")

        # Now that the input changed, the output should follow after two
        # slow cycles, because of the meta-stable.
        await dut.clk_s.rising_edge
        await dut.clk_s.rising_edge
        await dut.clk_s.falling_edge

        # The input value should have propagated
        assert dut.data_s.value == data_f

        prev_data_f_value = data_f

    # Consecutive value changes in slow clock periods
    for i in range(10):
        # Feed a new value on rising edge of slow clock
        await dut.clk_s.rising_edge

        data_f = random.randint(0, max_data)
        while data_f == prev_data_f_value:
            data_f = random.randint(0, max_data)

        dut.data_f.value = data_f
        prev_data_f_value = data_f

        # Wait for a slow clock rising edge.
        # The pulse stretching should have ended, so it should receive a new value
        await dut.clk_s.rising_edge
        await Timer(1, "ps")

        data_f = random.randint(0, max_data)
        while data_f == prev_data_f_value:
            data_f = random.randint(0, max_data)

        dut.data_f.value = data_f

        # With this, two clock cycles have passed from the first change, so
        # it should be seen at the output
        await dut.clk_s.rising_edge
        await Timer(1, "ps")
        assert dut.data_s.value == prev_data_f_value

        # With this, the most recent change should be seen
        await dut.clk_s.rising_edge
        await Timer(1, "ps")
        assert dut.data_s.value == data_f

        prev_data_f_value = data_f
