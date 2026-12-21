"""PLC scalar type classification and safe Home Assistant number limits."""

import logging
import re
import struct
from dataclasses import dataclass
from itertools import product
from sys import float_info
from typing import Any, Iterable


_DATA_TYPE_HEADER = struct.Struct("<8I5H")
_ARRAY_DIMENSION = struct.Struct("<iI")
_ARRAY_TYPE = re.compile(r"^ARRAY\s*\[([^\]]+)\]\s*OF\s*(.+)$", re.IGNORECASE)
_ARRAY_BOUND = re.compile(r"^\s*(-?\d+)\s*\.\.\s*(-?\d+)\s*$")
_MAX_TYPE_DEPTH = 64
_MAX_DATA_TYPE_UPLOAD_SIZE = 16 * 1024 * 1024
_UNSUPPORTED_MEMBER_FLAGS = 0x00000004 | 0x00000040 | 0x00020000
MAX_EXPANDED_SYMBOLS = 4096
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AdsArrayDimension:
    """One PLC array dimension, including its lower bound and element count."""

    lower_bound: int
    elements: int


@dataclass(frozen=True)
class AdsDataType:
    """A PLC type or a member of a PLC structure."""

    name: str
    type_name: str
    size: int
    offset: int
    flags: int
    dimensions: tuple[AdsArrayDimension, ...]
    sub_items: tuple["AdsDataType", ...]


class SymbolExpansionLimitError(ValueError):
    """Raised when expanding a composite PLC symbol would create too many leaves."""


INTEGER_LIMITS: dict[str, tuple[int, int]] = {
    "BYTE": (0, 255),
    "SINT": (-128, 127),
    "USINT": (0, 255),
    "WORD": (0, 65535),
    "INT": (-32768, 32767),
    "UINT": (0, 65535),
    "DWORD": (0, 4294967295),
    "DINT": (-2147483648, 2147483647),
    "UDINT": (0, 4294967295),
    "LWORD": (0, 9007199254740991),
    "LINT": (-9007199254740991, 9007199254740991),
    "ULINT": (0, 9007199254740991),
}
FLOAT_LIMITS: dict[str, tuple[float, float, float]] = {
    "REAL": (-3.402823466e38, 3.402823466e38, 0.01),
    "LREAL": (-float_info.max, float_info.max, 0.001),
}
READABLE_SCALAR_TYPES = frozenset(
    {"BOOL", *INTEGER_LIMITS, *FLOAT_LIMITS, "STRING", "WSTRING"}
)


def normalize_plc_type(plc_type: str) -> str:
    """Strip a PLC namespace and normalize the type name."""
    return plc_type.rsplit(".", 1)[-1].upper()


def is_supported_scalar_type(plc_type: str) -> bool:
    """Return whether a PLC type can be exposed as a scalar entity."""
    type_name = normalize_plc_type(plc_type)
    return type_name in READABLE_SCALAR_TYPES or type_name.startswith(
        ("STRING(", "WSTRING(")
    )


def is_writable_type(plc_type: str) -> bool:
    """Return whether this scalar PLC type supports a writable entity."""
    type_name = normalize_plc_type(plc_type)
    return type_name == "BOOL" or type_name in INTEGER_LIMITS or type_name in FLOAT_LIMITS


def number_limits(plc_type: str) -> tuple[float, float, float] | None:
    """Return Home Assistant min, max and step for a numeric PLC type."""
    type_name = normalize_plc_type(plc_type)
    if type_name in INTEGER_LIMITS:
        minimum, maximum = INTEGER_LIMITS[type_name]
        return float(minimum), float(maximum), 1.0
    return FLOAT_LIMITS.get(type_name)


