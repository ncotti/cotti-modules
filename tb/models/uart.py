# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti
from enum import IntEnum

import cocotb
from cocotb.handle import LogicObject
from cocotb.queue import Queue
from cocotb.triggers import Timer


def is_odd_parity(n: int) -> bool:
    """Return True if n has odd parity, False if it has even parity."""
    parity = False

    while n:
        parity = not parity
        n &= n - 1

    return parity


class UartState(IntEnum):
    IDLE = 0,
    START = 1,
    BITS = 2,
    PARITY = 3,
    STOP = 4,

class UartParity(IntEnum):
    NONE = 0,
    ODD = 1,
    EVEN = 2,




class UartMonitor:
    """The Uart monitor sees a UART txd or rxd lane and returns any
    valid data-frame transmitted through it.

    A valid data-frame should have the following structure:

    | IDLE / STOP   | START |  BIT0 || BIT7 | PARITY| STOP  |
    |   1           |  0    |   x   ||  x   |  ?    |   1   |

    Start bit, 8 data bits, optional parity bit, and stop bit.
    An error is reported if the stop bit is not one.
    """

    def __init__(self, txd_rxd: LogicObject, baud_rate: int = 0,
        parity: UartParity = UartParity.NONE, autostart: bool = True):
        """Connect the UART data lane to the monitor.

        * `txd_rxd`: txd or rxd UART data line.
        * `baud_rate`: Initial baud rate. It can be set at any time with
        `self.set_baud_rate()`.
        * `parity`: Parity bit (None, odd, even). It can be set at any time with
        `self.set_parity()`.
        * `autostart`: Whether to launch the `self.run()` in the background or not.
        """
        self.parity_queue = Queue()
        self.baud_rate_queue = Queue()
        self.out_queue = Queue()

        self.data_lane = txd_rxd
        self.baud_rate = baud_rate
        self.parity = parity
        self.clock_period_ps = 0

        if (autostart):
            cocotb.start_soon(self.run())

    def set_baud_rate(self, baud_rate: int):
        """Set the baud rate of the UART protocol.

        Baud rate changes will only take effect while in "IDLE" state, i.e.,
        if there is an on-going transaction, it will be ended with the previous
        baud rate.

        If baud rate is zero, then this monitor will be halted.
        """
        self.baud_rate_queue.put_nowait(baud_rate)


    def set_parity(self, parity: UartParity) -> None:
        """Set the parity bit of the UART protocol.

        Baud rate changes will only take effect while in "IDLE" state, i.e.,
        if there is an on-going transaction, it will be ended with the previous
        parity bit.
        """
        self.parity_queue.put_nowait(parity)

    async def read(self) -> tuple[int, bool, bool]:
        """Return the last UART data that was received.

        Output has the following structure:

        `(data, parity_error, stop_error)`
        """
        return await self.out_queue.get()


    async def _update_baud_rate(self) -> None:
        """Check whether a new baud rate was set,
        and update the clock period to over-sample by x16."""
        while (not self.baud_rate_queue.empty()):
            self.baud_rate = self.baud_rate_queue.get_nowait()

        while (self.baud_rate == 0):
            self.baud_rate = await self.baud_rate_queue.get()

        self.clock_period_ps = int(1e12 / (self.baud_rate * 16))

    async def _update_parity(self) -> None:
        """Check whether parity bit configuration was changed, and update the value."""
        while (not self.parity_queue.empty()):
            self.parity = self.parity_queue.get_nowait()

    async def run(self):
        """Continously checks the UART data lane and reports the value read as:

        `(dout, parity_error, stop_error)`

        Outputs can be retrieved through the `self.get_output()` method.
        """
        state = UartState.IDLE
        dout = 0
        parity_error = False
        stop_error = False

        await self._update_baud_rate()
        await self._update_parity()
        await Timer(self.clock_period_ps, "ps")

        while True:
            rxd = bool(self.data_lane.value)

            match state:
                case UartState.IDLE:
                    await self._update_baud_rate()
                    await self._update_parity()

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
                    parity_error = False
                    stop_error = False
                    await Timer(self.clock_period_ps * 16, "ps")

                case UartState.BITS:
                    for i in range(8):
                        rxd = bool(self.data_lane.value)
                        dout |= int(rxd) << i
                        await Timer(self.clock_period_ps * 16, "ps")
                    if (self.parity == UartParity.NONE):
                        state = UartState.STOP
                    else:
                        state = UartState.PARITY

                case UartState.PARITY:
                    if (self.parity == UartParity.EVEN):
                        parity_error = is_odd_parity(dout)
                    elif (self.parity == UartParity.ODD):
                        parity_error = not is_odd_parity(dout)
                    else:
                        parity_error = True
                    state = UartState.STOP
                    await Timer(self.clock_period_ps * 16, "ps")

                case UartState.STOP:
                    stop_error = not rxd
                    self.out_queue.put_nowait((dout, parity_error, stop_error))
                    state = UartState.IDLE
                    await Timer(self.clock_period_ps * 8, "ps")
                case _:
                    assert False



