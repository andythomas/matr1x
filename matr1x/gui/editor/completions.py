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
"""Limit editor completions to the documented script surface."""

import io
import keyword
import tokenize
from typing import Any, TypeGuard

from matr1x.core.models import SystemInfo

from .lsp_types import LSPCompletionRequest, LSPPositionModel


def public_completions(
    system_info: SystemInfo,
    request: LSPCompletionRequest,
    completions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return completion items limited to the documented system API."""
    allowed = completion_surface(system_info, request)
    return [
        item
        for item in completions
        if not item.get("label", "").startswith("_")
        and (allowed is None or item.get("label") in allowed)
    ]


def completion_surface(system_info: SystemInfo, request: LSPCompletionRequest) -> set[str] | None:
    """Return allowed labels for a system attribute context, else None."""
    if request.source_position is None:
        return None
    prefix = _source_prefix(request.code, request.source_position)
    if prefix is None:
        return None
    accessor = _system_context(prefix)
    if accessor is None:
        return None
    if not accessor:
        return _accessor_names(system_info)
    return _member_names(system_info, accessor)


def _source_prefix(code: str, position: LSPPositionModel) -> str | None:
    """Return the source text before a one-based editor position."""
    lines = code.splitlines()
    if not 1 <= position.line <= len(lines):
        return None
    line = lines[position.line - 1]
    end = min(max(position.character - 1, 0), len(line))
    return line[:end]


def _system_context(prefix: str) -> str | None:
    """Return the accessor after ``system.`` or None outside a context.

    An empty string means the cursor follows ``system.`` and expects an
    accessor. A name means the cursor follows ``system.<accessor>.`` and
    expects a declared member.
    """
    tokens = _significant_tokens(prefix)
    if len(tokens) >= 4 and tokens[-4] == "system" and tokens[-3] == "." and tokens[-1] == ".":
        accessor = tokens[-2]
        if _is_public_name(accessor):
            return accessor
    if (
        len(tokens) >= 2
        and tokens[-2:] == ["system", "."]
        and (len(tokens) == 2 or tokens[-3] != ".")
    ):
        return ""
    return None


def _significant_tokens(source: str) -> list[str]:
    """Return names and operators from complete source fragments."""
    tokens: list[str] = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type in (tokenize.NAME, tokenize.OP):
                tokens.append(token.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return tokens


def _accessor_names(system_info: SystemInfo) -> set[str]:
    """Return valid accessor names exposed by the selections."""
    accessors = [selection.accessor_name for selection in system_info.selections]
    if not accessors:
        accessors = list(system_info.classes)
    return {accessor for accessor in accessors if _is_public_name(accessor)}


def _member_names(system_info: SystemInfo, accessor: str) -> set[str]:
    """Return declared parameters, devices, methods and variables."""
    names: set[str] = set()
    for parameter in system_info.parameters.values():
        if parameter.accessor == accessor and _is_public_name(parameter.attr_name):
            names.add(parameter.attr_name)
    for device in system_info.devices.values():
        if device.accessor == accessor and _is_public_name(device.attr_name):
            names.add(device.attr_name)
    for method in system_info.methods.values():
        if method.prefix == accessor and _is_public_name(method.name):
            names.add(method.name)
    for variable in system_info.variables.values():
        if variable.prefix == accessor and _is_public_name(variable.name):
            names.add(variable.name)
    return names


def _is_public_name(name: str | None) -> TypeGuard[str]:
    """Return whether a declared name is a valid public identifier."""
    if name is None:
        return False
    return name.isidentifier() and not keyword.iskeyword(name)