def parse_ads_data_types(data: bytes, type_count: int) -> tuple[AdsDataType, ...]:
    """Parse TwinCAT's ADS datatype upload table into nested type definitions."""
    if type_count < 0:
        raise ValueError("ADS datatype count cannot be negative")

    def parse_entry(
        offset: int, limit: int, depth: int
    ) -> tuple[AdsDataType, int]:
        if depth > _MAX_TYPE_DEPTH:
            raise ValueError("ADS datatype nesting exceeds the supported depth")
        if offset < 0 or limit - offset < _DATA_TYPE_HEADER.size:
            raise ValueError("Truncated ADS datatype entry header")

        (
            entry_length,
            _version,
            _hash_value,
            _type_hash_value,
            size,
            member_offset,
            _data_type,
            flags,
            name_length,
            type_length,
            comment_length,
            dimension_count,
            sub_item_count,
        ) = _DATA_TYPE_HEADER.unpack_from(data, offset)
        if entry_length < _DATA_TYPE_HEADER.size or entry_length > limit - offset:
            raise ValueError("Invalid ADS datatype entry length")
        entry_end = offset + entry_length
        cursor = offset + _DATA_TYPE_HEADER.size

        def read_string(length: int) -> str:
            nonlocal cursor
            string_end = cursor + length
            if string_end >= entry_end or data[string_end] != 0:
                raise ValueError("Invalid ADS datatype string")
            value = data[cursor:string_end].decode("cp1252")
            cursor = string_end + 1
            return value

        name = read_string(name_length)
        type_name = read_string(type_length)
        read_string(comment_length)

        dimension_bytes = dimension_count * _ARRAY_DIMENSION.size
        if dimension_bytes > entry_end - cursor:
            raise ValueError("ADS datatype array dimensions exceed the entry")
        dimensions = tuple(
            AdsArrayDimension(
                *_ARRAY_DIMENSION.unpack_from(
                    data, cursor + index * _ARRAY_DIMENSION.size
                )
            )
            for index in range(dimension_count)
        )
        if any(dimension.elements < 1 for dimension in dimensions):
            raise ValueError("ADS datatype array has an empty dimension")
        cursor += dimension_bytes

        sub_items = []
        for _ in range(sub_item_count):
            sub_item, sub_item_length = parse_entry(cursor, entry_end, depth + 1)
            sub_items.append(sub_item)
            cursor += sub_item_length

        return (
            AdsDataType(
                name=name,
                type_name=type_name,
                size=size,
                offset=member_offset,
                flags=flags,
                dimensions=dimensions,
                sub_items=tuple(sub_items),
            ),
            entry_length,
        )

    result = []
    cursor = 0
    for _ in range(type_count):
        entry, entry_length = parse_entry(cursor, len(data), 0)
        result.append(entry)
        cursor += entry_length
    return tuple(result)


def expand_supported_symbol(
    name: str,
    plc_type: str,
    data_types: tuple[AdsDataType, ...],
) -> list[tuple[str, str]]:
    """Expand a composite symbol into its supported scalar PLC paths."""
    if is_supported_scalar_type(plc_type):
        return [(name, plc_type)]

    types_by_name: dict[str, AdsDataType] = {}
    for data_type in data_types:
        types_by_name[data_type.name.casefold()] = data_type
        short_name = data_type.name.rsplit(".", 1)[-1].casefold()
        types_by_name.setdefault(short_name, data_type)

    result: list[tuple[str, str]] = []
    visited_nodes = 0

    def append_leaf(path: str, leaf_type: str) -> None:
        if len(result) >= MAX_EXPANDED_SYMBOLS:
            raise SymbolExpansionLimitError(
                f"Composite symbol {name} expands to more than "
                f"{MAX_EXPANDED_SYMBOLS} scalar symbols"
            )
        result.append((path, leaf_type))

    def expand(
        path: str,
        current_type: str,
        type_stack: frozenset[str],
        depth: int,
    ) -> None:
        nonlocal visited_nodes
        visited_nodes += 1
        if visited_nodes > MAX_EXPANDED_SYMBOLS * 4:
            raise SymbolExpansionLimitError(
                f"Composite symbol {name} requires expanding more than "
                f"{MAX_EXPANDED_SYMBOLS * 4} type nodes"
            )
        if is_supported_scalar_type(current_type):
            append_leaf(path, current_type)
            return
        if depth >= _MAX_TYPE_DEPTH:
            return

        array = _parse_array_type(current_type)
        if array is not None:
            dimensions, element_type = array
            expand_array(path, dimensions, element_type, type_stack, depth)
            return

        type_key = current_type.casefold()
        data_type = types_by_name.get(type_key)
        if data_type is None:
            data_type = types_by_name.get(current_type.rsplit(".", 1)[-1].casefold())
        if data_type is None or type_key in type_stack:
            return

        next_stack = type_stack | {type_key}
        if data_type.dimensions:
            expand_array(
                path,
                data_type.dimensions,
                data_type.type_name,
                next_stack,
                depth,
            )
        else:
            for member in data_type.sub_items:
                if (
                    member.name
                    and member.type_name
                    and (member.flags & _UNSUPPORTED_MEMBER_FLAGS) == 0
                ):
                    expand(
                        f"{path}.{member.name}",
                        member.type_name,
                        next_stack,
                        depth + 1,
                    )

    def expand_array(
        path: str,
        dimensions: tuple[AdsArrayDimension, ...],
        element_type: str,
        type_stack: frozenset[str],
        depth: int,
    ) -> None:
        index_ranges = (
            range(dimension.lower_bound, dimension.lower_bound + dimension.elements)
            for dimension in dimensions
        )
        for indexes in product(*index_ranges):
            index = ",".join(str(value) for value in indexes)
            expand(f"{path}[{index}]", element_type, type_stack, depth + 1)

    expand(name, plc_type, frozenset(), 0)
    return result


