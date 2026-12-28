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
"""Base system classes: System, StatefulSystem, Parameter and DcDict."""

from __future__ import annotations

import builtins
import importlib
import inspect
import keyword
import logging
import os
import re
import sys
import time
import types
from collections.abc import Callable, Iterable, Mapping
from functools import cached_property
from operator import attrgetter
from pathlib import Path
from types import MappingProxyType
from typing import (
    Any,
    ClassVar,
    Generic,
    Never,
    TypeGuard,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
    overload,
)

from pydantic import BaseModel, ValidationError
from typing_extensions import deprecated

import matr1x.core.config as core_config
from matr1x.core.error_handling import Error, Result, Success
from matr1x.core.metadata import APP_META_KEY, VALID_META_KEYS
from matr1x.core.models import (
    MeasurementData,
    Message,
    SystemCapability,
    SystemMethod,
    SystemReference,
    SystemVariable,
    UntypedConfigModel,
    format_validation_error,
)
from matr1x.core.util import (
    construct_query_string,
    default_separator,
    flatten,
    init_ascii_header,
    module_from_path,
    resolve_config_path,
)

BUILTIN_TYPES = frozenset(obj for obj in vars(builtins).values() if isinstance(obj, type))

ALLOWED_SIGNATURE_TYPES = BUILTIN_TYPES | {None}

logger = logging.getLogger(__name__)


ConfigScheme = tuple[str, tuple, dict[str, Any]]
ConfigValue = str | Callable[[], Any] | ConfigScheme
ConfigParameter = dict[str, ConfigValue]

T = TypeVar("T")
_ValueT = TypeVar("_ValueT")


