import ctypes
import importlib.util
import struct
import sys
from types import ModuleType, SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "beckhoff_ads"
    / "plc_types.py"
)
MODULE_SPEC = importlib.util.spec_from_file_location("beckhoff_plc_types", MODULE_PATH)
plc_types = importlib.util.module_from_spec(MODULE_SPEC)
sys.modules[MODULE_SPEC.name] = plc_types
MODULE_SPEC.loader.exec_module(plc_types)


def _encode_type(
    name,
    type_name="",
    *,
    size=0,
    offset=0,
    dimensions=(),
    sub_items=(),
):
    name_bytes = name.encode("cp1252")
    type_bytes = type_name.encode("cp1252")
    comment_bytes = b""
    dimension_bytes = b"".join(
        struct.pack("<iI", lower_bound, elements)
        for lower_bound, elements in dimensions
    )
    body = (
        name_bytes
        + b"\0"
        + type_bytes
        + b"\0"
        + comment_bytes
        + b"\0"
        + dimension_bytes
        + b"".join(sub_items)
    )
    entry_length = 42 + len(body)
    header = struct.pack(
        "<8I5H",
        entry_length,
        1,
        0,
        0,
        size,
        offset,
        65,
        0,
        len(name_bytes),
        len(type_bytes),
        len(comment_bytes),
        len(dimensions),
        len(sub_items),
    )
    return header + body


class ParseAdsDataTypesTests(unittest.TestCase):
    def setUp(self):
        self.field_entries = (
            _encode_type("Strom", "REAL", size=4, offset=0),
            _encode_type("Spannung", "REAL", size=4, offset=4),
            _encode_type("WirkLeistung", "REAL", size=4, offset=8),
        )
        self.data_types = plc_types.parse_ads_data_types(
            _encode_type("stPower", size=12, sub_items=self.field_entries),
            1,
        )

    def test_expands_struct_into_supported_scalar_fields(self):
        fields = plc_types.expand_supported_symbol(
            "Anwesen.MesswerteEnergieImHaus",
            "stPower",
            self.data_types,
        )

        self.assertEqual(
            fields,
            [
                ("Anwesen.MesswerteEnergieImHaus.Strom", "REAL"),
                ("Anwesen.MesswerteEnergieImHaus.Spannung", "REAL"),
                ("Anwesen.MesswerteEnergieImHaus.WirkLeistung", "REAL"),
            ],
        )

    def test_expands_array_of_structs_with_plc_indices(self):
        fields = plc_types.expand_supported_symbol(
            "Anwesen.MesswerteEnergie",
            "ARRAY [0..3] OF stPower",
            self.data_types,
        )

        self.assertEqual(len(fields), 12)
        self.assertEqual(
            fields[:3],
            [
                ("Anwesen.MesswerteEnergie[0].Strom", "REAL"),
                ("Anwesen.MesswerteEnergie[0].Spannung", "REAL"),
                ("Anwesen.MesswerteEnergie[0].WirkLeistung", "REAL"),
            ],
        )
        self.assertEqual(
            fields[-1],
            ("Anwesen.MesswerteEnergie[3].WirkLeistung", "REAL"),
        )

    def test_expands_array_with_nonzero_lower_bound(self):
        fields = plc_types.expand_supported_symbol(
            "MAIN.aPower",
            "ARRAY [-1..1] OF stPower",
            self.data_types,
        )

        self.assertEqual(fields[0][0], "MAIN.aPower[-1].Strom")
        self.assertEqual(fields[-1][0], "MAIN.aPower[1].WirkLeistung")

    def test_expands_array_dimensions_from_ads_type_table(self):
        array_type = _encode_type(
            "aPowerType",
            "stPower",
            size=36,
            dimensions=((1, 3),),
        )
        data_types = plc_types.parse_ads_data_types(
            _encode_type("stPower", size=12, sub_items=self.field_entries) + array_type,
            2,
        )

        fields = plc_types.expand_supported_symbol(
            "MAIN.aPower",
            "aPowerType",
            data_types,
        )

        self.assertEqual(len(fields), 9)
        self.assertEqual(fields[0][0], "MAIN.aPower[1].Strom")
        self.assertEqual(fields[-1][0], "MAIN.aPower[3].WirkLeistung")

    def test_discovers_the_same_scalar_paths_from_ads_symbols(self):
        blob = _encode_type("stPower", size=12, sub_items=self.field_entries)
        upload_info = struct.pack("<6I", 1, 0, 1, len(blob), 0, 0)
        symbols = [
            SimpleNamespace(
                name="Anwesen.MesswerteEnergie",
                symbol_type="ARRAY [0..3] OF stPower",
            ),
            SimpleNamespace(
                name="Anwesen.MesswerteEnergieImHaus",
                symbol_type="stPower",
            ),
        ]

        class FakePLC:
            def get_all_symbols(self):
                return symbols

            def read(self, index_group, _index_offset, data_type, **_kwargs):
                data = {
                    0xF00F: upload_info,
                    0xF00E: blob,
                }[index_group]
                return data_type.from_buffer_copy(data)

        fake_pyads = SimpleNamespace(
            ADSError=type("ADSError", (Exception,), {}),
            PLCTYPE_BYTE=ctypes.c_ubyte,
        )
        fake_pyads_package = ModuleType("pyads")
        fake_pyads_package.__path__ = []
        fake_pyads_constants = ModuleType("pyads.constants")
        fake_pyads_constants.ADSIGRP_SYM_UPLOADINFO2 = 0xF00F
        fake_pyads_constants.ADSIGRP_SYM_DT_UPLOAD = 0xF00E

        with patch.dict(
            sys.modules,
            {
                "pyads": fake_pyads_package,
                "pyads.constants": fake_pyads_constants,
            },
        ):
            found = plc_types.get_supported_symbols(FakePLC(), fake_pyads)

        self.assertEqual(len(found), 15)
        self.assertEqual(
            found[:3],
            [
                ("Anwesen.MesswerteEnergie[0].Strom", "REAL"),
                ("Anwesen.MesswerteEnergie[0].Spannung", "REAL"),
                ("Anwesen.MesswerteEnergie[0].WirkLeistung", "REAL"),
            ],
        )
        self.assertEqual(
            found[-3:],
            [
                ("Anwesen.MesswerteEnergieImHaus.Strom", "REAL"),
                ("Anwesen.MesswerteEnergieImHaus.Spannung", "REAL"),
                ("Anwesen.MesswerteEnergieImHaus.WirkLeistung", "REAL"),
            ],
        )

    def test_rejects_truncated_datatype_entry(self):
        with self.assertRaisesRegex(ValueError, "header"):
            plc_types.parse_ads_data_types(b"\0" * 10, 1)


if __name__ == "__main__":
    unittest.main()