def expand_supported_symbols(
    symbols: Iterable[Any],
    data_types: tuple[AdsDataType, ...],
) -> list[tuple[str, str]]:
    """Return supported scalar symbols and scalar leaves of PLC composites."""
    result: dict[str, str] = {}
    for symbol in symbols:
        if not symbol.name:
            continue
        try:
            expanded = expand_supported_symbol(
                symbol.name, symbol.symbol_type, data_types
            )
        except SymbolExpansionLimitError as err:
            _LOGGER.warning("%s", err)
            continue
        result.update(expanded)

    if len(result) > MAX_EXPANDED_SYMBOLS:
        _LOGGER.warning(
            "PLC exposes %d supported symbols; Home Assistant may take longer "
            "to configure",
            len(result),
        )
    return list(result.items())


def get_supported_symbols(
    plc: Any,
    pyads: Any,
    symbols: Iterable[Any] | None = None,
) -> list[tuple[str, str]]:
    """Discover the same scalar symbols and composite leaves offered by HA."""
    if symbols is None:
        symbols = plc.get_all_symbols()
    try:
        data_types = _get_ads_data_types(plc, pyads)
    except pyads.ADSError as err:
        _LOGGER.warning(
            "Could not upload PLC datatype definitions; composite symbols "
            "will be skipped: %s",
            err,
        )
        data_types = ()
    return expand_supported_symbols(symbols, data_types)


def _get_ads_data_types(plc: Any, pyads: Any) -> tuple[AdsDataType, ...]:
    """Upload and parse PLC datatype definitions from the ADS target."""
    from pyads.constants import ADSIGRP_SYM_DT_UPLOAD, ADSIGRP_SYM_UPLOADINFO2

    info_type = pyads.PLCTYPE_BYTE * 24
    upload_info = bytes(
        plc.read(
            ADSIGRP_SYM_UPLOADINFO2,
            0,
            info_type,
            return_ctypes=True,
        )
    )
    if len(upload_info) != 24:
        raise ValueError("ADS datatype upload info must contain 24 bytes")

    _, _, type_count, type_size, _, _ = struct.unpack("<6I", upload_info)
    if type_count == 0 and type_size == 0:
        return ()
    if type_count == 0 or type_size == 0:
        raise ValueError("ADS datatype upload info has inconsistent count and size")
    if type_size > _MAX_DATA_TYPE_UPLOAD_SIZE:
        raise ValueError(f"ADS datatype table is too large ({type_size} bytes)")

    data_type_type = pyads.PLCTYPE_BYTE * type_size
    data_type_blob = bytes(
        plc.read(
            ADSIGRP_SYM_DT_UPLOAD,
            0,
            data_type_type,
            return_ctypes=True,
        )
    )
    return parse_ads_data_types(data_type_blob, type_count)


def _parse_array_type(
    plc_type: str,
) -> tuple[tuple[AdsArrayDimension, ...], str] | None:
    match = _ARRAY_TYPE.fullmatch(plc_type.strip())
    if match is None:
        return None

    dimensions = []
    for bound in match.group(1).split(","):
        bound_match = _ARRAY_BOUND.fullmatch(bound)
        if bound_match is None:
            return None
        lower_bound, upper_bound = map(int, bound_match.groups())
        if upper_bound < lower_bound:
            return None
        dimensions.append(
            AdsArrayDimension(lower_bound, upper_bound - lower_bound + 1)
        )
    return tuple(dimensions), match.group(2).strip()