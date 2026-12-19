# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti
from cocotb.handle import LogicObject
from cocotb.queue import Queue
from cocotb.triggers import Timer


def get_parity(n: int) -> bool:
    """Return True if n has odd parity, False if it has even parity."""
    parity = False

    while n:
        parity = not parity
        n &= n - 1

    return parity


class UartDriver:
    def __init__(self, txd_signal: LogicObject):
        self.txd = txd_signal
        self.baud_rate_queue = Queue()
        self.din_queue = Queue(1)
        self.baud_rate = 0
        self.clock_period_ps = 0

    def set_baud_rate(self, baud_rate: int) -> None:
        self.baud_rate_queue.put_nowait(baud_rate)

    async def set_din(self, din:int) -> None:
        await self.din_queue.put(din)

    async def _update_baud_rate(self) -> int:
        while (not self.baud_rate_queue.empty()):
            self.baud_rate = self.baud_rate_queue.get_nowait()

        while (self.baud_rate == 0):
            self.baud_rate = await self.baud_rate_queue.get()

        self.clock_period_ps = int(1e12 / self.baud_rate)

    async def run(self):
        self.txd.value = True
        await self._update_baud_rate()

        while True:
            self.txd.value = True
            din = await self.din_queue.get()

            # Start
            self.txd.value = False
            await Timer(self.clock_period_ps, "ps")

            # Bit0 - Bit 7
            for i in range(8):
                self.txd.value = bool(din & (1 << i))
                await Timer(self.clock_period_ps, "ps")

            # Parity
            self.txd.value = get_parity(din)
            await Timer(self.clock_period_ps, "ps")
            # Stop
            self.txd.value = True
            await Timer(self.clock_period_ps, "ps")
