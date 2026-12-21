# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026  Nicolas Gabriel Cotti

class Register:
    """General purpose read-write register."""
    def __init__(
        self,
        default: int = 0,
        read_mask: int = 0xFFFFFFFF,
        write_mask: int = 0xFFFFFFFF,
    ):
        """Parameters.

        * `default`: Reset value for the register.
        * `read_mask`: Bytes returned for a read operation.
        Setting `read_mask=0` is the same as setting a write-only register,
        since the read operation will return 0.
        * `write_mask`: Bytes written for a write operation.
        Setting `write_mask=0` is the same as setting a read-only register,
        since no bits will be written.
        """
        self.read_mask = read_mask
        self.write_mask = write_mask
        self.default_value = default
        self.value = default

    def read(self) -> int:
        """Read register value."""
        return self.value & self.read_mask

    def write(self, value: int) -> int:
        """Write register value. Returns the value written."""
        self.value = (
            (self.value & ~self.write_mask)
            | (value & self.write_mask)
        )

    def reset(self) -> None:
        """Reset to default value."""
        self.value = self.default_value


class RwRegister(Register):
    """Read-write register."""

class RoRegister(Register):
    """Read-only register. Write attempts are ignored."""
    def __init__(self, default: int = 0, read_mask = 0xFFFFFFFF):
        super().__init__(default=default, read_mask=read_mask, write_mask=0)

class WoRegister(Register):
    """Write-only register. Reads return 0."""
    def __init__(self, default: int = 0, write_mask: int = 0xFFFFFFFF):
        super().__init__(default=default, read_mask=0, write_mask=write_mask)


class RegisterFile:
    """Register file for a given peripheral.

    Handler read-write transaction between memory-mapped registers.
    """
    def __init__(self, registers: list[tuple[int, str, Register]]):
        """Params.

        * `registers`: List of tuples in the form of `(addr, name, register)`.
        """
        self.regs = {}
        self.addr_list = []
        self.name_to_addr = {}

        for addr, name, reg in registers:
            self.regs[addr] = reg
            self.regs[name] = reg
            self.name_to_addr[name] = addr
            self.addr_list.append(addr)

    def read(self, addr: int | str) -> int:
        """Read a register's value from the register file."""
        if not addr in self.regs:
            raise KeyError(f"Read from unmapped register address {addr:#X}")

        return self.regs[addr].read()

    def write(self, addr: int | str, value: int) -> None:
        """Write a register from the register file at the given address."""
        if not addr in self.regs:
            raise KeyError(f"Write to unmapped register address {addr:#X}")

        self.regs[addr].write(value)

    def address(self, name: str) -> int:
        """Get the address of a register by its name."""
        if name not in self.name_to_addr:
            raise KeyError(f"Unknown register name: {name}")

        return self.name_to_addr[name]

    def reset(self, addr: int | str) -> None:
        """Reset a register to its default value."""
        if not addr in self.regs:
            raise KeyError(f"Reset of unmapped register address {addr:#X}")

        self.regs[addr].reset()

    def reset_all(self) -> None:
        """Reset all register to their default values."""
        for reg in self.regs.values():
            reg.reset()

    def addresses(self) -> list[int]:
        """Return a list with all the registes' addresses."""
        return self.addr_list


