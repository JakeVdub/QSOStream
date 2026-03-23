import json
from pathlib import Path
import tempfile
import unittest

from qsostream.cli import _extract_entry_fields, _load_failure_entries, _rewrite_failure_log


class RetryFailureFileTests(unittest.TestCase):
    def test_load_and_rewrite_failure_log_compacts_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "failed_qsos.jsonl"
            lines = [
                json.dumps({"reason": "upload_error", "raw_adif": "<call:5>K1ABC<eor>", "fields": {"CALL": "K1ABC"}}),
                "{not-json",
                json.dumps({"reason": "validation_error", "raw_adif": "<call:5>K2XYZ<eor>", "fields": {"CALL": "K2XYZ"}}),
            ]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            loaded = _load_failure_entries(path)
            self.assertEqual(len(loaded), 3)
            self.assertEqual(loaded[1]["reason"], "malformed_failure_line")

            remaining = [loaded[2]]
            _rewrite_failure_log(path, remaining)

            reloaded = _load_failure_entries(path)
            self.assertEqual(len(reloaded), 1)
            self.assertEqual(reloaded[0]["fields"]["CALL"], "K2XYZ")

    def test_extract_entry_fields_uppercases_and_stringifies_values(self) -> None:
        entry = {"fields": {"call": "k1abc", "gridsquare": None, "count": 4}}
        out = _extract_entry_fields(entry)
        self.assertEqual(out["CALL"], "k1abc")
        self.assertEqual(out["GRIDSQUARE"], "")
        self.assertEqual(out["COUNT"], "4")


if __name__ == "__main__":
    unittest.main()
