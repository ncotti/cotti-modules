# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random
from enum import Enum

import cocotb
from cocotb.clock import Clock
from cocotb.handle import LogicObject
from cocotb.queue import Queue, QueueEmpty
from cocotb.simtime import get_sim_time
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cotti_uvm import Bfm, GoldenRef, InputItem, OutputItem


class UartState(Enum):
    IDLE = 0,
    START = 1,
    BIT0 = 2,
    BIT1 = 3,
    BIT2 = 4,
    BIT3 = 5,
    BIT4 = 6,
    BIT5 = 7,
    BIT6 = 8,
    BIT7 = 9,
    PARITY = 10
    STOP = 11



class UartRxMonitor:

    def __init__(self, rxd_signal: LogicObject):
        self.rxd = rxd_signal
        self.baud_rate_queue = Queue()
        self.out_queue = Queue()
        self.baud_rate = 0
        self.clock_period_ps = 0

    def set_baud_rate(self, baud_rate: int):
        self.baud_rate_queue.put_nowait(baud_rate)

    async def get_output(self) -> tuple[int, bool]:
        return await self.out_queue.get()


    async def _update_baud_rate(self) -> int:
        while (not self.baud_rate_queue.empty()):
            self.baud_rate = self.baud_rate_queue.get_nowait()

        while (self.baud_rate == 0):
            self.baud_rate = await self.baud_rate_queue.get()

        # x16 oversampling for the Uart Rx monitor
        self.clock_period_ps = int(1e12 / (self.baud_rate * 16))


    async def run(self):
        state = UartState.IDLE
        dout = 0
        parity = False

        await self._update_baud_rate()
        await Timer(self.clock_period_ps, "ps")

        while True:
            rxd = bool(self.rxd.value)

            match state:
                case UartState.IDLE:
                    await self._update_baud_rate()

                    print(f"Idle at: {get_sim_time("ns")}")

                    if (not rxd):
                        state = UartState.START
                        await Timer(self.clock_period_ps * 8, "ps")
                    else:
                        await Timer(self.clock_period_ps, "ps")

                case UartState.START:
                    print(f"Start at: {get_sim_time("ns")}")
                    if (rxd):
                        state = UartState.IDLE
                    else:
                        state = UartState.BIT0
                    dout = 0
                    parity = False
                    await Timer(self.clock_period_ps * 16, "ps")

                case UartState.BIT0:
                    print(f"Bit0 at: {get_sim_time("ns")}")
                    dout |= int(rxd) << 0
                    state = UartState.BIT1
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.BIT1:
                    dout |= int(rxd) << 1
                    state = UartState.BIT2
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.BIT2:
                    dout |= int(rxd) << 2
                    state = UartState.BIT3
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.BIT3:
                    dout |= int(rxd) << 3
                    state = UartState.BIT4
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.BIT4:
                    dout |= int(rxd) << 4
                    state = UartState.BIT5
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.BIT5:
                    dout |= int(rxd) << 5
                    state = UartState.BIT6
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.BIT6:
                    dout |= int(rxd) << 6
                    state = UartState.BIT7
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.BIT7:
                    dout |= int(rxd) << 7
                    state = UartState.PARITY
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.PARITY:
                    parity = rxd
                    state = UartState.STOP
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.STOP:
                    print(f"Stop at: {get_sim_time("ns")}")
                    state = UartState.IDLE
                    self.out_queue.put_nowait((dout, parity))
                    await Timer(self.clock_period_ps * 8, "ps")
                case _:
                    assert False


# TODO put in cotti-uvm common
def get_parity(n: int) -> bool:
    """Return True if n has odd parity, False if it has even parity."""
    parity = False

    while n:
        parity = not parity
        n &= n - 1

    return parity

class UartRxItem(InputItem):
    def __init__(self, rstN: bool = True, din: int = 0):
        super().__init__(item_id=0, name="uart_rx_item")
        self.rstN = rstN
        self.din = din

    def __eq__(self, other):
        return (
            (self.rstN == other.rstN)
            and (self.din == other.din)
        )

    def __str__(self):
        return f"T: {self.timestamp_ns}ns; din: {self.din:#X}"

    async def delay(self):
        for i in range(random.randint(0, 20)):
            await FallingEdge(self.dut.clk)

