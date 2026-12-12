# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

import random

import pyuvm
from cotti_uvm import (
    Sequence,
    Tester,
)
from uart_tx_bfm import (
    UartTxBfm,
    UartTxExactDelayItem,
    UartTxItem,
    UartTxOverDelayItem,
    UartTxUnderDelayItem,
    uart_tx_golden_ref,
)


class RandomSeq(Sequence):
    def items(self) -> list[UartTxItem]:
        out = []

        # Send a burst, valid signal always on, so no delay in between signals
        for i in range(10):
            valid = 1
            din = random.randint(0, 255)
            item = UartTxExactDelayItem(din=din, valid=valid, hold_valid=True)
            out.append(item)

        # Completely random delays, valid signal is default to 0.
        for i in range(10):
            choice = random.choices([0, 1, 2], weights=[70, 15, 15])[0]

            valid = 1
            din = random.randint(0, 255)

            if (choice == 0):
                item = UartTxExactDelayItem(din=din, valid=valid, hold_valid=False)
            elif (choice == 1):
                item = UartTxUnderDelayItem(din=din, valid=valid, hold_valid=False)
            else:
                item = UartTxOverDelayItem(din=din, valid=valid, hold_valid=False)

            out.append(item)

        return out


@pyuvm.test()
class RandomTest(Tester):
    bfm = UartTxBfm
    golden_ref = uart_tx_golden_ref
    sequence = RandomSeq
