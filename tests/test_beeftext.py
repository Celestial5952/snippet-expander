"""Tests for Beeftext import translation and {input} variables."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from snippet_expander import beeftext, variables


class QtDateTests(unittest.TestCase):
    def test_common_formats(self):
        self.assertEqual(beeftext.qt_format_to_strftime("MM-dd-yyyy"), "%m-%d-%Y")
        self.assertEqual(beeftext.qt_format_to_strftime("HH:mm:ss"), "%H:%M:%S")
        self.assertEqual(beeftext.qt_format_to_strftime("yyyy/MM/dd"), "%Y/%m/%d")
        self.assertEqual(beeftext.qt_format_to_strftime("dddd, MMMM d"), "%A, %B %-d")

    def test_literals_passthrough(self):
        self.assertEqual(
            beeftext.qt_format_to_strftime("MM-dd-yyyy | HH:mm:ss"),
            "%m-%d-%Y | %H:%M:%S",
        )


class TranslateTests(unittest.TestCase):
    def test_datetime_token(self):
        self.assertEqual(
            beeftext.translate_snippet("#{dateTime:MM-dd-yyyy | HH:mm:ss} EST"),
            "{date:%m-%d-%Y | %H:%M:%S} EST",
        )

    def test_input_token(self):
        self.assertEqual(
            beeftext.translate_snippet("Hi #{input:Client First Name},"),
            "Hi {input:Client First Name},",
        )

    def test_plain_date_and_clipboard(self):
        self.assertEqual(beeftext.translate_snippet("#{date} #{clipboard}"), "{date} {clipboard}")

    def test_literal_braces_escaped(self):
        # A literal brace in the snippet must survive our {..} parser untouched.
        out = beeftext.translate_snippet("code {x} then #{input:Name}")
        self.assertEqual(out, "code {{x}} then {input:Name}")
        self.assertEqual(variables.expand(out, inputs={"Name": "Sam"}).text, "code {x} then Sam")

    def test_unknown_token_kept_literal(self):
        out = beeftext.translate_snippet("#{combo:other}")
        self.assertEqual(variables.expand(out).text, "#{combo:other}")


class ImportDocumentTests(unittest.TestCase):
    def test_maps_fields(self):
        raw = {
            "fileFormatVersion": 10,
            "groups": [],
            "combos": [
                {"keyword": "/sig", "snippet": "Bye", "enabled": True, "caseSensitivity": 1},
                {"keyword": "/x", "snippet": "Hi #{input:Name}", "caseSensitivity": 0},
            ],
        }
        self.assertTrue(beeftext.looks_like_beeftext(raw))
        groups, combos = beeftext.import_document(raw)
        self.assertEqual(len(combos), 2)
        self.assertEqual(combos[0].trigger, "/sig")
        self.assertTrue(combos[0].case_sensitive)
        self.assertEqual(variables.find_inputs(combos[1].replacement), ["Name"])


class InputVariableTests(unittest.TestCase):
    def test_find_inputs_ordered_unique(self):
        tmpl = "{input:A} {input:B} {input:A}"
        self.assertEqual(variables.find_inputs(tmpl), ["A", "B"])

    def test_expand_with_values(self):
        exp = variables.expand("Hi {input:Name}, {input:Name}!", inputs={"Name": "Sam"})
        self.assertEqual(exp.text, "Hi Sam, Sam!")

    def test_expand_missing_value_blank(self):
        exp = variables.expand("[{input:X}]", inputs={})
        self.assertEqual(exp.text, "[]")

    def test_inputs_reported(self):
        exp = variables.expand("{input:First} {input:Second}", inputs={"First": "1", "Second": "2"})
        self.assertEqual(exp.inputs, ["First", "Second"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