class DcDict(dict):
    """
    Custom dictionary class that only allows append if key already exists.

    Extends the built-in dictionary class to modify its behavior
    when in append mode or when a merged system exists.
    In append mode non-empty entries are extended.

    Methods
    -------
    overwrite_value(key, value)
        Overwrite the value for a given key.
    """

    def __init__(self, system_ref, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.append = False
        self.system_ref = system_ref

    def __setitem__(self, key, value):
        """
        Set item in the dictionary with modified behavior.

        Wraps dict.__setitem__ to change behavior when in append mode
        or when a merged system exists (append in that case).

        Parameters
        ----------
        key : hashable
            The key to set.
        value : Any
            The value to set for the given key.
        """
        if self.system_ref.merged_system:
            # initialized subsystem, write into merged parent
            if key not in APP_META_KEY:
                # is meta key is non-editable, no append is allowed
                super().__setitem__(key, value)
                return
            self._append_value(key, value, ";@set:", ref=self.system_ref.merged_system.dcdata)
        elif self.append and self[key]:
            # read only mode is enabled, append values
            if key not in APP_META_KEY:
                # is meta key is non-editable, no append is allowed
                super().__setitem__(key, value)
                return
            self._append_value(key, value, ";@ap:")
        else:
            super().__setitem__(key, value)

    def _append_value(self, key, value, sep, ref=None):
        if not value:
            # only append values that are not None
            return
        if ref:
            # reference system is defined, write meta_data to that system
            if ref.get(key):
                # only append to available value if it exists (not None)
                ref[key] = sep.join([ref[key], value])
                return
            ref[key] = sep[1:] + value
        else:
            # append meta data to current current array
            if key in self.keys() and self[key]:
                super().__setitem__(key, sep.join([self[key], value]))
                return
            super().__setitem__(key, sep[1:] + value)


class _ParameterBase(Generic[_ValueT]):
    """
    Define a measurement parameter.

    Describes one parameter of a measurement, which can span a single
    or multiple columns of the data file.

    Parameters
    ----------
    name : str or list of str
        Name of the column(s). If a list, unit, default and chunks
        must be lists of the same length.
    unit : str or list of str
        Unit of the column(s).
    default : float or list of floats, optional
        Value always used unless the measurement specifies another
        one. If None (default), no default value is set.
    dtypes : str or list of str, optional
        Dtype used when saving to hdf5 files, not used for ascii
        files. Default is "f8" (8 byte float).
    chunks : int or list of int, optional
        Length of the readback value; a chunk of 1 (a single float)
        is assumed if None.
    setter : callable, str, or list, optional
        Called to set the values. Can be a callable with the
        signature `func(value, *args, **kwargs)`, a system
        method/property name, or a list
        [device_name, method_name, args, kwargs] (the args and kwargs
        entries are deprecated, use setter_args/setter_kwargs).
        Optional arguments are supplied via setter_args/setter_kwargs.
    getter : callable, str, or list, optional
        Called to fetch the values; same options as setter, with
        optional arguments supplied via getter_args/getter_kwargs.
    trigger : callable, str, or list, optional
        Trigger function; same options as getter, with optional
        arguments supplied via trigger_args/trigger_kwargs.
    label : str, optional
        Label if different from name, e.g. when an automatically
        generated label from a name list is not descriptive.

    Raises
    ------
    ValueError
        If parameter types or lengths are inconsistent.
    TypeError
        If parameter types are incorrect.
    """

    set_observer: ClassVar[Callable[..., None] | None] = None
    """Optional callback invoked after a descriptor sets a parameter."""

    def __init__(
        self,
        name: str | list[str] | None = None,
        unit: str | list[str] = "",
        setter=None,
        getter=None,
        default: float | list[float] | None = None,
        dtypes: str | list[str] | None = None,
        chunks=None,
        trigger=None,
        setter_args: tuple[Any] | list[Any] | None = None,
        setter_kwargs: dict[str, Any] | None = None,
        getter_args: tuple[Any] | list[Any] | None = None,
        getter_kwargs: dict[str, Any] | None = None,
        trigger_args: tuple[Any] | list[Any] | None = None,
        trigger_kwargs: dict[str, Any] | None = None,
        label: str | None = None,
    ):
        self.attr_name: str | None = None
        """Python identifier used for dot access, if declared in a class."""
        self.annotation: str = "Any"
        """Element type rendered for stub generation."""
        self._validate_column_shape(name, unit, dtypes, chunks, default)

        # set functions
        self.setter = setter
        self.getter = getter
        self.trigger = trigger
        # store optional function args/kwargs
        self.setter_args: tuple[Any] | list[Any] | None = setter_args
        self.setter_kwargs: dict[str, Any] | None = setter_kwargs
        self.getter_args: tuple[Any] | list[Any] | None = getter_args
        self.getter_kwargs: dict[str, Any] | None = getter_kwargs
        self.trigger_args: tuple[Any] | list[Any] | None = trigger_args
        self.trigger_kwargs: dict[str, Any] | None = trigger_kwargs
        # set identifiers
        self.unit: str | list[str] = self.verify(unit, str)
        self.name: str | list[str] = "" if name is None else self.verify(name, str)
        self.label: str
        if label:
            self.label = self.make_command_line_compatible(label)
        elif self.name:
            self.label = self.make_command_line_compatible(self.name)
        else:
            self.label = ""
        self.dtypes: str | list[str] | None
        if dtypes is None:
            # initialize dtypes to default value if unspecified
            if isinstance(self.unit, (list, tuple)):
                self.dtypes = ["f8"] * len(self.unit)
            else:
                self.dtypes = "f8"
        else:
            self.dtypes = self.verify(dtypes, str)
        # generate defaults or set to None
        self.default: float | list[float] | None = (
            self.verify(default, (int, float)) if default is not None else default
        )
        self.chunks = self._normalize_chunks(chunks, name)

    @staticmethod
    def _validate_column_shape(
        name: str | list[str] | None,
        unit: str | list[str],
        dtypes: str | list[str] | None,
        chunks: int | list[int] | None,
        default: float | list[float] | None,
    ) -> None:
        """Validate multi-column parameter inputs."""
        if not any(isinstance(value, (list, tuple)) for value in (name, unit)):
            return
        if not all(isinstance(value, (list, tuple)) for value in (name, unit)):
            raise TypeError(
                "Name, unit must be of the same type"
                " together with dtypes "
                "(i.e. all list or all string, "
                "dtypes can also be None)"
            )
        if dtypes is not None and not isinstance(dtypes, (list, type)):
            raise TypeError(
                "Name, unit must be of the same type"
                " together with dtypes "
                "(i.e. all list or all string, "
                "dtypes can also be None)"
            )
        columns = cast("list[str]", name)
        units = cast("list[str]", unit)
        if len(columns) != len(units):
            raise ValueError("Name and unit have unequal length")
        if dtypes is not None and len(columns) != len(dtypes):
            raise ValueError("Name and dtypes have unequal length")
        for value, key in zip([chunks, default], ["chunks", "default"]):
            if value is None:
                continue
            if not isinstance(value, (list, tuple)):
                raise TypeError(f"{key} must be list if name is list")
            if len(columns) != len(value):
                raise ValueError(f"{key} must have same length as name")

    def _normalize_chunks(
        self, chunks: int | list[int] | None, name: str | list[str] | None
    ) -> int | list[int]:
        """Normalize chunks to one value per column."""
        if chunks is None:
            if isinstance(name, (list, tuple)):
                return [1 for _ in name]
            return 1
        if isinstance(name, (list, tuple)):
            if isinstance(chunks, list):
                return [self.verify(chunk, int) for chunk in chunks]
            raise TypeError(f"Invalid type, expected list for chunks, but received {chunks}.")
        return self.verify(chunks, int)

    def __set_name__(self, owner: type, name: str) -> None:
        """Record the class-variable name and use it as the column name."""
        self.attr_name = name
        if not self.name:
            self.name = name
            if not self.label:
                self.label = self.make_command_line_compatible(name)

    @property
    def settable(self) -> bool:
        """Return whether the parameter has a setter."""
        return self.setter is not None

    def _index_on(self, instance: System) -> int:
        """Return the index of this parameter on a system instance."""
        for index, parameter in enumerate(instance.parameters):
            if parameter is self:
                return index
        for index, parameter in enumerate(instance.parameters):
            if parameter.attr_name is not None and parameter.attr_name == self.attr_name:
                return index
        raise RuntimeError(
            f"Parameter '{self.attr_name or self.name}' is not registered on "
            f"{instance.__class__.__name__}"
        )

    def __get__(self, instance: System | None, owner: type | None = None) -> _ValueT:
        """Read the parameter from the device associated with the instance."""
        if instance is None:
            return cast(_ValueT, self)
        if not instance.opened:
            name = self.attr_name or self.name
            raise RuntimeError(
                f"Parameter '{name}' can only be read while the system is open; "
                "call System.set() or measure_system() first."
            )
        return cast(_ValueT, instance.read_value(self._index_on(instance)))

    def __lt__(self, other: object) -> bool:
        """Define comparison function for sorting."""
        return bool(
            isinstance(other, _ParameterBase)
            and other.name is not None
            and "timeUTC" in other.name
        )

    def __eq__(self, other: object) -> bool:
        """Define equivalence of parameters."""
        return bool(
            isinstance(other, _ParameterBase)
            and self.name == other.name
            and self.unit == other.unit
        )

    @staticmethod
    def make_command_line_compatible(s: str | list[str]) -> str:
        """
        Convert input string(s) to command line argument format.

        Replaces non-alphanumeric characters with hyphens,
        converts to lowercase, and prepends with double dashes.
        If a list of strings is given only the first entry is
        used for the output generation.

        Parameters
        ----------
        s : str or list of str
            Input string(s) to convert to command line argument format.

        Returns
        -------
        str
            Command line argument compatible representation
            of the input string.
        """
        # If input is a list/tuple, use first element
        if isinstance(s, (list, tuple)):
            s = s[0]

        # Replace non-alphanumeric characters with hyphens,
        # convert to lowercase, and strip extra hyphens
        s = re.sub(r"[^a-zA-Z0-9]", "-", s).strip("-").lower()

        # Handle empty string fallback
        return s if s else "arg"

    def verify(self, param: T, cast: type[T] | tuple[type[T], ...]) -> T:
        """
        Verify param is of correct type or raise error.

        Parameters
        ----------
        param : Any
            Parameter to verify.
        cast : type or tuple of types
            Type(s) to check against.

        Returns
        -------
        Any
            The verified parameter.

        Raises
        ------
        TypeError
            If param is not of the correct type.
        """
        if isinstance(param, (list, tuple)):
            for val in param:
                if isinstance(val, (list, tuple)):
                    raise TypeError("Nested sequences are not allowed")
                if not isinstance(val, cast):
                    raise TypeError(f"Invalid type, expected {cast}")
            return param

        if isinstance(param, cast):
            return param

        raise TypeError(f"Invalid type, expected {cast}")


class Parameter(_ParameterBase[_ValueT]):
    """Declare a settable measurement parameter.

    Use the descriptor as a class variable of a system to make the
    parameter accessible as `system.MySystem.name` in matrix-script.
    The attribute name is the column name unless `name=` is supplied.

    Raises
    ------
    AttributeError
        If the parameter has no setter.
    """

    def __set__(self, instance: System, value: _ValueT) -> None:
        """Set the parameter through the device associated with the instance."""
        if self.setter is None:
            raise AttributeError(f"Parameter '{self.attr_name or self.name}' is read-only.")
        result = instance.set_value(self._index_on(instance), cast(Any, value))
        observer = type(self).set_observer
        if observer is not None:
            observer(instance, self, result)


class ReadOnlyParameter(_ParameterBase[_ValueT]):
    """Declare a parameter that scripts may read but not set.

    Accepts the constructor arguments of `Parameter`; assignment from
    a script raises `AttributeError`.
    """

    @property
    def settable(self) -> bool:
        """Return False; read-only parameters never have a setter."""
        return False

    def __set__(self, instance: System, value: Never) -> None:
        """Reject assignment of a read-only parameter."""
        raise AttributeError(f"Parameter '{self.attr_name or self.name}' is read-only.")


def _render_annotation(annotation: Any) -> str | None:
    """Render a supported annotation for stub generation, else None."""
    if annotation is type(None):
        return "None"
    origin = get_origin(annotation)
    if origin is None:
        if isinstance(annotation, type) and annotation.__module__ == "builtins":
            return annotation.__name__
        return None
    args = get_args(annotation)
    if origin is Union or origin is types.UnionType:
        rendered = [_render_annotation(arg) for arg in args]
        if any(item is None for item in rendered):
            return None
        return " | ".join(cast(str, item) for item in rendered)
    name = getattr(origin, "__name__", None)
    if name not in {"dict", "frozenset", "list", "set", "tuple"}:
        return None
    trailing = bool(args) and args[-1] is Ellipsis
    rendered_args = [_render_annotation(arg) for arg in args if arg is not Ellipsis]
    if not rendered_args or any(item is None for item in rendered_args):
        return None
    text = ", ".join(cast(str, item) for item in rendered_args)
    if trailing:
        text += ", ..."
    return f"{name}[{text}]"


def _infer_parameter_annotation(parameter: _ParameterBase) -> str:
    """Infer the element type from the declared columns or default."""
    if isinstance(parameter.name, (list, tuple)):
        return "list[float]"
    default = parameter.default
    if isinstance(default, bool):
        return "bool"
    if isinstance(default, (int, float)):
        return "float"
    if isinstance(default, str):
        return "str"
    if isinstance(default, (list, tuple)):
        return "list[float]"
    return "Any"


def _annotation_globals(cls: type) -> dict[str, Any] | None:
    """Return globals for evaluating postponed class annotations."""
    module = sys.modules.get(cls.__module__)
    if module is not None:
        return vars(module)
    for base in cls.__mro__:
        for value in vars(base).values():
            if isinstance(value, types.FunctionType):
                return value.__globals__
    return None


def _class_annotations(cls: type) -> dict[str, Any]:
    """Return evaluated class annotations, or an empty mapping."""
    annotations: dict[str, Any] = {}
    globalns = _annotation_globals(cls)
    try:
        if globalns is None:
            annotations = inspect.get_annotations(cls, eval_str=True)
        else:
            annotations = inspect.get_annotations(cls, eval_str=True, globals=globalns)
    except Exception:
        logger.debug("Could not evaluate annotations of %s", cls, exc_info=True)
    return annotations


def _parameter_element_type(annotation: Any) -> Any | None:
    """Return the element type of a Parameter annotation, else None."""
    origin = get_origin(annotation)
    if not (isinstance(origin, type) and issubclass(origin, _ParameterBase)):
        return None
    args = get_args(annotation)
    return args[0] if args else None


def _declared_parameter_annotation(cls: type, parameter: _ParameterBase) -> str:
    """Return the rendered element type declared for one parameter."""
    annotation = None
    if parameter.attr_name:
        annotation = _parameter_element_type(_class_annotations(cls).get(parameter.attr_name))
    if annotation is None:
        annotation = _parameter_element_type(getattr(parameter, "__orig_class__", None))
    rendered = _render_annotation(annotation)
    return rendered if rendered is not None else _infer_parameter_annotation(parameter)


class ConfigRef:
    """Reference a configuration value resolved during `System.set()`.

    Use it as a device constructor argument or keyword value to read
    `system.config.<key>` after configuration loading.

    Parameters
    ----------
    key : str
        Configuration attribute read from `system.config`.

    Raises
    ------
    TypeError
        If `key` is not a string.
    """

    def __init__(self, key: str) -> None:
        if not isinstance(key, str):
            raise TypeError(f"ConfigRef key must be a string, not {type(key).__name__}")
        self.key = key

    def __repr__(self) -> str:
        """Return the declarative constructor spelling."""
        return f"ConfigRef({self.key!r})"


class DeviceRef:
    """Reference an attribute of an earlier device during `System.set()`.

    Use it as a device constructor argument or keyword value to read
    an attribute of a driver initialized earlier in the same call.

    Parameters
    ----------
    device_name : str
        Declared device key initialized earlier in the same call.
    attr : str
        Attribute read from that device's live handle.

    Raises
    ------
    TypeError
        If `device_name` or `attr` is not a string.
    """

    def __init__(self, device_name: str, attr: str) -> None:
        if not isinstance(device_name, str) or not isinstance(attr, str):
            raise TypeError("DeviceRef device name and attribute must be strings")
        self.device_name = device_name
        self.attr = attr

    def __repr__(self) -> str:
        """Return the declarative constructor spelling."""
        return f"DeviceRef({self.device_name!r}, {self.attr!r})"


class Device(Generic[T]):
    """Declare a driver as a read-only system class variable.

    The generic argument is the live driver instance type. The
    declaration records the legacy `[class, args, kwargs]` construction
    entry; `System.set()` resolves it and constructs the driver later.

    Parameters
    ----------
    device_class : type
        Driver class constructed by `System.set()`.
    args : tuple, list, or callable, optional
        Positional constructor arguments, optionally resolved from a
        `System` instance.
    kwargs : dict or callable, optional
        Keyword constructor arguments, optionally resolved from a
        `System` instance.
    config_params : dict, optional
        Configuration keys stored in `system.system_config_params`.
    name : str, optional
        Device key; defaults to the class-variable name.

    Raises
    ------
    TypeError
        If `device_class` is not callable, `args` is not a tuple, list,
        or callable, or `kwargs` or `config_params` has a wrong type.
    ValueError
        If `name` is not a valid Python identifier.
    """

    def __init__(
        self,
        device_class: type[T],
        args: (
            tuple[Any, ...] | list[Any] | Callable[[System], tuple[Any, ...] | list[Any]] | None
        ) = None,
        kwargs: dict[str, Any] | Callable[[System], dict[str, Any]] | None = None,
        config_params: dict[str, Any] | None = None,
        name: str | None = None,
    ) -> None:
        if not callable(device_class):
            raise TypeError(f"Device driver must be callable, got {type(device_class).__name__}")
        if args is not None and not isinstance(args, (tuple, list)) and not callable(args):
            raise TypeError("Device args must be a tuple, list, or callable")
        if kwargs is not None and not isinstance(kwargs, dict) and not callable(kwargs):
            raise TypeError("Device kwargs must be a dict or callable")
        if config_params is not None and not isinstance(config_params, dict):
            raise TypeError("Device config_params must be a dict")
        if name is not None and (
            not isinstance(name, str) or not name.isidentifier() or keyword.iskeyword(name)
        ):
            raise ValueError(f"Device name {name!r} is not a valid Python identifier")
        self.device_class = device_class
        self.args = args
        self.kwargs = kwargs
        self.config_params = config_params
        self.name = name
        self.attr_name: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        """Record the declaring attribute name and default the device key."""
        self.attr_name = name
        if self.name is None:
            self.name = name

    @overload
    def __get__(self, instance: None, owner: type[System] | None = None) -> Device[T]: ...

    @overload
    def __get__(self, instance: System, owner: type[System] | None = None) -> T: ...

    def __get__(self, instance: System | None, owner: type[System] | None = None) -> Device[T] | T:
        """Return the live handle while open, or the descriptor on the class."""
        if instance is None:
            return self
        name = self.name or self.attr_name or "<device>"
        if not instance.opened:
            raise RuntimeError(
                f"Device '{name}' is only available while the system is open; "
                "call System.set() or measure_system() first."
            )
        entry = instance.devs.get(name)
        if type(entry) is list:
            raise RuntimeError(
                f"Device '{name}' has not been initialized; call System.set() first."
            )
        if entry is None:
            raise RuntimeError(f"Device '{name}' is not registered on {type(instance).__name__}.")
        return cast(T, entry)

    def __set__(self, instance: System, value: T) -> None:
        """Reject assignment; devices change only through the lifecycle."""
        name = self.name or self.attr_name or "<device>"
        raise AttributeError(f"Device '{name}' cannot be assigned; it is opened by System.set().")


def _simple_name(name: Any) -> TypeGuard[str]:
    """Return whether a name is usable as an identifier."""
    return isinstance(name, str) and name.isidentifier() and not keyword.iskeyword(name)


def _render_device_callable(value: Callable[..., Any]) -> str:
    """Render a callable without exposing its memory address."""
    module = getattr(value, "__module__", None)
    qualname = getattr(value, "__qualname__", None)
    if (
        isinstance(module, str)
        and isinstance(qualname, str)
        and "<" not in qualname
        and "<" not in module
    ):
        return f"{module}.{qualname}"
    return "<computed>"


def _render_device_value(value: Any, seen: set[int] | None = None) -> str:
    """Render a device constructor value without calling or inspecting it."""
    if isinstance(value, (ConfigRef, DeviceRef)):
        return repr(value)
    if value is None or type(value) in {bool, int, float, complex, str, bytes}:
        return repr(value)
    if type(value) in {list, tuple, set, frozenset, dict}:
        return _render_device_container(value, seen)
    if callable(value):
        return _render_device_callable(value)
    return "<object>"


def _render_device_container(value: Any, seen: set[int] | None) -> str:
    """Render a device constructor container, guarding against cycles."""
    seen = set() if seen is None else seen
    if id(value) in seen:
        return "<object>"
    seen.add(id(value))
    if type(value) is dict:
        items = ", ".join(
            f"{_render_device_value(key, seen)}: {_render_device_value(item, seen)}"
            for key, item in value.items()
        )
        return "{" + items + "}"
    if type(value) is list:
        opening, closing = "[", "]"
    elif type(value) is tuple:
        opening, closing = "(", ")"
    else:
        opening, closing = "{", "}"
    items = ", ".join(_render_device_value(item, seen) for item in value)
    if type(value) is tuple and len(value) == 1:
        items += ","
    rendered = f"{opening}{items}{closing}"
    if type(value) is frozenset:
        return f"frozenset({rendered})"
    return rendered


def _device_element_type(annotation: Any) -> Any | None:
    """Return the instance type of a Device annotation, else None."""
    origin = get_origin(annotation)
    if not (isinstance(origin, type) and issubclass(origin, Device)):
        return None
    args = get_args(annotation)
    return args[0] if args else None


def _declared_device_annotation(cls: type, device: Device[Any]) -> str:
    """Return the rendered instance type declared for one device."""
    annotation = None
    if device.attr_name:
        for base in cls.__mro__:
            annotation = _device_element_type(_class_annotations(base).get(device.attr_name))
            if annotation is not None:
                break
    if annotation is None:
        annotation = _device_element_type(getattr(device, "__orig_class__", None))
    if annotation is None:
        annotation = _device_annotation_fallback(cls, device)
    if annotation is None or annotation is Any:
        return "Any"
    rendered = _render_annotation(annotation)
    if rendered is not None:
        return rendered
    name = getattr(annotation, "__name__", None)
    return name if _simple_name(name) else "Any"


def _device_annotation_fallback(cls: type, device: Device[Any]) -> Any | None:
    """Evaluate a postponed device annotation without its source module."""
    if not device.attr_name:
        return None
    raw = None
    for base in cls.__mro__:
        raw = vars(base).get("__annotations__", {}).get(device.attr_name)
        if raw is not None:
            break
    if raw is None:
        return None
    if not isinstance(raw, str):
        return _device_element_type(raw)
    namespace = dict(_annotation_globals(cls) or {})
    localns = {"Device": Device}
    driver_name = getattr(device.device_class, "__name__", None)
    if _simple_name(driver_name):
        localns[driver_name] = device.device_class
    try:
        return _device_element_type(eval(raw, namespace, localns))
    except (NameError, SyntaxError, TypeError, AttributeError):
        match = re.fullmatch(r"\s*Device\s*\[\s*[A-Za-z_]\w*\s*\]\s*", raw)
        return device.device_class if match else None


def _driver_binding(device_class: Any, system_module: str) -> tuple[str | None, str | None]:
    """Return an importable module and binding for a driver class."""
    module_name = getattr(device_class, "__module__", None)
    qualname = getattr(device_class, "__qualname__", None)
    if not isinstance(module_name, str):
        return None, None
    if module_name in {"__main__", "dummyname"} or module_name == system_module:
        return None, None
    parts = module_name.split(".")
    if not all(_simple_name(part) for part in parts):
        return None, None
    return _find_driver_import(device_class, qualname, parts, system_module)


def _find_driver_import(
    device_class: Any, qualname: Any, parts: list[str], system_module: str
) -> tuple[str | None, str | None]:
    """Find the shortest loaded module that binds a driver class."""
    for index in range(1, len(parts) + 1):
        candidate = ".".join(parts[:index])
        if candidate == system_module:
            continue
        module = sys.modules.get(candidate)
        if module is None:
            continue
        binding = _module_driver_binding(module, device_class, qualname)
        if binding is not None:
            return candidate, binding
    return None, None


def _module_driver_binding(
    module: types.ModuleType, device_class: Any, qualname: Any
) -> str | None:
    """Return the name a module binds a driver class under, if any."""
    if _simple_name(qualname) and getattr(module, qualname, None) is device_class:
        return qualname
    for name, value in vars(module).items():
        if value is device_class and _simple_name(name):
            return name
    return None


def _render_device_description(device_class: Any, entry: list[Any]) -> str:
    """Render a device description without resolving its constructor."""
    class_name = getattr(device_class, "__name__", "<object>")
    args = f", args={_render_device_value(entry[1])}" if len(entry) > 1 and entry[1] else ""
    kwargs = f", kwargs={_render_device_value(entry[2])}" if len(entry) > 2 and entry[2] else ""
    return f"Device of class {class_name}{args}{kwargs}"


def _collect_declared_parameters(
    cls: type[System],
) -> tuple[Parameter | ReadOnlyParameter, ...]:
    """Collect parameter descriptors across the MRO in class-body order."""
    declared: dict[str, Parameter | ReadOnlyParameter] = {}
    for base in reversed(cls.__mro__):
        for name, value in vars(base).items():
            if isinstance(value, (Parameter, ReadOnlyParameter)):
                if value.attr_name is not None:
                    declared[value.attr_name] = value
            elif name in declared:
                del declared[name]
    own_names = {
        name
        for name, value in vars(cls).items()
        if isinstance(value, (Parameter, ReadOnlyParameter))
    }
    for parameter in declared.values():
        if parameter.attr_name in own_names:
            parameter.annotation = _declared_parameter_annotation(cls, parameter)
    return tuple(declared.values())


def _collect_declared_devices(cls: type[System]) -> tuple[Device[Any], ...]:
    """Collect device descriptors across the MRO in class-body order."""
    declared: dict[str, Device[Any]] = {}
    for base in reversed(cls.__mro__):
        for name, value in vars(base).items():
            if isinstance(value, Device):
                declared[value.attr_name or name] = value
            elif name in declared:
                del declared[name]
    keys: dict[str, str] = {}
    for attr_name, device in declared.items():
        key = device.name or attr_name
        if key in keys:
            raise ValueError(
                f"Device key '{key}' is declared by both '{keys[key]}' and '{attr_name}'"
            )
        keys[key] = attr_name
    return tuple(declared.values())


class System:
    """
    Define a measurement setup/system.

    A system is defined by its `Parameter`s (stored in `parameters`)
    and its devices (stored in `devs`). It provides functions to set,
    trigger and read the individual parameters, as well as set, query
    and reset functions to open and initialize the devices, query
    their configuration and return the system to a defined state.

    Attributes
    ----------
    parameters : list
        The parameters that make up the system.
    columns : list
        Column names extracted from the parameters.
    units : list
        Units extracted from the parameters.
    dtypes : list
        Dtypes extracted from the parameters.
    default_values : list
        Default values extracted from the parameters.
    chunks : list
        Chunk lengths extracted from the parameters.
    devs : dict
        The devices that belong to the system.
    dcdata : dict
        Telemetry according to the Dublin Core specification that can
        be used to generate header information, see `VALID_META_KEYS`.
    system_config_params : dict
        Custom device queries to read the configuration; keys match
        the device names in `devs`.
    name : str or None
        Optional instance name used by control GUIs and as the
        subsystem accessor for ordinary systems.
    """

    stateful: ClassVar[bool] = False
    """Whether construction requires one predefined state."""

    states: ClassVar[tuple[str, ...]] = ()
    """Ordered states exposed by a stateful system."""

    state_exclusion_groups: ClassVar[Mapping[str, str]] = MappingProxyType({})
    """Optional state-to-exclusion-group declarations."""

    _exclude_custom_information: ClassVar[bool] = False
    """Whether grab_information() skips the system's own custom
    attributes (set by wrapper systems such as MergedSystem)."""

    _declared_parameters: ClassVar[tuple[Parameter | ReadOnlyParameter, ...]] = ()
    """Parameters declared as class variables, in definition order."""

    _declared_devices: ClassVar[tuple[Device[Any], ...]] = ()
    """Device declarations collected across the class hierarchy."""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Collect the parameters and devices declared as class variables."""
        super().__init_subclass__(**kwargs)
        cls._declared_parameters = _collect_declared_parameters(cls)
        cls._declared_devices = _collect_declared_devices(cls)

    def _initial_parameters(self) -> list[Parameter | ReadOnlyParameter]:
        """Return the parameters declared on the class hierarchy."""
        return list(type(self)._declared_parameters)

    def __init__(self, name=None):
        """
        Initialize the System.

        Parameters
        ----------
        name : str, optional
            Name of the measurement system.
        """
        self._name: str | None = None
        self.name = name
        self._state: str | None = None
        self.source: str | None = None
        self.config_section: str | None = None

        self._config = core_config.config.matr1x.apps.matrix_script
        # define merged system reference
        self.merged_system: System | None = None
        self._reporter: Callable[[MeasurementData], None] | None = None
        # initialize lists for later use
        self.parameters: list[Parameter | ReadOnlyParameter] = self._initial_parameters()
        # per-parameter flag: True if the next read must trigger first
        self._needs_trigger: list[bool] = [True] * len(self.parameters)

        # initialize devices dict
        self.devs = {}
        self._devs_init = {}  # variable holding dev init info for reopeneing
        self._device_descriptors: dict[str, Device[Any]] = {}
        self.query_dict = {}  # store device information query

        # Allow warnings
        self.warnings: list[tuple[str, int]] = []

        # initialize flag to check whether system has been set
        self.opened = False
        self.system_config_params = {}
        self._register_declared_devices()

        # initialize HDF5 flag
        self._hdf5: bool = False
        # data filename variables
        self._filename: Path | None = None
        self._file_mode = "w"
        self._datafile_initialized = False

        # initialize empty config dictionary for system-specific configuration
        self.config: Any = {}

        # initialize empty sensitive_config dictionary for sensitive information
        # This dictionary will NOT be included in query results or file headers
        self.sensitive_config: UntypedConfigModel = UntypedConfigModel()
        self._sensitive_keys = []

        # Dublin Core metadata default entries
        self.dcdata: DcDict = DcDict(
            self,
            creator="",  # measurement user
            date=time.strftime(f"{core_config.datetimefmt}", time.localtime()),
            identifier="",  # sample name
            relation="",  # parent sample
            description="",  # comment
            source="",  # measurement system
            type="",  # type of measurement data (e.g., transport)
            publisher="",  # published of data, e.g., university/institute
            format="text/plain; charset=UTF-8",
            language="en",
        )

    @staticmethod
    def _is_config_scheme(value: object) -> TypeGuard[ConfigScheme]:
        """Return True if the value is a valid ConfigScheme tuple."""
        return (
            type(value) is tuple
            and len(value) == 3
            and isinstance(value[0], str)
            and isinstance(value[1], tuple)
            and isinstance(value[2], dict)
        )

    @staticmethod
    def _query_device_config(device_handle: object, query: str) -> str:
        """Query a device config string via ``query`` or ``ask``."""
        query_method = getattr(device_handle, "query", None)
        if callable(query_method):
            return str(query_method(query))

        ask_method = getattr(device_handle, "ask", None)
        if callable(ask_method):
            return str(ask_method(query))

        raise AttributeError(
            f"config_params entry {query!r} needs a device query method, "
            "but neither query() nor ask() is available"
        )

    @staticmethod
    def _device_query(device_handle: object, config_params: ConfigParameter) -> dict[str, Any]:
        """
        Query the current configuration of the device.

        Parameters
        ----------
        device_handle : object
            Must be an open device that implements a query
            or ask function.
        config_params : dict
            Dictionary must adhere to the following format. Key is
            descriptor which is used to identify the parameter. The
            corresponding values must be one of:

            * An attribute or method name (if callable
              without arguments of the device object)
            * A callable function (without arguments)
            * A query string for the device
            * A list of the following scheme
            [method_name : str, args : tuple, kwargs : dict]

        Returns
        -------
        dict
            A dictionary of dictionaries containing the
            configuration. The keys of are the parameters
            that were queried.
        """
        if hasattr(device_handle, "name"):
            device_id = str(device_handle.name)
        else:
            device_id = device_handle.__class__.__name__
        adapter = getattr(device_handle, "adapter", None)
        connection = getattr(adapter, "connection", None)
        resource_name = getattr(connection, "resource_name", None)
        if resource_name:
            device_id += f" {resource_name}"
        retquery: dict[str, Any] = {}
        for k, q in config_params.items():
            try:
                if isinstance(q, str) and not callable(q):
                    try:
                        attr = getattr(device_handle, q)
                    except AttributeError:
                        line = System._query_device_config(device_handle, q)
                    else:
                        if callable(attr):
                            line = attr()
                        else:
                            line = attr
                elif callable(q) and not isinstance(q, tuple) and not isinstance(q, str):
                    line = q()
                elif System._is_config_scheme(q) and not callable(q):
                    method = getattr(device_handle, q[0])
                    if not callable(method):
                        raise TypeError(f"config_params: method '{q[0]}' is not callable")
                    line = str(method(*q[1], **q[2]))
                else:
                    raise ValueError(f"config_params: Ambiguous class of {q!r}")
            except Exception:
                logger.exception("exception during config query of %s", device_id)
                raise
            retquery[k] = line
        return retquery

    @property
    def name(self) -> str | None:
        """Return the optional instance name."""
        return self._name

    @name.setter
    def name(self, value: str | None) -> None:
        """Set the instance name while retaining the legacy ``__name__`` field."""
        self._name = None if value is None else str(value)
        self.__name__ = str(value)

    @property
    def accessor_name(self) -> str:
        """Return the attribute name used to expose this subsystem after merging."""
        if self.stateful and self.state is not None:
            family = type(self).family_class() if isinstance(self, StatefulSystem) else type(self)
            return f"{family.__name__}_{self.state}"
        if self.name is not None and self.name.isidentifier() and not keyword.iskeyword(self.name):
            return self.name
        return self.__class__.__name__

    @property
    def state(self) -> str | None:
        """Return the immutable construction state, if any."""
        return self._state

    def load_config(
        self,
        model_class: type[BaseModel],
        section: str,
        sensitive_keys: list[str] | None = None,
    ) -> None:
        """
        Load and validate a configuration section from the matr1x TOML file.

        The configuration is loaded from the specified section
        of the global matr1x configuration and validated against
        the provided Pydantic model class.

        Parameters
        ----------
        model_class : type[BaseModel]
            The Pydantic model class to use for validation.
        section : str
            The TOML section name to load (e.g.,
            'matr1x.systems.my_system').
        sensitive_keys : list[str], optional
            A list of keys that should be moved to sensitive_config.
        """
        self._load_config_section(model_class, section, sensitive_keys)

    def _load_config_section(
        self,
        model_class: type[BaseModel],
        section: str,
        sensitive_keys: list[str] | None = None,
    ) -> None:
        """Load one already resolved static or instance-specific config section."""
        self.config_section = section
        config_data = resolve_config_path(core_config.config, section)

        # If it is a model (e.g. from MainConfig.model_extra), convert to dict
        if hasattr(config_data, "model_dump"):
            config_data = config_data.model_dump(by_alias=True)

        try:
            # Validate the config data
            validated_config = model_class.model_validate(config_data)
        except (ValidationError, TypeError, ValueError) as e:
            from matr1x.core.config import validation_errors

            msg = format_validation_error(e, base=f"{section}.")
            validation_errors.append(msg)
            # Preserve supplied values and model defaults for the config editor.
            # Execution applications block invalid configurations before running.
            validated_config = model_class.model_construct(**config_data)

        if sensitive_keys:
            # Move sensitive keys to sensitive_config
            sensitive_data = {}
            for key in sensitive_keys:
                # Check if the key exists as a field or in extra attributes
                # Standard BaseModel doesn't support 'in', so we use getattr
                sentinel = object()
                val = getattr(validated_config, key, sentinel)
                if val is not sentinel:
                    sensitive_data[key] = val
            self.sensitive_config = UntypedConfigModel(
                **{**self.sensitive_config.model_dump(), **sensitive_data}
            )
            self._sensitive_keys = sensitive_keys

        self.config = validated_config

    @property
    def filename(self) -> Path | None:
        """Path of the data file used to store measurement data."""
        return self._filename

    @filename.setter
    def filename(self, value: Path | str | None) -> None:
        value = Path(value) if value is not None else None
        self._filename = value

    @classmethod
    def from_file(
        cls,
        filename: str | Path | SystemReference,
    ) -> Result[System, str]:
        """
        Load and construct a static or stateful system from a file or module.

        A system module must define exactly one local ``System``
        subclass. Stateful subclasses receive their required
        state during construction. Legacy initialized ``system``
        exports remain supported for static systems with a
        deprecation warning.
        """
        try:
            reference = SystemReference.from_value(filename)
        except ValidationError as error:
            return Error(str(error))
        definition_result = cls._load_definition(reference.source)
        if isinstance(definition_result, Error):
            return definition_result
        definition, normfilename, legacy_warning = definition_result.value

        system_result = cls._instantiate_definition(definition, reference)
        if isinstance(system_result, Error):
            return system_result
        system = system_result.value

        system.source = reference.source
        system.__name__ = str(normfilename)
        if legacy_warning:
            system.warnings.append(legacy_warning)
        return Success(system)

    @classmethod
    def _load_definition(
        cls,
        source: str,
    ) -> Result[tuple[type[System] | System, Path | str, tuple[str, int] | None], str]:
        """Import a system source and return its class or legacy instance."""
        from matr1x.core.pymeasure_threading_fix import apply_pymeasure_threading_fix

        apply_pymeasure_threading_fix()
        module_result = cls._import_system_module(source)
        if isinstance(module_result, Error):
            return module_result
        module, normfilename = module_result.value
        return cls._system_definition_from_module(module, normfilename)

    @staticmethod
    def _import_system_module(source: str) -> Result[tuple[Any, Path | str], str]:
        """Import a system module from a path or an installed module name."""
        normfilename = Path(source).expanduser()
        if normfilename.is_file():
            try:
                return Success((module_from_path(normfilename), normfilename))
            except PermissionError:
                return Error("System file is not readable.")
            except (ImportError, TypeError, ValueError) as error:
                return Error(f"{type(error).__name__}: {error}")

        if normfilename.suffix == ".py":
            normfilename = normfilename.stem
        return System._import_module_by_name(str(normfilename), normfilename)

    @staticmethod
    def _import_module_by_name(
        normfilestr: str, normfilename: Path | str
    ) -> Result[tuple[Any, Path | str], str]:
        """Import an installed system module, including bundled system modules."""
        candidates = [normfilestr, f"matr1x.systems.{normfilestr}"]
        for name in candidates:
            try:
                module = (
                    importlib.reload(sys.modules[name])
                    if name in sys.modules
                    else importlib.import_module(name)
                )
                return Success((module, normfilename))
            except ModuleNotFoundError as error:
                if error.name != name:
                    return Error(f"{type(error).__name__}: {error}")
            except (ImportError, TypeError, ValueError) as error:
                return Error(f"{type(error).__name__}: {error}")
        return Error(f"Could neither import '{normfilestr}' nor 'matr1x.systems.{normfilestr}'")

    @staticmethod
    def _system_definition_from_module(
        module: Any, normfilename: Path | str
    ) -> Result[tuple[type[System] | System, Path | str, tuple[str, int] | None], str]:
        """Find the single supported system definition in an imported module."""
        legacy_name = "system"
        system = getattr(module, legacy_name, None)

        if isinstance(system, System):
            legacy_warning = (
                (
                    f"Using an initialized System instance exported as '{legacy_name}' is "
                    "deprecated; define exactly one local System subclass instead."
                ),
                logging.WARNING,
            )
        else:
            # Imported base classes do not qualify: the system file itself
            # must define the single concrete class that Matrix instantiates.
            # State implementations are selected by their family class, so
            # only the family is considered the module entry point.
            system_classes = {
                value
                for value in vars(module).values()
                if inspect.isclass(value)
                and value is not System
                and issubclass(value, System)
                and value.__module__ == module.__name__
                and not (
                    issubclass(value, StatefulSystem)
                    and value.__dict__.get("_state_name") is not None
                )
            }
            if not system_classes:
                return Error(
                    "The system file must define exactly one local System subclass; none found."
                )
            if len(system_classes) > 1:
                names = ", ".join(sorted(system_class.__name__ for system_class in system_classes))
                return Error(
                    "The system file must define exactly one local System subclass; "
                    f"found: {names}."
                )
            system_class = cast(type[System], system_classes.pop())
            return Success((system_class, normfilename, None))
        return Success((system, normfilename, legacy_warning))

    @classmethod
    def inspect_file(
        cls,
        filename: str | Path | SystemReference,
    ) -> Result[SystemCapability, str]:
        """Inspect a system definition without constructing a system instance."""
        try:
            reference = SystemReference.from_value(filename)
        except ValidationError as error:
            return Error(str(error))
        definition_result = cls._load_definition(reference.source)
        if isinstance(definition_result, Error):
            return definition_result

        definition, _, _ = definition_result.value
        system_class = definition if inspect.isclass(definition) else type(definition)
        stateful = issubclass(system_class, StatefulSystem)
        if not stateful and getattr(system_class, "stateful", False):
            return Error(
                f"Stateful system class '{system_class.__name__}' must inherit StatefulSystem"
            )
        states: tuple[str, ...] = ()
        groups: dict[str, str] = {}
        if stateful:
            try:
                states, groups = system_class.state_declaration()
                system_class.validate_state_classes()
            except (TypeError, ValueError) as error:
                return Error(f"Stateful system '{reference.source}' is invalid: {error}")
        return Success(
            SystemCapability(
                source=reference.source,
                stateful=stateful,
                states=states,
                state_exclusion_groups=groups,
                class_name=system_class.__name__,
            )
        )

    @staticmethod
    def _instantiate_definition(
        definition: type[System] | System, reference: SystemReference
    ) -> Result[System, str]:
        """Construct a static or stateful system from an imported definition."""
        if isinstance(definition, System):
            if definition.stateful:
                return Error(
                    f"Stateful system '{reference.source}' must be defined as a "
                    "StatefulSystem subclass, not an initialized module export"
                )
            if reference.state is not None:
                return Error(f"Static system '{reference.source}' does not accept a state")
            return Success(definition)
        if issubclass(definition, StatefulSystem):
            if reference.state is None:
                return Error(f"Stateful system '{reference.source}' requires a state")
            try:
                return Success(definition(reference.state))
            except (TypeError, ValueError) as error:
                return Error(str(error))
        if definition.stateful:
            return Error(
                f"Stateful system class '{definition.__name__}' must inherit StatefulSystem"
            )
        if reference.state is not None:
            return Error(f"Static system '{reference.source}' does not accept a state")
        return Success(definition())

    @property
    def hdf5(self) -> bool:
        """
        Get whether the system requires or uses HDF5 format for data storage.

        Determines if HDF5 format is needed based on the structure
        of parameter chunks. HDF5 is required if any parameter:
        - Has a list/tuple of chunks but single name
        - Has nested tuple chunks
        - Has any chunk size greater than 1

        Returns
        -------
        bool
            True if HDF5 format is required, False if plain
            text format can be used.
        """
        # check if hdf5 format has to be used
        for parm in self.parameters:
            if isinstance(parm.chunks, (list, tuple)):
                if (
                    not isinstance(parm.name, (list, tuple))
                    or any(isinstance(p, (tuple,)) for p in parm.chunks)
                    or any(p > 1 for p in parm.chunks)
                ):
                    self.hdf5 = True
            elif parm.chunks > 1:
                self.hdf5 = True
        return self._hdf5

    @hdf5.setter
    def hdf5(self, value: bool) -> None:
        """
        Set the HDF5 format flag and update the data format accordingly.

        Parameters
        ----------
        value : bool
            Whether to use HDF5 format (True) or plain text
            format (False)
        """
        if self._hdf5 == value:
            return
        self._hdf5 = value
        if value is True:
            self.dcdata["format"] = "application/x-hdf5"
        else:
            self.dcdata["format"] = "text/plain; charset=UTF-8"

    @deprecated(
        "System.add_param() is deprecated since 8.7.0; declare the parameter "
        "as a class variable instead. It will be removed in 9.0.0.",
        category=None,
    )
    def add_param(
        self,
        name: str | list[str],
        unit: str | list[str],
        setter=None,
        getter=None,
        default: float | list[float] | None = None,
        dtype: str | list[str] | None = None,
        chunks=None,
        trigger=None,
        setter_args: tuple[Any] | list[Any] | None = None,
        setter_kwargs: dict[str, Any] | None = None,
        getter_args: tuple[Any] | list[Any] | None = None,
        getter_kwargs: dict[str, Any] | None = None,
        trigger_args: tuple[Any] | list[Any] | None = None,
        trigger_kwargs: dict[str, Any] | None = None,
    ):
        """Append a legacy parameter to the system.

        Prefer declaring parameters as class variables, e.g.
        `dev_p2: Parameter[float] = Parameter(...)`, which also enables
        dot access in matrix-script. This method remains for parameters
        without a class variable and for compatibility.

        Notes
        -----
        Deprecated in 8.7.0; declare the parameter as a class variable.
        """
        self.parameters.append(
            Parameter(
                name,
                unit,
                setter=setter,
                getter=getter,
                default=default,
                dtypes=dtype,
                trigger=trigger,
                chunks=chunks,
                setter_args=setter_args,
                setter_kwargs=setter_kwargs,
                getter_args=getter_args,
                getter_kwargs=getter_kwargs,
                trigger_args=trigger_args,
                trigger_kwargs=trigger_kwargs,
            )
        )
        self._needs_trigger.append(True)

    @deprecated(
        "System.add_dev() is deprecated since 8.7.0; declare the device "
        "as a class variable instead. It will be removed in 9.0.0.",
        category=None,
    )
    def add_dev(self, name, descriptor, args=None, kwargs=None, config_params=None):
        """
        Add a device to the device dictionary.

        Parameters
        ----------
        name : str
            Unique device name, will be dictionary key.
        descriptor : object
            Device instance (must neither be initialized nor opened).
        args : tuple, optional
            Tuple containing args passed upon device initialization.
        kwargs : dict, optional
            Dictionary with kwargs passed upon device initialization.
        config_params : dict, optional
            Dictionary with query configuration, see query
            function for details.

        Notes
        -----
        Deprecated in 8.7.0; declare the device as a class variable.
        """
        if name in self.devs:
            raise ValueError(f"Device '{name}' is already registered")
        if args is not None and kwargs is not None:
            entry = [descriptor, args, kwargs]
        elif kwargs is not None:
            entry = [descriptor, (), kwargs]
        elif args is not None:
            entry = [descriptor, args]
        else:
            # device instance can be initialized without arguments
            entry = [descriptor, ()]
        self.devs[name] = entry
        self._devs_init[name] = entry
        if config_params is not None:
            self.system_config_params[name] = config_params

    @property
    def columns(self) -> list[str | list[str]]:
        """
        Return a list of column names extracted from parameters.

        Returns
        -------
        list
            List containing the name of each parameter column
        """
        return [parm.name for parm in self.parameters]

    @property
    def labels(self) -> list[str]:
        """
        Return a list of labels extracted from parameters.

        Returns
        -------
        list
            List containing the label of each parameter
        """
        return [parm.label for parm in self.parameters]

    @property
    def units(self) -> list[str | list[str]]:
        """
        Return a list of units extracted from parameters.

        Returns
        -------
        list
            List containing the units of each parameter
        """
        return [parm.unit for parm in self.parameters]

    @property
    def default_values(self) -> list[None | float | list | tuple]:
        """
        Return a list of default values extracted from parameters.

        Returns
        -------
        list
            List containing the default value of each parameter
        """
        return [parm.default for parm in self.parameters]

    @property
    def chunks(self) -> list[int | list | tuple]:
        """
        Return a list of chunks extracted from parameters.

        Returns
        -------
        list
            List containing the chunks of each parameter
        """
        return [parm.chunks for parm in self.parameters]

    @property
    def dtypes(self) -> list[str | list[str] | None]:
        """
        Return a list of dtypes extracted from parameters.

        Returns
        -------
        list
            List containing the dtype of each parameter
        """
        return [parm.dtypes for parm in self.parameters]

    def report(self, data: MeasurementData) -> None:
        """
        Report data through the communication layer.

        A runner can install a callback with `set_reporter` to receive
        measurement data directly.

        Parameters
        ----------
        data : MeasurementData
            The data to report.
        """
        if self._reporter is not None:
            self._reporter(data)
        # Defer to merged_system if it is present
        elif self.merged_system:
            self.merged_system.report(data)

    def set_reporter(self, reporter: Callable[[MeasurementData], None]) -> None:
        """Set the callback that forwards measurement data to the runner."""
        self._reporter = reporter

    def generate_datafilename(
        self, outputfile: str | Path = "", inputfile: str | Path = "", append=False
    ) -> Path:
        """
        Generate output datafile name.

        No file should be overwritten. If append=True an
        existing datafile can be amended. In all other cases a
        new file name is generated.

        The datafilename will be generated preferentially from
        the outputfile or the inputfile-name. An appropriate
        extension is automatically added.

        Parameters
        ----------
        outputfile : str | Path, optional
            Output filename which should be used.
            Potentially a running number will be added to
            avoid overwriting an existing file.
        inputfile : str | Path, optional
            If outputfile is empty this string will be used
            to generate a datafile name.
        append : bool, optional
            Flag to decide if one should append to a
            potentially existing datafile.

        Returns
        -------
        Path
            Generated datafile.
        """
        # check whether hdf5 is required and change output extensions
        if self.hdf5 is True:
            # append h5 to filename to discern filetypes
            file_extension = ".h5" + core_config.output_extension
        else:
            file_extension = core_config.output_extension
        refileext = file_extension.replace(".", r"\.")

        if outputfile:
            datafile = Path(outputfile).expanduser()
        elif inputfile:  # no output file given -> input filename as template
            datafile = Path(inputfile).expanduser().with_suffix("")
            # generate fallback option for the datafile name
        else:  # no output nor input file, generate from system names
            timestamp = time.strftime(core_config.datetimefmt, time.localtime())
            filename = Path(self.__name__).stem
            datafile_name = f"{timestamp}_{filename}"
            if os.name == "nt":
                # Windows does not like : in filenames
                datafile_name = datafile_name.replace(":", "")
            datafile = Path(datafile_name)
        # check if file extension was provided
        if not re.search(f"{refileext}$", str(datafile)):
            # Remove existing extensions and add the correct one
            cleaned_name = re.sub(r"(\.h5)?\.ma\d$", "", str(datafile))
            datafile = Path(cleaned_name + file_extension)
        if not datafile.exists():
            # use the unmodified file name
            self.filename = datafile
            self._file_mode = "w"
            return datafile
        if append:
            self.filename = datafile
            self._file_mode = "a"
            return datafile

        # in case extension and running number are already attached to
        # the filename, replace in outputfile
        outfile_str = re.sub(r"(_\d+)?(\.h5)?\.ma\d$", "", str(datafile))
        outfile = Path(outfile_str)
        # check filename and increase "extension number" to protect existing data
        extension = None
        for extension in range(1, 10000):
            candidate_file = outfile.with_name(f"{outfile.name}_{extension}{file_extension}")
            if not candidate_file.exists():
                break
        if extension is None:
            raise RuntimeError("Could not find available filename after 10000 attempts")
        # as last resort start a new file
        # append the next possible number as file extension
        outfile = outfile.with_name(f"{outfile.name}_{extension}{file_extension}")
        self.filename = outfile
        self._file_mode = "w"
        return outfile

    def clear_parameters(self) -> None:
        """Clear all system parameters."""
        # del self.parameters
        self.parameters = []
        self._needs_trigger = []

    def _inform_exception(self, i, func, action):
        """
        Print information about an exception.

        In best case identify a device related to the exception.

        Parameters
        ----------
        i : int or str
            Index or name of the parameter where the exception occurred.
        func : callable, str, or list
            Function, parameter name or list used when the
            parameter occurred.
        action : str
            String with action (verb) during which the
            exception occurred.
        """
        # print column identifier upon any exception
        if i in self.columns:
            colid = i
        else:
            colid = self.columns[i]
        info = f"Exception occured when {action} column {colid}"
        # print device identifier if available
        if callable(func):
            info += f" via function {func.__name__}."
        elif isinstance(func, str):
            info += f" via {func}."
        elif isinstance(func, (list, tuple)):
            if len(func) >= 2:
                info += f" related to device {func[0]}, parameter {func[1]}."
            else:
                info += f" with list-like property: {func!s}."
        print(info)  # noqa: T201

    def set_value(
        self, i: int | str, values: float | list[float] | None
    ) -> float | list[float] | None:
        """
        Set a parameter i to values.

        Takes the column name or index and sets the
        corresponding parameter as defined by the setter of the
        parameter, take care to send a correct list. If the
        setter is None, returns the send values (most likely nan
        or None).

        Parameters
        ----------
        i : int or str
            Index or name of the parameter that should be set.
        values : float or list of floats
            Values that should be written to the parameter/device.

        Returns
        -------
        float or list of floats
            Returns the values that have been set to the device.

        Raises
        ------
        TypeError
            If column cannot be identified.
        """
        if isinstance(i, str) and i in self.columns:
            idx = self.columns.index(i)
        elif isinstance(i, int) and i < len(self.columns):
            idx = i
        else:
            raise ValueError(f"Invalid index or name: {i}")
        setter = self.parameters[idx].setter
        args = self.parameters[idx].setter_args
        kwargs = self.parameters[idx].setter_kwargs
        if setter is None or values is None:
            return values

        if isinstance(values, Iterable):
            # parameter list, verify values
            values = list(map(float, values))
        else:
            values = float(values)

        try:
            if callable(setter) is True:
                self._set_by_func(setter, values, args, kwargs)
            elif isinstance(setter, str):
                self._set_by_attr(setter, values, args, kwargs)
            else:
                self._set_by_list(setter, values, args, kwargs)
        except Exception:
            self._inform_exception(i, setter, "setting")
            raise

        # a new setpoint requires a fresh trigger before the next read
        self._needs_trigger[idx] = True
        return values

    def _set_by_func(self, func, value, args, kwargs):
        """
        Set values by a function call.

        The function call includes optional arguments and
        kwarguments only when they are not None.

        Parameters
        ----------
        func : callable
            Function to call.
        value : Any
            Value to set.
        args : tuple or None
            Optional positional arguments.
        kwargs : dict or None
            Optional keyword arguments.
        """
        if not args and not kwargs:
            func(value)
        elif not kwargs:
            func(value, *args)
        elif not args:
            func(value, **kwargs)
        else:
            func(value, *args, **kwargs)

    def _set_by_attr(self, attr_name, value, args, kwargs):
        """
        Set attribute or call the method with the value as argument.

        Parameters
        ----------
        attr_name : str
            Attribute or method name as string.
        value : Any
            Value to which the attribute should be set.
        args : list or None
            Optional arguments to the setter function.
        kwargs : dict or None
            Optional keyword arguments to the setter function.
        """
        attr = getattr(self, attr_name)
        if callable(attr):  # attr is method
            self._set_by_func(attr, value, args, kwargs)
        else:  # attr_name corresponds to an attribute
            setattr(self, attr_name, value)

    def _set_by_list(self, setter, value, args, kwargs):
        """
        Set some device property.

        The device property can be a callable method or an
        attribute. The callable method can receive optional
        additional arguments and keyword arguments which will be
        preferentially taken from the `args`/`kwargs` arguments.
        If those are not given the third and fourth entry of the
        setter list are used instead.

        Parameters
        ----------
        setter : list
            List of device name, property name/method,
            optional arguments, kwargs.
        value : Any
            Value to which the device property should be set.
        args : list or None
            Optional arguments to the setter function.
        kwargs : dict or None
            Optional keyword arguments to the setter function.
        """
        dev = self.devs[setter[0]]
        # Use attrgetter to support nested properties
        attr = attrgetter(setter[1])(dev)
        if callable(attr):  # callable device method
            if len(setter) == 3:  # optional arguments
                self._set_by_func(attr, value, args or setter[2], kwargs)
            elif len(setter) == 4:  # optional arguments and kwargs
                self._set_by_func(attr, value, args or setter[2], kwargs or setter[3])
            else:
                self._set_by_func(attr, value, args, kwargs)
        else:
            # Direct setattr() cannot handle dotted property paths - need to traverse chain
            *parent_attrs, final_attr = setter[1].split(".")
            parent = dev
            for attr in parent_attrs:
                parent = getattr(parent, attr)
            setattr(parent, final_attr, value)

    def trigger_value(self, i: str | int) -> None:
        """
        Trigger devices specified in column i if trigger function is provided.

        Parameters
        ----------
        i : int or str
            Index or name of parameter that is supposed to be triggered.
        """
        if isinstance(i, str) and i in self.columns:
            idx = self.columns.index(i)
        elif isinstance(i, int) and i < len(self.columns):
            idx = i
        else:
            raise ValueError(f"Invalid index or name: {i}")
        trigger = self.parameters[idx].trigger
        args = self.parameters[idx].trigger_args
        kwargs = self.parameters[idx].trigger_kwargs
        if trigger is not None:
            try:
                # trigger function has been provided
                if callable(trigger) is True:
                    self._call_func(trigger, args, kwargs)
                elif isinstance(trigger, str):
                    self._call_attr(trigger, args, kwargs, needs_callable=True)
                else:
                    self._call_by_list(trigger, args, kwargs, needs_callable=True)
            except Exception:
                self._inform_exception(i, trigger, "triggering")
                raise
            self._needs_trigger[idx] = False

    def _call_func(self, func, args, kwargs):
        """
        Call a function with optional arguments/kwargs.

        The function call includes arguments and kwarguments
        only when they are not None.

        Parameters
        ----------
        func : callable
            Function to call.
        args : tuple or None
            Optional positional arguments.
        kwargs : dict or None
            Optional keyword arguments.

        Returns
        -------
        Any
            The return value of the called function.
        """
        if not args and not kwargs:
            return func()
        elif not kwargs:
            return func(*args)
        elif not args:
            return func(**kwargs)
        else:
            return func(*args, **kwargs)

    def _call_attr(self, attr_name, args, kwargs, needs_callable=False):
        """
        Call some method which is specified by its attribute name.

        The attribute name correspond to a callable method,
        otherwise no action will be taken. An exception will be
        raised if no callable method can be found and
        needs_callable is True.

        Parameters
        ----------
        attr_name : str
            Attribute name of a method.
        args : list or None
            Optional arguments to the callable method.
        kwargs : dict or None
            Optional keyword arguments to the callable method.
        needs_callable : bool, optional
            If True an exception will be raised if no
            callable method is found.

        Returns
        -------
        Any
            The return value of the called method or the
            attribute value.

        Raises
        ------
        AttributeError
            If needs_callable is True and the attribute is not callable.
        """
        attr = getattr(self, attr_name)
        if callable(attr):
            ret = self._call_func(attr, args, kwargs)
        elif needs_callable:
            raise AttributeError(f"Attribute {attr_name} not callable")
        else:
            ret = attr
        return ret

    def _call_by_list(self, listdef, args, kwargs, needs_callable=False):
        """
        Call some device property.

        The device property must be a callable method, otherwise
        no action will be taken. An exception will be raised if
        no callable method can be found and needs_callable is
        True.

        Parameters
        ----------
        listdef : list
            List of device name, property name/method,
            optional arguments, kwargs.
        args : list or None
            Optional arguments to the device method.
        kwargs : dict or None
            Optional keyword arguments to the device method.
        needs_callable : bool, optional
            If True an exception will be raised if no
            callable method is found.

        Returns
        -------
        Any
            The return value of the called method or the
            attribute value.

        Raises
        ------
        AttributeError
            If needs_callable is True and the attribute is not callable.
        """
        dev = self.devs[listdef[0]]
        # Use attrgetter to support nested properties
        attr = attrgetter(listdef[1])(dev)
        if callable(attr):
            if len(listdef) == 3:  # optional arguments
                ret = self._call_func(attr, args or listdef[2], kwargs)
            elif len(listdef) == 4:  # optional arguments and kwargs
                ret = self._call_func(attr, args or listdef[2], kwargs or listdef[3])
            else:
                ret = self._call_func(attr, args, kwargs)
        elif needs_callable:
            raise AttributeError("Function is not callable")
        else:
            ret = attr
        return ret

    def trigger(self) -> None:
        """Trigger measurements of all parameters in the system."""
        for i in range(len(self.columns)):
            self.trigger_value(i)

    def _read_with_getter(self, i: str | int, idx: int) -> Any:
        """Read one parameter through its getter, triggering first if needed."""
        parameter = self.parameters[idx]
        if parameter.trigger is not None and self._needs_trigger[idx]:
            # the read must not miss its trigger: fire it first
            self.trigger_value(idx)
        try:
            if callable(parameter.getter):
                value = self._call_func(
                    parameter.getter, parameter.getter_args, parameter.getter_kwargs
                )
            elif isinstance(parameter.getter, str):
                value = self._call_attr(
                    parameter.getter, parameter.getter_args, parameter.getter_kwargs
                )
            else:
                value = self._call_by_list(
                    parameter.getter, parameter.getter_args, parameter.getter_kwargs
                )
        except Exception:
            self._inform_exception(i, parameter.getter, "reading")
            raise
        # the read consumed the triggered result: the next read
        # must trigger again
        if parameter.trigger is not None:
            self._needs_trigger[idx] = True
        return value

    def read_value(self, i: str | int) -> Any:
        """
        Fetch readout value of parameter using the getter.

        Takes the column name or index and reads the
        corresponding parameter as defined by the getter of the
        parameter. If the getter is None, returns nan. If the
        parameter declares a trigger and no trigger has run since
        the last set or read of the parameter, the trigger is
        executed before the getter.

        Parameters
        ----------
        i : int or str
            Index or name of parameter that is supposed to be triggered.

        Returns
        -------
        readout : Any
            The readout from the device/parameter getter. If
            getter is None, returns "nan" or a list of "nan"
            values.
        """
        if isinstance(i, str) and i in self.columns:
            idx = self.columns.index(i)
        elif isinstance(i, int) and i < len(self.columns):
            idx = i
        else:
            raise ValueError(f"Invalid index or name: {i}")
        getter = self.parameters[idx].getter
        if getter is not None:
            return self._read_with_getter(i, idx)
        # if get func is None, return "nan" or list of "nan"
        if isinstance(self.parameters[idx].name, (list, tuple)):
            return ["nan"] * len(self.parameters[idx].name)
        return "nan"

    def set(self, *args, **kwargs) -> None:
        """
        Handle device opening/initialization.

        For the device declaration format refer to `Device`.

        Parameters
        ----------
        *args : tuple
            Arguments that can be used here, currently not used.
        **kwargs : dict
            Keyword arguments that can be used here, currently not used.
        """
        for key, dev in self.devs.items():
            if isinstance(dev, list) is True:
                try:
                    self.devs[key] = self._build_device(key, dev)
                except Exception:
                    # print device identifier upon any exception
                    print(f"Exception occured when initializing device {key}")  # noqa: T201
                    raise
        self.opened = True

    def _build_device(self, key: str, entry: list[Any]) -> Any:
        """Resolve one declaration entry and construct its driver."""
        cls = entry[0]
        devargs = self._resolve_device_args(key, entry[1] if len(entry) > 1 else ())
        devkwargs = self._resolve_device_kwargs(key, entry[2] if len(entry) > 2 else {})
        devargs, devkwargs = self._share_connection(devargs, devkwargs)
        return cls(*devargs, **devkwargs)

    def _share_connection(self, devargs: Any, devkwargs: Any) -> tuple[Any, Any]:
        """Replace shared-bus arguments with an earlier device's handles."""
        if not (len(devargs) > 1 and isinstance(devargs[0], str) and "sharedwith" in devargs[0]):
            return devargs, devkwargs
        devargs = list(devargs)
        otherdev = devargs[0].split("::")[1]
        devargs[0] = self.devs[otherdev].connection
        if "sharedlock" not in devkwargs:
            devkwargs["sharedlock"] = self.devs[otherdev].sharedlock
        return devargs, devkwargs

    def _register_declared_devices(self) -> None:
        """Seed the device dictionaries from class-level declarations."""
        for device in type(self)._declared_devices:
            if device.name is None:
                continue
            entry = [
                device.device_class,
                () if device.args is None else device.args,
                {} if device.kwargs is None else device.kwargs,
            ]
            self.devs[device.name] = entry
            self._devs_init[device.name] = entry
            self._device_descriptors[device.name] = device
            if device.config_params is not None:
                self.system_config_params[device.name] = device.config_params

    def _resolve_device_reference(self, key: str, value: Any) -> Any:
        """Resolve one declarative reference for a device constructor."""
        if isinstance(value, ConfigRef):
            try:
                return getattr(self.config, value.key)
            except AttributeError as error:
                raise ValueError(
                    f"Device '{key}' references missing configuration key {value.key!r}"
                ) from error
        if isinstance(value, DeviceRef):
            if value.device_name not in self.devs:
                raise ValueError(
                    f"Device '{key}' references device {value.device_name!r}, which "
                    "is not declared; declare it before this device"
                )
            handle = self.devs[value.device_name]
            if type(handle) is list:
                raise ValueError(
                    f"Device '{key}' references device {value.device_name!r}, which "
                    "is not initialized yet; declare it before this device"
                )
            try:
                return getattr(handle, value.attr)
            except AttributeError as error:
                raise ValueError(
                    f"Device '{key}' references missing attribute {value.attr!r} on "
                    f"device {value.device_name!r}"
                ) from error
        return value

    def _resolve_device_args(self, key: str, args: Any) -> Any:
        """Resolve a stored device-argument record before construction."""
        if callable(args):
            resolved = args(self)
            if not isinstance(resolved, (tuple, list)):
                raise TypeError(
                    f"args callable for device '{key}' must return a tuple or list, "
                    f"got {type(resolved).__name__}"
                )
            return resolved
        if isinstance(args, tuple):
            return tuple(self._resolve_device_reference(key, value) for value in args)
        if isinstance(args, list):
            return [self._resolve_device_reference(key, value) for value in args]
        return args

    def _resolve_device_kwargs(self, key: str, kwargs: Any) -> Any:
        """Resolve a stored device-keyword record before construction."""
        if callable(kwargs):
            resolved = kwargs(self)
            if not isinstance(resolved, dict):
                raise TypeError(
                    f"kwargs callable for device '{key}' must return a dict, "
                    f"got {type(resolved).__name__}"
                )
            return resolved
        return {name: self._resolve_device_reference(key, value) for name, value in kwargs.items()}

    def query(self) -> dict[str, dict[str, Any]]:
        """
        Query all devices to read their configuration state.

        The system needs to be set before this function is called.

        Parameters provided in system or device need to be one of:
        * An attribute or method name (if callable without arguments) of
          the device object
        * A query string for the device
        * A list of the following scheme [method_name : str,
          args : tuple, kwargs : dict]

        Refer also to matr1x.devices.visadevice for further information.

        Returns
        -------
        retquery : dict
            Dictionary with dictionaries containing the
            configuration of each device.
        """
        if self.opened is False:
            raise ValueError("System must be set before query can be called")
        retquery: dict[str, dict[str, Any]] = {}
        # iterate over devices to get their config
        for key, dev in self.devs.items():
            # get device
            try:
                if key in self.system_config_params and hasattr(dev, "config_params"):
                    # device config_params are specified in system and device
                    retquery[key] = System._device_query(
                        dev, {**self.system_config_params[key], **dev.config_params}
                    )
                elif key in self.system_config_params:
                    # device config query is specified in system
                    retquery[key] = System._device_query(dev, self.system_config_params[key])
                elif hasattr(dev, "config_params"):
                    # device has config query specified, should return dictionary
                    retquery[key] = System._device_query(dev, dev.config_params)
                else:
                    # no query details available
                    retquery[key] = {}
            except Exception as error:
                print(f"system: error: could not access '{key}': {dev} {error}")  # noqa: T201
                raise
        # iterate over remaining keys in system_config_params
        for key in self.system_config_params.keys() - self.devs.keys():
            obj = self.system_config_params[key]
            if callable(obj):
                retquery[key] = obj()
            else:
                retquery[key] = obj

        # Add all system-wide configuration options from self.config organized by system name
        if self.config:
            retquery["system_config"] = {}
            if hasattr(self.config, "model_dump"):
                config_dict = self.config.model_dump(
                    by_alias=True, exclude=set(self._sensitive_keys)
                )
            else:
                config_dict = self.config
            for key, value in config_dict.items():
                if key.startswith("_"):
                    continue
                retquery["system_config"][key] = value

        return retquery

    def reset(self, *args, **kwargs) -> None:
        """
        General reset function for deinitialization of system.

        Clears the read buffer of the instrument. The device
        will be left open and initialized unless the system is
        closed or deleted.

        Parameters
        ----------
        *args : tuple
            Arguments that can be used here, currently not used.
        **kwargs : dict
            Keyword arguments that can be used here, currently not used.
        """
        for dev in self.devs.values():
            if hasattr(dev, "adapter"):  # pymeasure device
                try:
                    dev.adapter.flush_read_buffer()
                except Exception:
                    logger.debug("Could not flush device read buffer during reset", exc_info=True)
            elif hasattr(dev, "read_very_eager"):  # VisaDevice
                # read all bytes available and ignore them
                dev.read_very_eager()
        self.opened = False

    def close(self) -> None:
        """
        Close device connections and restore the virgin system.

        Errors closing individual devices are logged and do not prevent
        the remaining devices from being closed. After this function is
        called, the System can be reinitialized by calling System.set().
        """
        from pymeasure.instruments import Instrument

        for name, dev in self.devs.items():
            if hasattr(dev, "close") and callable(
                dev.close
            ):  # VisaDevice and other custom devices
                try:
                    dev.close()
                except Exception:
                    logger.exception("Could not close device '%s'", name)
            if isinstance(dev, Instrument):  # pymeasure Instrument
                try:
                    dev.adapter.close()
                except Exception:
                    logger.exception("Could not close adapter of device '%s'", name)
        # reset devs dictionary to allow reopening
        self.devs.update(self._devs_init)

    @cached_property
    def methods_and_variables(self) -> tuple[list[SystemMethod], list[SystemVariable]]:
        """Find additional system methods and variables."""
        methods: list[SystemMethod] = []
        variables: list[SystemVariable] = []
        cls_name = (
            type(self).family_class().__name__
            if isinstance(self, StatefulSystem)
            else self.__class__.__name__
        )
        declared_members = self._declared_member_names()
        base_attrs = set(dir(System()))
        if self.stateful:
            base_attrs.update(dir(StatefulSystem))
        for key in dir(self):
            if key in base_attrs or key.startswith("_") or key in declared_members:
                continue
            method, variable = self._member_information(key, cls_name)
            if method is not None:
                methods.append(method)
            elif variable is not None:
                variables.append(variable)
        return methods, variables

    def _declared_member_names(self) -> builtins.set[str]:
        """Return declared names excluded from methods/variables discovery."""
        names = {
            parameter.attr_name for parameter in self.parameters if parameter.attr_name is not None
        }
        names.update(
            handler
            for parameter in self.parameters
            for handler in (parameter.setter, parameter.getter)
            if isinstance(handler, str)
        )
        names.update(
            device.attr_name for device in type(self)._declared_devices if device.attr_name
        )
        return names

    def _member_information(
        self, key: str, prefix: str
    ) -> tuple[SystemMethod | None, SystemVariable | None]:
        """Build method or variable metadata for one public member."""
        attribute = getattr(self, key)
        if not callable(attribute):
            signature = type(attribute).__name__
            return None, SystemVariable(
                name=key,
                prefix=prefix,
                signature=None if signature == "NoneType" else signature,
            )
        try:
            signature = str(self._buildins_signature(getattr(type(self), key)))
        except (TypeError, ValueError):
            signature = None
        return (
            SystemMethod(
                name=key,
                prefix=prefix,
                signature=signature,
                docstring=attribute.__doc__.strip() if attribute.__doc__ else None,
                callable=attribute,
            ),
            None,
        )

    def _buildins_signature(self, function: Callable) -> inspect.Signature:
        """Return signature of the function with only built-ins."""
        signature = inspect.signature(function)
        new_params = []
        for param in signature.parameters.values():
            annotation = param.annotation
            if annotation not in ALLOWED_SIGNATURE_TYPES:
                annotation = inspect.Parameter.empty
            new_params.append(param.replace(annotation=annotation))
        return_annotation = signature.return_annotation
        if return_annotation not in ALLOWED_SIGNATURE_TYPES:
            return_annotation = inspect.Signature.empty
        return signature.replace(parameters=new_params, return_annotation=return_annotation)

    def _add_attributes_to_dict(
        self, info_dict: dict[str, Any], prefix: str | None = None
    ) -> None:
        """
        Add methods and variables from this system to a dictionary.

        Parameters
        ----------
        info_dict : dict
            Dictionary to add the methods/variables information to

        Returns
        -------
        None
            Updates the info_dict in place
        """
        methods, variables = self.methods_and_variables
        cls_name = prefix or self.__class__.__name__
        for items, category in ((methods, "methods"), (variables, "variables")):
            target = info_dict[category]
            for item in items:
                target_key = (
                    f"{cls_name}.{item.name}"
                    if prefix is not None and self.stateful
                    else item.name
                )
                if target_key in target:
                    info_dict["warnings"].append(
                        (
                            (
                                f"'{item.name}' from '{cls_name}' would shadow a pre-existing "
                                "entry and will not accesible via 'system'."
                            ),
                            logging.WARNING,
                        )
                    )
                else:
                    entry = item.model_dump(exclude={"callable"})
                    entry["prefix"] = cls_name
                    target[target_key] = entry

    def grab_information(self) -> dict[str, Any]:
        """
        Obtain meta information from the system.

        Returns
        -------
        system_descriptor : dict
            Returns a dictionary with the list of devices and parameters
            available in the system (name + index) as well as
            custom-defined system methods and variables (if any).
        """
        # generate dictionary from devices, parameters, methods and config
        info = {
            "devices": {},
            "parameters": {},
            "methods": {},
            "variables": {},
            "config": {},
            "warnings": self.warnings,
        }

        self._add_devices_to_information(info)
        self._add_parameters_to_information(info)

        # Add custom methods and variables (skipped by wrapper systems
        # such as MergedSystem)
        if not self._exclude_custom_information:
            self._add_attributes_to_dict(info)

        self._add_config_to_information(info)

        # Note: sensitive_config is intentionally NOT included in the query results
        # to prevent sensitive information from being stored in file headers

        return info

    def _add_devices_to_information(self, info: dict[str, Any]) -> None:
        """Serialize declared devices into system information."""
        for name, entry in self._devs_init.items():
            owner = self._device_owner(name)
            descriptor = owner._device_descriptors.get(name)
            device_class = descriptor.device_class if descriptor is not None else entry[0]
            driver_module, driver_name = _driver_binding(device_class, type(owner).__module__)
            annotation = (
                _declared_device_annotation(type(owner), descriptor)
                if descriptor is not None
                else "Any"
            )
            info["devices"][name] = {
                "name": name,
                "description": _render_device_description(device_class, entry),
                "attr_name": descriptor.attr_name if descriptor is not None else None,
                "accessor": owner.accessor_name,
                "annotation": annotation,
                "driver_module": driver_module,
                "driver_name": driver_name,
            }

    def _device_owner(self, name: str) -> System:
        """Return the system whose declarations own one device."""
        return self

    def _parameter_accessor(self, index: int) -> str | None:
        """Return the stub class that owns one parameter."""
        return self.accessor_name

    def _add_parameters_to_information(self, info: dict[str, Any]) -> None:
        """Serialize parameters into system information."""
        for index, parameter in enumerate(self.parameters):
            name = (
                ", ".join(parameter.name) if isinstance(parameter.name, list) else parameter.name
            )
            unit = (
                ", ".join(parameter.unit) if isinstance(parameter.unit, list) else parameter.unit
            )
            info["parameters"][f"param_{index}"] = {
                "name": name,
                "unit": unit,
                "index": index,
                "settable": parameter.settable,
                "accessor": self._parameter_accessor(index),
                "attr_name": parameter.attr_name,
                "annotation": parameter.annotation,
            }

    def _add_config_to_information(self, info: dict[str, Any]) -> None:
        """Serialize non-sensitive configuration into system information."""
        if not self.config:
            return
        name = self.config_section or getattr(self, "__name__", self.__class__.__name__)
        if hasattr(self.config, "model_dump"):
            info["config"][name] = {
                "value": self.config.model_dump(by_alias=True, exclude=set(self._sensitive_keys)),
                "schema": self.config.__class__.model_json_schema(),
            }
            return
        info["config"][name] = self.config

    def init_datafile(self, inputfile: str) -> tuple[str, Path]:
        """
        Prepare the header of a matrix file for the matrix program.

        Inserts all relevant information including the setstr
        into the header of a matrix file. If the file already
        exists, no second header will be added. The header will
        also include information queried from the devices.

        Parameters
        ----------
        inputfile : str
            Filename of the inputfile to be placed in the header.

        Returns
        -------
        str
            An optional message to be printed.
        Path
            The filename that will be used for the output.
        """
        if not isinstance(self.filename, Path):
            raise TypeError("filename must be initialized as Path object")
        if self.filename.exists():
            self._datafile_initialized = True
            if self._file_mode == "a":
                # in case append is true, do not create a new header
                return ("Appending to datafile", self.filename)
            return ("File already exists, not adding header", self.filename)
        # query info from the devices
        self.query_dict = self.query()
        # prepare file definitions (column header and units)
        flatten_lists = (tuple, list)
        telemetry = [
            list(flatten(self.columns, types=flatten_lists)),
            list(flatten(self.units, types=flatten_lists)),
        ]
        # prepare datafile
        if self.hdf5 is True:
            import h5py

            from matr1x.core.hdf5 import init_hdf5_skel, save_dict_to_hdf5

            telemetry.append(list(flatten(self.dtypes, types=flatten_lists)))
            telemetry.append(list(flatten(self.chunks, types=(list,))))
            with h5py.File(self.filename, "w", libver="latest") as data_file:
                data_file.swmr_mode = True
                assert data_file.swmr_mode
                data_file.attrs["input filename"] = inputfile
                data_file.attrs["system filename"] = self.__name__
                # store query dict in hierachical data structure
                save_dict_to_hdf5(self.query_dict, data_file, "system query")

                for dckey, dcvalue in self.dcdata.items():
                    if dckey not in VALID_META_KEYS:
                        # values that are not in the dc specifications are
                        # just added as attribute
                        data_file.attrs[f"{dckey}"] = dcvalue
                    else:
                        data_file.attrs[f"dcterms:{dckey}"] = dcvalue

                init_hdf5_skel(data_file, *telemetry)
        else:
            # the next line could have a real bug?!
            telemetry += [default_separator]  # ty: ignore[unsupported-operator]
            with Path(self.filename).open("w", encoding="utf-8") as data_file:
                for dckey, dcvalue in self.dcdata.items():
                    if dckey not in VALID_META_KEYS:
                        # values that are not in the dc specifications are
                        # just added as attribute
                        if dcvalue is not None:
                            dcentry = dcvalue.replace("\n", "\n## ")
                        dcentry = dcentry.replace('"', '"')
                        data_file.write(f'# {dckey} : "{dcentry}"\n')
                    else:
                        dcentry = dcvalue.replace("\n", "\n## ")
                        dcentry = dcentry.replace('"', '"')
                        data_file.write(f'# dcterms:{dckey} : "{dcentry}"\n')
                data_file.write(f'# input filename : "{inputfile}"\n')
                data_file.write("# system filename : ")
                data_file.write('"' + self.__name__ + '"\n')
                data_file.write("# system query : \n")
                data_file.write(construct_query_string(self.query_dict))

                init_ascii_header(data_file, *telemetry)
        self._datafile_initialized = True
        return ("Creating new datafile", self.filename)

    @staticmethod
    def _save_hdf5_value(dataset: Any, value: Any) -> Any:
        """Append a value to an HDF5 dataset and return its display value."""
        chunk_size = dataset.chunks[0]
        dataset.resize(dataset.shape[0] + chunk_size, axis=0)
        dataset[-chunk_size:] = value
        if chunk_size > 1 or len(dataset.chunks) > 1:
            return f"[{next(flatten(value))}, ...]"
        return value

    def _take_hdf5_measurement_point(self, datafilename: Path) -> list[Any]:
        """Read and append one measurement point to an HDF5 data file."""
        import h5py

        values: list[Any] = []
        for i, col in enumerate(self.columns):
            value = self.read_value(i)
            with h5py.File(datafilename, "a", libver="latest") as datafile:
                datafile.swmr_mode = True
                assert datafile.swmr_mode
                if isinstance(col, (list, tuple)):
                    for j, column in enumerate(col):
                        values.append(self._save_hdf5_value(datafile["data/" + column], value[j]))
                else:
                    values.append(self._save_hdf5_value(datafile["data/" + col], value))

        return values

    def _take_ascii_measurement_point(self, datafilename: Path) -> list[Any]:
        """Read and append one measurement point to an ASCII data file."""
        values: list[Any] = []
        for i, _ in enumerate(self.columns):
            value = self.read_value(i)
            if isinstance(value, Iterable) and not isinstance(value, (str, bytes, Mapping)):
                # Expand multi-value readouts into their output columns.
                values.extend(value)
            else:
                values.append(value)

        with datafilename.open("a", encoding="utf-8") as datafile:
            datafile.write(default_separator.join(str(value) for value in values))
            datafile.write("\n")

        return values

    def take_measurement_point(self, datafilename: Path | None = None) -> list[Any]:
        """Take one reading from all devices and save it to the datafile."""
        dfilename = datafilename or self.filename
        if not isinstance(dfilename, Path):
            raise TypeError("datafilename must be specified or initialized")
        if self.hdf5:
            return self._take_hdf5_measurement_point(dfilename)

        return self._take_ascii_measurement_point(dfilename)

    def add_comment(self, message: str) -> None:
        """
        Add comment to the datafile.

        Parameters
        ----------
        message : str
            Comment string to be added to the datafile.
        """
        dfilename = self.filename
        if not isinstance(dfilename, Path) or not self._datafile_initialized:
            self.report(
                Message(
                    f"No datafile initialized. Comment '{message}' not added to the datafile.",
                    to_comment=False,
                    to_logfile=True,
                )
            )
            return

        timestamp = time.strftime(f"{core_config.datetimefmt}", time.localtime())
        if self.hdf5 is True:
            import h5py

            with h5py.File(dfilename, "a", libver="latest") as datafile:
                datafile.swmr_mode = True
                assert datafile.swmr_mode
                comments = datafile["comments"]
                # Resize the dataset to accommodate the new comment string
                current_size = comments.shape[0]
                comments.resize((current_size + 1,))
                comments[current_size] = (message, timestamp)
        else:
            with Path(dfilename).open("a", encoding="utf-8") as datafile:
                # write comment to file
                datafile.write(f"# comment ({timestamp}): ")
                # add continuation line markers
                comment = "\n## ".join(message.splitlines())
                datafile.write(f"{comment}\n")

    def _write_status(self, status: str) -> None:
        """
        Write measurement status to the data file.

        Parameters
        ----------
        status : str
            The status message to be written.
        """
        dfilename = self.filename

        if dfilename is None or not self._datafile_initialized:
            # if not valid datafile was initialized do nothing.
            return

        if self.hdf5 is True:
            import h5py

            with h5py.File(dfilename, "a", libver="latest") as datafile:
                datafile.swmr_mode = True
                assert datafile.swmr_mode
                datafile.attrs["status"] = status
        else:
            with Path(dfilename).open("a", encoding="utf-8") as datafile:
                # write comment to file
                datafile.write(f"# status: {status}")


class StatefulSystem(System):
    """Base class for systems constructed in one predefined state.

    Declare `states` and `state_exclusion_groups` on a subclass, then
    derive one implementation class per state with the `state='...'`
    class keyword.
    """

    stateful: ClassVar[bool] = True
    _DEFAULT_STATE_GROUP: ClassVar[str] = "__default__"
    _state_name: ClassVar[str | None] = None
    _state_parent: ClassVar[type[StatefulSystem] | None] = None
    _state_classes: ClassVar[dict[str, type[StatefulSystem]]] = {}

    def __init_subclass__(cls, *, state: str | None = None, **kwargs: Any) -> None:
        """Register concrete state implementations with their family."""
        super().__init_subclass__(**kwargs)
        if state is None:
            cls._state_name = None
            cls._state_parent = None
            cls._state_classes = {}
            return
        if not isinstance(state, str):
            raise TypeError(f"State implementation must declare a string state, got {state!r}")
        family = next(
            (
                base
                for base in cls.__mro__[1:]
                if issubclass(base, StatefulSystem)
                and base is not StatefulSystem
                and base.__dict__.get("_state_name") is None
            ),
            None,
        )
        if family is None:
            raise TypeError(
                f"State implementation '{cls.__name__}' must subclass a stateful family"
            )
        states, _ = family.state_declaration()
        if state not in states:
            raise ValueError(
                f"State implementation '{cls.__name__}' declares unknown state {state!r}"
            )
        if state in family._state_classes:
            raise ValueError(f"Duplicate state implementation for {state!r}")
        cls._state_name = state
        cls._state_parent = family
        family._state_classes[state] = cls

    @classmethod
    def family_class(cls) -> type[StatefulSystem]:
        """Return the family class that owns this state implementation."""
        return cls._state_parent or cls

    @classmethod
    def validate_state_classes(cls) -> None:
        """Ensure every declared state has an implementation class."""
        if not cls._state_classes:
            return
        states, _ = cls.state_declaration()
        missing = [name for name in states if name not in cls._state_classes]
        if missing:
            names = ", ".join(missing)
            raise ValueError(
                f"Stateful system '{cls.family_class().__name__}' has no implementation "
                f"for states: {names}"
            )

    @classmethod
    def resolve_state_class(cls, state: str) -> type[StatefulSystem]:
        """Return the implementation class for one declared state."""
        states, _ = cls.state_declaration()
        if state not in states:
            choices = ", ".join(states)
            raise ValueError(
                f"Stateful system '{cls.family_class().__name__}' does not define state "
                f"{state!r}; expected one of: {choices}"
            )
        cls.validate_state_classes()
        return cls._state_classes.get(state, cls)

    def __new__(cls, state: str) -> Any:
        """Select the implementation class for the requested state."""
        if cls.__dict__.get("_state_name") is not None:
            return super().__new__(cls)
        return object.__new__(cls.resolve_state_class(state))

    @classmethod
    def state_declaration(cls) -> tuple[tuple[str, ...], dict[str, str]]:
        """Validate and return states with a complete exclusion-group mapping."""
        states = cls.states
        if not isinstance(states, tuple) or not states:
            raise ValueError("'states' must be a non-empty tuple")
        if any(not isinstance(state, str) or not state.isidentifier() for state in states):
            raise ValueError("every state must be a valid Python identifier")
        if len(set(states)) != len(states):
            raise ValueError("states must be unique")

        declared_groups = cls.state_exclusion_groups
        if not isinstance(declared_groups, Mapping):
            raise TypeError("'state_exclusion_groups' must be a dictionary-like Mapping")
        unknown_states = set(declared_groups) - set(states)
        if unknown_states:
            unknown = ", ".join(sorted(unknown_states))
            raise ValueError(f"exclusion groups contain unknown states: {unknown}")
        if any(not isinstance(group, str) or not group for group in declared_groups.values()):
            raise ValueError("exclusion-group names must be non-empty strings")

        groups = {state: declared_groups.get(state, cls._DEFAULT_STATE_GROUP) for state in states}
        return states, groups

    def __init__(self, state: str):
        """Initialize a stateful system with its permanent state."""
        states, _ = self.state_declaration()
        if state not in states:
            choices = ", ".join(states)
            raise ValueError(
                f"Stateful system '{self.__class__.__name__}' does not define state "
                f"{state!r}; expected one of: {choices}"
            )
        state_name = type(self).__dict__.get("_state_name")
        if state_name is not None and state_name != state:
            raise ValueError(
                f"State implementation '{type(self).__name__}' does not match state {state!r}"
            )
        super().__init__()
        self._state = state

    def load_config(
        self,
        model_class: type[BaseModel],
        section: str,
        sensitive_keys: list[str] | None = None,
    ) -> None:
        """Load the configuration subsection selected by this system's state."""
        assert self.state is not None
        self._load_config_section(
            model_class,
            f"{section}.{self.state}",
            sensitive_keys,
        )
