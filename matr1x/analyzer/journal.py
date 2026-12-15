# This file is part of a software collection for data acquisition (matr1x).
# Copyright (C) 2006-2026 matr1x developers
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""Record analysis actions for later replay and export."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import TypeAlias

__all__ = ["ActionRecord", "ActionValue", "Journal"]

ActionValue: TypeAlias = str | int | float | bool | Path | None


def utc_now() -> datetime:
    """Return the current timezone-aware UTC time."""
    return datetime.now(UTC)


@dataclass(frozen=True)
class ActionRecord:
    """Store one recorded session call."""

    method: str
    args: tuple[ActionValue, ...] = ()
    kwargs: Mapping[str, ActionValue] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        """Freeze the recorded arguments."""
        object.__setattr__(self, "args", tuple(self.args))
        object.__setattr__(self, "kwargs", MappingProxyType(dict(self.kwargs)))

    @property
    def call(self) -> str:
        """Return a compact human-readable representation of the call."""
        arguments = [repr(argument) for argument in self.args]
        arguments.extend(f"{name}={value!r}" for name, value in self.kwargs.items())
        return f"{self.method}({', '.join(arguments)})"


class Journal:
    """Store session calls in execution order."""

    def __init__(self) -> None:
        """Create an empty journal."""
        self._records: list[ActionRecord] = []

    def append(self, record: ActionRecord) -> None:
        """Append one action record."""
        self._records.append(record)

    def clear(self) -> None:
        """Remove all action records."""
        self._records.clear()

    def __iter__(self) -> Iterator[ActionRecord]:
        """Iterate over the recorded actions."""
        return iter(self._records)

    def __len__(self) -> int:
        """Return the number of recorded actions."""
        return len(self._records)

    @property
    def records(self) -> tuple[ActionRecord, ...]:
        """Return the recorded actions as a read-only sequence."""
        return tuple(self._records)
