# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti
import cocotb
from cocotb.handle import LogicObject
from cocotb.queue import Queue
from cocotb.triggers import Timer

from tb.monitors.uart_monitor import UartParity


def is_odd_parity(n: int) -> bool:
    """Return True if n has odd parity, False if it has even parity."""
    parity = False

    while n:
        parity = not parity
        n &= n - 1

    return parity


class UartDriver:
    def __init__(self, data_lane: LogicObject, parity_signal: LogicObject,
        baud_rate: int = 0, autostart:bool = True):
        self.parity_queue = Queue()
        self.baud_rate_queue = Queue()
        self.din_queue = Queue(1)

        self.data_lane = data_lane
        self.baud_rate = baud_rate
        self.parity = parity_signal
        self.clock_period_ps = 0

        if (autostart):
            cocotb.start_soon(self.run())

    def set_baud_rate(self, baud_rate: int) -> None:
        self.baud_rate_queue.put_nowait(baud_rate)

    async def set_din(self, din:int, parity: UartParity,
        force_parity_error:bool = False, force_stop_error: bool = False) -> None:
        await self.din_queue.put((din, parity, force_parity_error, force_stop_error))

    async def _update_baud_rate(self) -> int:
        while (not self.baud_rate_queue.empty()):
            self.baud_rate = self.baud_rate_queue.get_nowait()

        while (self.baud_rate == 0):
            self.baud_rate = await self.baud_rate_queue.get()

        self.clock_period_ps = int(1e12 / self.baud_rate)

    async def run(self):
        self.data_lane.value = True

        while True:
            self.data_lane.value = True
            (din, parity, force_parity_error, force_stop_error) = await self.din_queue.get()

            await self._update_baud_rate()
            self.parity.value = parity

            # Start
            self.data_lane.value = False
            await Timer(self.clock_period_ps, "ps")

            # Bit0 - Bit 7
            for i in range(8):
                self.data_lane.value = bool(din & (1 << i))
                await Timer(self.clock_period_ps, "ps")

            # Parity
            if (parity != UartParity.NONE):

                if (parity == UartParity.ODD):
                    parity_bit = (not is_odd_parity(din))
                elif (parity == UartParity.EVEN):
                    parity_bit = is_odd_parity(din)

                if (force_parity_error):
                    parity_bit = not parity_bit

                self.data_lane.value = parity_bit
                await Timer(self.clock_period_ps, "ps")

            # Stop
            self.data_lane.value = not force_stop_error
            await Timer(self.clock_period_ps, "ps")