class UartRxOut(OutputItem):
    def __init__(self, dout:int=0, parity_error:bool = False):
        super().__init__(item_id=0)
        self.dout = dout
        self.parity_error = parity_error

    def __eq__(self, other):
        return self.dout == other.dout and self.parity_error == other.parity_error

    def __str__(self):
        return f"dout: {self.dout}; parity_error: {self.parity_error}"


class UartRxBfm(Bfm):
    def on_start(self):
        self.baud_rate = 1e6
        clock_x16 = 1e12 / (self.baud_rate * 16)


        Clock(cocotb.top.clk, clock_x16, "ps").start()

    async def reset(self) -> None:
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 0
        await FallingEdge(self.dut.clk)
        self.dut.rstN.value = 1

    async def input_driver(self):
        self.dut.rxd.value = 1

        while True:
            await FallingEdge(self.dut.clk)
            try:
                item = self.input_driver_queue.get_nowait()

                if (not item.rstN):
                    self.dut.rstN.value = item.rstN
                    continue

                # Start
                for i in range(16):
                    self.dut.rxd.value = False
                    await FallingEdge(self.dut.clk)

                # Bit0
                for i in range(16):
                    self.dut.rxd.value = bool(item.din & 0b00000001)

                    await FallingEdge(self.dut.clk)
                # Bit1
                for i in range(16):
                    self.dut.rxd.value = bool(item.din & 0b00000010)
                    await FallingEdge(self.dut.clk)
                # Bit2
                for i in range(16):
                    self.dut.rxd.value = bool(item.din & 0b00000100)
                    await FallingEdge(self.dut.clk)
                # Bit3
                for i in range(16):
                    self.dut.rxd.value = bool(item.din & 0b00001000)
                    await FallingEdge(self.dut.clk)
                # Bit4
                for i in range(16):
                    self.dut.rxd.value = bool(item.din & 0b00010000)
                    await FallingEdge(self.dut.clk)
                # Bit5
                for i in range(16):
                    self.dut.rxd.value = bool(item.din & 0b00100000)
                    await FallingEdge(self.dut.clk)
                # Bit6
                for i in range(16):
                    self.dut.rxd.value = bool(item.din & 0b01000000)
                    await FallingEdge(self.dut.clk)
                # Bit7
                for i in range(16):
                    self.dut.rxd.value = bool(item.din & 0b10000000)
                    await FallingEdge(self.dut.clk)
                # Parity
                for i in range(16):
                    self.dut.rxd.value = get_parity(item.din)
                    await FallingEdge(self.dut.clk)
                # Stop
                for i in range(15):
                    self.dut.rxd.value = True
                    await FallingEdge(self.dut.clk)

            except QueueEmpty:
                # Idle
                self.dut.rxd.value = 1

    async def input_monitor(self):
        """For the input monitor, just acknowledge the fact that
        you have received an UART item, and pass it back."""
        input_monitor = UartRxMonitor(self.dut.rxd)
        cocotb.start_soon(input_monitor.run())
        input_monitor.set_baud_rate(self.baud_rate)

        while True:
            (dout, parity) = await input_monitor.out_queue.get()

            rstN = bool(self.dut.rstN.value)
            item = UartRxItem(din=dout, rstN=rstN)
            self.input_monitor_queue.put_nowait(item)


    async def output_monitor(self):
        """One valid or parity error per item received."""
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, "ps")
            valid = bool(self.dut.valid.value)
            parity_error = bool(self.dut.parity_error.value)
            dout = int(self.dut.dout.value)

            if (valid or parity_error):
                self.output_monitor_queue.put_nowait(UartRxOut(dout=dout, parity_error=parity_error))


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
            return UartRxOut(dout=0, parity_error=False)

        else:
            return UartRxOut(dout=item.din, parity_error=get_parity(item.din))