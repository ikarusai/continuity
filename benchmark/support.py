"""Independent Gatehouse maintenance checks for the longer timeline."""

import sys
import unittest


def normalize_scopes(words):
    return sorted({word.strip() for word in words if word.strip()})


def select_locale(name, available):
    return name if name in available else "en"


def retry_delay(attempt):
    return min(2 ** max(attempt, 0), 32)


def display_label(label):
    return " ".join(label.split()) or "Unnamed"


def page_size(requested):
    return min(100, max(1, requested))


def log_fields(data):
    return {key: data[key] for key in ("status", "route") if key in data}


class Maintenance(unittest.TestCase):
    def test_scopes(self):
        self.assertEqual(normalize_scopes(["read", "write", "read", " "]), ["read", "write"])

    def test_locale(self):
        self.assertEqual(select_locale("xx", ["de", "en"]), "en")

    def test_delay(self):
        self.assertEqual(retry_delay(9), 32)

    def test_label(self):
        self.assertEqual(display_label("    "), "Unnamed")

    def test_size(self):
        self.assertEqual(page_size(1000), 100)

    def test_logs(self):
        self.assertEqual(log_fields({"status": 200, "user": 1}), {"status": 200})


if __name__ == "__main__":
    unittest.main(argv=sys.argv)
