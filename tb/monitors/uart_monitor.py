# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti
from enum import Enum

from cocotb.handle import LogicObject
from cocotb.queue import Queue
from cocotb.triggers import Timer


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

                    if (not rxd):
                        state = UartState.START
                        await Timer(self.clock_period_ps * 8, "ps")
                    else:
                        await Timer(self.clock_period_ps, "ps")

                case UartState.START:
                    if (rxd):
                        state = UartState.IDLE
                    else:
                        state = UartState.BIT0
                    dout = 0
                    parity = False
                    await Timer(self.clock_period_ps * 16, "ps")

                case UartState.BIT0:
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
                    state = UartState.IDLE
                    self.out_queue.put_nowait((dout, parity))
                    await Timer(self.clock_period_ps * 8, "ps")
                case _:
                    assert False
