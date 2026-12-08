import unittest

from mini_mime_parameter_value import decode_parameter_value, encode_parameter_value


class EncodeTests(unittest.TestCase):
    def test_ascii_token_is_emitted_plainly(self):
        self.assertEqual(encode_parameter_value("filename", "report.txt"), "filename=report.txt")

    def test_ascii_with_space_is_quoted(self):
        self.assertEqual(
            encode_parameter_value("filename", "annual report.txt"),
            'filename="annual report.txt"',
        )

    def test_non_ascii_uses_extended_form(self):
        encoded = encode_parameter_value("filename", "\u20ac rates.txt")
        self.assertEqual(encoded, "filename*=UTF-8''%E2%82%AC%20rates.txt")

    def test_continuation_segments_are_numbered(self):
        encoded = encode_parameter_value("filename", "\u20ac" * 40, segment_length=20)
        lines = encoded.split("\n")
        self.assertGreater(len(lines), 1)
        self.assertTrue(lines[0].startswith("filename*0*=UTF-8''"))
        for index, line in enumerate(lines[1:], start=1):
            self.assertTrue(line.startswith("filename*{}*=".format(index)))

    def test_continuation_segments_reassemble(self):
        original = "\u20ac" * 40
        encoded = encode_parameter_value("filename", original, segment_length=20)
        segments = []
        for line in encoded.split("\n"):
            _, _, tail = line.partition("=")
            segments.append(tail)
        self.assertEqual(decode_parameter_value(segments), original)

    def test_percent_triplet_is_not_split(self):
        encoded = encode_parameter_value("filename", "\u20ac\u20ac", segment_length=8)
        for line in encoded.split("\n"):
            _, _, tail = line.partition("=")
            self.assertNotRegex(tail, r"%[0-9A-Fa-f]$")
            self.assertNotRegex(tail, r"%$")

    def test_empty_name_is_rejected(self):
        with self.assertRaises(ValueError):
            encode_parameter_value("", "value")

    def test_zero_segment_length_is_rejected(self):
        with self.assertRaises(ValueError):
            encode_parameter_value("filename", "value", segment_length=0)

    def test_control_characters_are_rejected(self):
        with self.assertRaises(ValueError):
            encode_parameter_value("filename", "bad\nname.txt")


class DecodeTests(unittest.TestCase):
    def test_decode_single_segment(self):
        self.assertEqual(decode_parameter_value(["UTF-8''%E2%82%AC rates.txt"]), "\u20ac rates.txt")

    def test_decode_without_charset_prefix(self):
        self.assertEqual(decode_parameter_value(["plain.txt"]), "plain.txt")

    def test_decode_multiple_segments(self):
        self.assertEqual(
            decode_parameter_value(["UTF-8''%E2%82%AC", "%20rates.txt"]),
            "\u20ac rates.txt",
        )

    def test_decode_rejects_empty_segments(self):
        with self.assertRaises(ValueError):
            decode_parameter_value([])

    def test_decode_rejects_unknown_charset(self):
        with self.assertRaises(ValueError):
            decode_parameter_value(["ISO-8859-1''%E2%82%AC"])

    def test_decode_rejects_truncated_escape(self):
        with self.assertRaises(ValueError):
            decode_parameter_value(["UTF-8''%E2"])

    def test_decode_rejects_invalid_hex(self):
        with self.assertRaises(ValueError):
            decode_parameter_value(["UTF-8''%ZZ"])

    def test_decode_rejects_invalid_utf8(self):
        with self.assertRaises(ValueError):
            decode_parameter_value(["UTF-8''%FF"])

    def test_round_trip_ascii(self):
        value = "report.txt"
        encoded = encode_parameter_value("filename", value)
        _, _, tail = encoded.partition("=")
        self.assertEqual(decode_parameter_value([tail]), value)

    def test_round_trip_non_ascii(self):
        value = "\u20ac rates \u4e2d\u6587.txt"
        encoded = encode_parameter_value("filename", value)
        _, _, tail = encoded.partition("=")
        self.assertEqual(decode_parameter_value([tail]), value)


if __name__ == "__main__":
    unittest.main()
