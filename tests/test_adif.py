import unittest

from qsostream.adif import ADIStreamParser, parse_record_fields


class ADIFTests(unittest.TestCase):
    def test_parse_zero_length_field_is_valid_empty_string(self) -> None:
        fields = parse_record_fields("<gridsquare:0><call:5>K1ABC")
        self.assertEqual(fields["GRIDSQUARE"], "")
        self.assertEqual(fields["CALL"], "K1ABC")

    def test_stream_parser_skips_header_and_emits_records(self) -> None:
        parser = ADIStreamParser()
        sample = (
            "ADIF Export\n<adif_ver:5>3.1.1\n<eoh>"
            "<call:5>K1ABC<qso_date:8>20260322<time_on:6>123456<band:3>20m<mode:3>FT8<station_callsign:6>KE9AKI<eor>"
        )
        records = parser.feed(sample)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].fields["CALL"], "K1ABC")

    def test_stream_parser_is_case_insensitive_for_eor(self) -> None:
        parser = ADIStreamParser(header_consumed=True)
        records = parser.feed("<call:5>K1ABC<eOr>")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].fields["CALL"], "K1ABC")

    def test_incremental_feed_split_across_chunks(self) -> None:
        parser = ADIStreamParser(header_consumed=True)
        records = parser.feed("<call:5>K1ABC<qso_dat")
        self.assertEqual(len(records), 0)
        records = parser.feed("e:8>20260322<eor>")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].fields["CALL"], "K1ABC")
        self.assertEqual(records[0].fields["QSO_DATE"], "20260322")

    def test_no_header_file_starts_with_angle_bracket(self) -> None:
        parser = ADIStreamParser()
        records = parser.feed("<call:5>K1ABC<eor>")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].fields["CALL"], "K1ABC")
        self.assertTrue(parser.header_consumed)

    def test_partial_buffer_retained_after_consumed_records(self) -> None:
        parser = ADIStreamParser(header_consumed=True)
        records = parser.feed("<call:5>K1ABC<eor><call:5>K2XYZ")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].fields["CALL"], "K1ABC")
        self.assertEqual(parser.buffer, "<call:5>K2XYZ")

    def test_signed_rst_value_parsed_as_string(self) -> None:
        fields = parse_record_fields("<rst_sent:3>+04<rst_rcvd:3>-14")
        self.assertEqual(fields["RST_SENT"], "+04")
        self.assertEqual(fields["RST_RCVD"], "-14")


if __name__ == "__main__":
    unittest.main()
