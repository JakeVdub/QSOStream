import unittest

from qsostream.normalize import ValidationError, normalize_identity


def _base_fields() -> dict[str, str]:
    return {
        "STATION_CALLSIGN": "ke9aki",
        "CALL": "kq4ayk/ag",
        "QSO_DATE": "20260322",
        "TIME_ON": "1830",
        "BAND": "20m",
        "MODE": "ft8",
        "FREQ": "10.136680",
        "RST_SENT": "+04",
    }


class NormalizeTests(unittest.TestCase):
    def test_normalize_identity_preserves_slash_callsign_and_freq_decimal(self) -> None:
        identity, warnings = normalize_identity(_base_fields())
        self.assertEqual(identity.station_callsign, "KE9AKI")
        self.assertEqual(identity.call, "KQ4AYK/AG")
        self.assertEqual(identity.time_on, "183000")
        self.assertEqual(identity.freq, "10.136680")
        self.assertEqual(warnings, ["TIME_ON was HHMM and normalized to HHMM00"])

    def test_submode_overrides_mode(self) -> None:
        fields = _base_fields()
        fields["SUBMODE"] = "ft4"
        identity, _ = normalize_identity(fields)
        self.assertEqual(identity.mode_value, "FT4")

    def test_invalid_required_fields_raise_validation_error(self) -> None:
        fields = _base_fields()
        del fields["CALL"]
        with self.assertRaises(ValidationError):
            normalize_identity(fields)

    def test_freq_normalization_pads_to_six_decimal_places(self) -> None:
        fields = _base_fields()
        fields["FREQ"] = "14.074"
        identity, _ = normalize_identity(fields)
        self.assertEqual(identity.freq, "14.074000")

    def test_missing_freq_yields_empty_string(self) -> None:
        fields = _base_fields()
        del fields["FREQ"]
        identity, _ = normalize_identity(fields)
        self.assertEqual(identity.freq, "")

    def test_invalid_freq_raises_validation_error(self) -> None:
        fields = _base_fields()
        fields["FREQ"] = "not-a-number"
        with self.assertRaises(ValidationError):
            normalize_identity(fields)

    def test_missing_qso_date_raises_validation_error(self) -> None:
        fields = _base_fields()
        del fields["QSO_DATE"]
        with self.assertRaises(ValidationError):
            normalize_identity(fields)

    def test_missing_mode_and_submode_raises_validation_error(self) -> None:
        fields = _base_fields()
        del fields["MODE"]
        with self.assertRaises(ValidationError):
            normalize_identity(fields)

    def test_fingerprint_stable_for_equivalent_freq_representations(self) -> None:
        fields1 = _base_fields()
        fields1["FREQ"] = "14.074000"
        fields2 = _base_fields()
        fields2["FREQ"] = "14.0740000"
        identity1, _ = normalize_identity(fields1)
        identity2, _ = normalize_identity(fields2)
        self.assertEqual(identity1.freq, identity2.freq)
        self.assertEqual(identity1.fingerprint(), identity2.fingerprint())


if __name__ == "__main__":
    unittest.main()
