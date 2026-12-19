# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import logging
import random

import pyuvm
from cotti_uvm import (
    Sequence,
    Tester,
)
from uart_rx_bfm import UartRxBfm, UartRxGoldenRef, UartRxItem


class RandomSeq(Sequence):
    def items(self) -> list[UartRxItem]:
        out = []

        # Send a burst, valid signal always on, so no delay in between signals
        for i in range(10):
            din = random.randint(0, 255)
            item = UartRxItem(din=din)
            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartRxBfm
    golden_ref = UartRxGoldenRef
    sequence = RandomSeq
    end_delay_ns = 100000
    log_level = logging.INFO
