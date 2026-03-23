from pathlib import Path
import tempfile
import unittest

from qsostream.state import StateStore, WatchState


class StateStoreTests(unittest.TestCase):
    def test_state_store_dedup_and_watch_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "state.db"
            store = StateStore(db_path)

            inserted = store.mark_uploaded(
                fingerprint="abc",
                station_callsign="KE9AKI",
                call="K1ABC",
                qso_date="20260322",
                time_on="123456",
                band="20M",
                mode_value="FT8",
                freq="10.136680",
                uploaded_at="2026-03-22T00:00:00+00:00",
            )
            self.assertTrue(inserted)
            self.assertTrue(store.has_fingerprint("abc"))

            inserted_again = store.mark_uploaded(
                fingerprint="abc",
                station_callsign="KE9AKI",
                call="K1ABC",
                qso_date="20260322",
                time_on="123456",
                band="20M",
                mode_value="FT8",
                freq="10.136680",
                uploaded_at="2026-03-22T00:00:00+00:00",
            )
            self.assertFalse(inserted_again)

            watch = WatchState(
                file_path="/tmp/log.adi",
                file_device=1,
                file_inode=2,
                offset_bytes=777,
                parser_buffer="<partial",
                header_consumed=True,
            )
            store.set_watch_state(watch)
            loaded = store.get_watch_state()
            self.assertEqual(loaded, watch)

            store.close()


if __name__ == "__main__":
    unittest.main()
