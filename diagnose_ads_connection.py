"""Diagnose a Beckhoff ADS connection without Home Assistant."""

import argparse
import csv
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any


def _positive_int(value: str) -> int:
    """Parse a positive integer argument."""
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def main() -> int:
    """Run connection and optional PLC symbol diagnostics."""
    parser = argparse.ArgumentParser(
        description="Test a Beckhoff ADS connection independently of Home Assistant."
    )
    parser.add_argument("--host", required=True, help="PLC IP address or hostname")
    parser.add_argument("--ams-net-id", required=True, help="Target AMS Net ID")
    parser.add_argument(
        "--port",
        type=_positive_int,
        default=851,
        help="PLC runtime ADS port (default: 851; TwinCAT 2 often uses 801)",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_int,
        default=5000,
        help="ADS request timeout in milliseconds (default: 5000)",
    )
    parser.add_argument(
        "--symbols",
        action="store_true",
        help="also upload and list PLC symbols; does not read or write PLC values",
    )
    parser.add_argument(
        "--symbols-csv",
        type=Path,
        metavar="FILE",
        help="write all uploaded PLC symbols to this CSV file",
    )
    parser.add_argument(
        "--ha-symbols",
        action="store_true",
        help="list the supported scalar symbols offered by the HA config flow",
    )
    parser.add_argument(
        "--ha-symbols-csv",
        type=Path,
        metavar="FILE",
        help="write the supported scalar symbols offered by HA to this CSV file",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=25,
        help="maximum symbols to display with --symbols (default: 25)",
    )
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("--limit must not be negative")

    try:
        import pyads
    except ImportError:
        print(
            "pyads is not installed in this Python environment. "
            "Install it with: python -m pip install pyads",
            file=sys.stderr,
        )
        return 2

    print(
        f"Target: host={args.host}, AMS Net ID={args.ams_net_id}, "
        f"ADS port={args.port}"
    )

    try:
        with pyads.Connection(
            args.ams_net_id,
            args.port,
            ip_address=args.host,
        ) as plc:
            plc.set_timeout(args.timeout)
            print("Local ADS router opened.")
            try:
                client_address = plc.get_local_address()
            except Exception as err:
                print(f"Client AMS Net ID unavailable: {type(err).__name__}: {err}")
            else:
                if client_address is not None:
                    print(f"Client AMS Net ID: {client_address.netid}")

            try:
                device_name, version = plc.read_device_info()
                print(
                    f"Device: {device_name} "
                    f"(ADS {version.version}.{version.revision}, build {version.build})"
                )
            except Exception as err:
                print(
                    f"Device info request failed: {type(err).__name__}: {err}",
                    file=sys.stderr,
                )
                print(
                    "Stopped after the first ADS failure; the connection may "
                    "no longer be usable.",
                    file=sys.stderr,
                )
                _print_connection_hints(args.host)
                return 1

            try:
                ads_state, device_state = plc.read_state()
                print(f"ADS state: {ads_state}; device state: {device_state}")
            except Exception as err:
                print(
                    f"State request failed: {type(err).__name__}: {err}",
                    file=sys.stderr,
                )
                _print_connection_hints(args.host)
                return 1

            if (
                args.symbols
                or args.symbols_csv
                or args.ha_symbols
                or args.ha_symbols_csv
            ):
                try:
                    symbols = plc.get_all_symbols()
                    print(f"PLC symbols found: {len(symbols)}")
                    if args.symbols:
                        for symbol in symbols[: args.limit]:
                            details = f"{symbol.name} [{symbol.symbol_type}]"
                            if symbol.comment:
                                details += f" - {symbol.comment}"
                            print(f"  {details}")
                        if len(symbols) > args.limit:
                            print(f"  ... {len(symbols) - args.limit} more")
                    if args.symbols_csv:
                        _write_symbols_csv(args.symbols_csv, symbols)
                        print(f"Symbol CSV written: {args.symbols_csv}")
                    if args.ha_symbols or args.ha_symbols_csv:
                        symbol_helpers = _load_plc_type_helpers()
                        supported_symbols = symbol_helpers.get_supported_symbols(
                            plc, pyads, symbols
                        )
                        print(
                            "HA-supported scalar symbols found: "
                            f"{len(supported_symbols)}"
                        )
                        if args.ha_symbols:
                            for name, plc_type in supported_symbols[: args.limit]:
                                print(f"  {name} [{plc_type}]")
                            if len(supported_symbols) > args.limit:
                                print(
                                    f"  ... {len(supported_symbols) - args.limit} "
                                    "more"
                                )
                        if args.ha_symbols_csv:
                            _write_supported_symbols_csv(
                                args.ha_symbols_csv, supported_symbols
                            )
                            print(
                                "HA-supported symbol CSV written: "
                                f"{args.ha_symbols_csv}"
                            )
                except Exception as err:
                    print(
                        f"Symbol upload failed: {type(err).__name__}: {err}",
                        file=sys.stderr,
                    )
                    return 1

    except Exception as err:
        print(f"Connection setup failed: {type(err).__name__}: {err}", file=sys.stderr)
        print(
            "Check the target address, AMS Net ID, runtime ADS port, ADS route, "
            "and firewall settings.",
            file=sys.stderr,
        )
        return 1

    print("ADS diagnostic completed successfully.")
    return 0


def _write_symbols_csv(path: Path, symbols: list[Any]) -> None:
    """Write symbol metadata to a UTF-8 CSV that opens cleanly in Excel."""
    fieldnames = (
        "name",
        "symbol_type",
        "comment",
        "index_group",
        "index_offset",
    )
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for symbol in symbols:
            writer.writerow(
                {
                    "name": symbol.name,
                    "symbol_type": symbol.symbol_type,
                    "comment": symbol.comment,
                    "index_group": symbol.index_group,
                    "index_offset": symbol.index_offset,
                }
            )


def _write_supported_symbols_csv(
    path: Path, symbols: list[tuple[str, str]]
) -> None:
    """Write the same names and PLC types offered by the HA config flow."""
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=("name", "symbol_type"))
        writer.writeheader()
        writer.writerows(
            {"name": name, "symbol_type": plc_type}
            for name, plc_type in symbols
        )


def _load_plc_type_helpers() -> ModuleType:
    """Load shared PLC type logic without importing Home Assistant."""
    module_name = "_beckhoff_ads_plc_types"
    loaded_module = sys.modules.get(module_name)
    if loaded_module is not None:
        return loaded_module

    module_path = (
        Path(__file__).parent
        / "custom_components"
        / "beckhoff_ads"
        / "plc_types.py"
    )
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load shared PLC type helpers from {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _print_connection_hints(host: str) -> None:
    """Print likely causes for an unreachable ADS target."""
    print(
        f"Check that {host} accepts external ADS over TCP port 48898, "
        "that the target AMS Net ID maps to this host, and that an ADS route "
        "to the client exists on the target. The --port value (851 by default) "
        "is the PLC runtime ADS port, not the TCP port.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    raise SystemExit(main())