class UartDriver:
    """Simulate the existence of an UART in a rxd data lane.

    Data-frames sent through this driver have the following structure:

    | IDLE / STOP   | START |  BIT0 || BIT7 | PARITY| STOP  |
    |   1           |  0    |   x   ||  x   |  ?    |   1   |

    Start bit, 8 data bits, optional parity bit, and stop bit.
    """
    def __init__(self, data_lane: LogicObject, parity: UartParity = UartParity.NONE,
        baud_rate: int = 0, autostart:bool = True):
        """Connect the data lane to the driver.

        * `data_lane`: Signal (rxd or txd) that will be excited by this driver.
        * `parity`: Initial parity value.
        * `baud_rate`: Initial baud rate.
        * `autostart`: If True, then the driver will be queued to start.

        """
        self.parity_queue = Queue()
        self.baud_rate_queue = Queue()
        self.din_queue = Queue(1)

        self.data_lane = data_lane
        self.baud_rate = baud_rate
        self.parity = parity
        self.clock_period_ps = 0

        if (autostart):
            cocotb.start_soon(self.run())

    def set_baud_rate(self, baud_rate: int):
        """Set the baud rate of the UART protocol.

        Baud rate changes will only take effect while in "IDLE" state, i.e.,
        if there is an on-going transaction, it will be ended with the previous
        baud rate.

        If baud rate is zero, then this monitor will be halted.
        """
        self.baud_rate_queue.put_nowait(baud_rate)


    def set_parity(self, parity: UartParity) -> None:
        """Set the parity bit of the UART protocol.

        Baud rate changes will only take effect while in "IDLE" state, i.e.,
        if there is an on-going transaction, it will be ended with the previous
        parity bit.
        """
        self.parity_queue.put_nowait(parity)

    async def write(self, data:int, parity: UartParity | None = None,
        force_parity_error:bool = False, force_stop_error: bool = False) -> None:
        """Write new data through the UART.

        * `data`: Data to be written
        * `parity`: Parity bit to add to the data-frame.
        If None, the las parity configuration will be used.
        * `force_parity_error`: If True, then the parity error will be wrong
        on purpose, i.e., odd when even, and even when odd. This has no effect
        if no parity bit is to be driven.
        * `force_stop_error`: If True, then the stop bit will be set to zero,
        instead of one.
        """
        if (parity is not None):
            self.set_parity(parity)
        await self.din_queue.put((data, force_parity_error, force_stop_error))

    async def _update_baud_rate(self) -> int:
        while (not self.baud_rate_queue.empty()):
            self.baud_rate = self.baud_rate_queue.get_nowait()

        while (self.baud_rate == 0):
            self.baud_rate = await self.baud_rate_queue.get()

        self.clock_period_ps = int(1e12 / self.baud_rate)

    async def _update_parity(self) -> None:
        """Check whether parity bit configuration was changed, and update the value."""
        while (not self.parity_queue.empty()):
            self.parity = self.parity_queue.get_nowait()

    async def run(self):
        self.data_lane.value = True

        while True:
            self.data_lane.value = True
            (din, force_parity_error, force_stop_error) = await self.din_queue.get()

            await self._update_baud_rate()
            await self._update_parity()

            # Start
            self.data_lane.value = False
            await Timer(self.clock_period_ps, "ps")

            # Bit0 - Bit 7
            for i in range(8):
                self.data_lane.value = bool(din & (1 << i))
                await Timer(self.clock_period_ps, "ps")

            # Parity
            if (self.parity != UartParity.NONE):

                if (self.parity == UartParity.ODD):
                    parity_bit = (not is_odd_parity(din))
                elif (self.parity == UartParity.EVEN):
                    parity_bit = is_odd_parity(din)

                if (force_parity_error):
                    parity_bit = not parity_bit

                self.data_lane.value = parity_bit
                await Timer(self.clock_period_ps, "ps")

            # Stop
            self.data_lane.value = not force_stop_error
            await Timer(self.clock_period_ps, "ps")
