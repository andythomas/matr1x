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
#
"""Filter completions against the documented script surface."""

from matr1x.core.models import (
    SystemDevice,
    SystemInfo,
    SystemMethod,
    SystemParameter,
    SystemSelectionInfo,
    SystemVariable,
)
from matr1x.gui.editor.completions import public_completions
from matr1x.gui.editor.lsp_types import LSPCompletionRequest, LSPPositionModel


def system_info() -> SystemInfo:
    """Return information for one stateful dummy accessor."""
    accessor = "StatefulDummy_mode1"
    return SystemInfo(
        classes=[accessor],
        devices={
            "instrument2": SystemDevice(
                name="instrument2",
                description="Instrument handle.",
                attr_name="instrument2",
                accessor=accessor,
            )
        },
        parameters={
            "setpoint2": SystemParameter(
                name="setpoint2",
                unit="A",
                index=0,
                settable=True,
                attr_name="setpoint2",
                accessor=accessor,
            )
        },
        methods={
            "measure": SystemMethod(
                name="measure",
                prefix=accessor,
            )
        },
        variables={
            "value": SystemVariable(
                name="value",
                prefix=accessor,
            )
        },
        config={},
        selections=[
            SystemSelectionInfo(
                source="dummy",
                class_name="StatefulDummy",
                accessor_name=accessor,
            )
        ],
    )


def completion(prefix: str) -> LSPCompletionRequest:
    """Return a completion request with the cursor after the prefix."""
    position = LSPPositionModel(line=1, character=len(prefix) + 1)
    return LSPCompletionRequest(
        requestId=1,
        position=position,
        triggerCharacter=".",
        code=prefix,
        source_position=position,
    )


def labels(*names: str) -> list[dict[str, str]]:
    """Return minimal Monaco completion items."""
    return [{"label": name} for name in names]


def labels_of(completions: list[dict]) -> tuple[str, ...]:
    """Return the labels of Monaco completion items."""
    return tuple(item["label"] for item in completions)


def test_system_completion_keeps_only_declared_accessors():
    """After system., show selected accessors, not inherited helpers."""
    completions = public_completions(
        system_info(),
        completion("system."),
        labels("StatefulDummy_mode1", "StatefulDummy_mode2", "add_dev"),
    )

    assert labels_of(completions) == ("StatefulDummy_mode1",)


def test_accessor_completion_keeps_only_documented_members():
    """After an accessor., show only parameters, devices, methods, variables."""
    completions = public_completions(
        system_info(),
        completion("system.StatefulDummy_mode1."),
        labels(
            "setpoint2",
            "instrument2",
            "measure",
            "value",
            "add_dev",
            "set",
            "set_value",
            "_state",
        ),
    )

    assert labels_of(completions) == ("setpoint2", "instrument2", "measure", "value")


def test_deep_access_hides_private_names():
    """Nested attributes keep LSP results while hiding private names."""
    completions = public_completions(
        system_info(),
        completion("system.StatefulDummy_mode1.instrument2."),
        labels("query", "set_voltage", "_state"),
    )

    assert labels_of(completions) == ("query", "set_voltage")


def test_nested_system_name_is_not_a_script_context():
    """Only the leading system name starts a filterable context."""
    completions = public_completions(
        system_info(),
        completion("other.system."),
        labels("add_dev", "_state"),
    )

    assert labels_of(completions) == ("add_dev",)
