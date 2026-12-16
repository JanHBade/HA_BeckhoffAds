"""PLC scalar type classification and safe Home Assistant number limits."""

from sys import float_info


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