# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti
from enum import Enum

from cocotb.handle import LogicObject
from cocotb.queue import Queue
from cocotb.triggers import Timer


class UartState(Enum):
    IDLE = 0,
    START = 1,
    BITS = 2,
    PARITY = 3,
    STOP = 4,


class UartRxMonitor:
    """The Uart monitor sees a UART txd or rxd lane, and returns any
    valid data-frame transmitted through it."""

    def __init__(self, rxd_signal: LogicObject):
        self.rxd = rxd_signal
        self.baud_rate_queue = Queue()
        self.out_queue = Queue()
        self.baud_rate = 0
        self.clock_period_ps = 0

    def set_baud_rate(self, baud_rate: int):
        """Set the baud rate of the UART protocol.

        Baud rate changes will only take effect while in "IDLE" state, i.e.,
        if there is an on-going transaction, it will be ended with the previous
        baud rate.
        """
        self.baud_rate_queue.put_nowait(baud_rate)

    async def get_output(self) -> tuple[int, bool]:
        """Return the """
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
                        state = UartState.BITS
                    dout = 0
                    parity = False
                    await Timer(self.clock_period_ps * 16, "ps")
                case UartState.BITS:
                    for i in range(8):
                        rxd = bool(self.rxd.value)
                        dout |= int(rxd) << i
                        await Timer(self.clock_period_ps * 16, "ps")
                    state = UartState.PARITY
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
