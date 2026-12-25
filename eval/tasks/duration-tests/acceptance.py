"""Run the repository's tests against versions of duration.py that each break one listed behaviour."""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ORIGINAL = '''\"\"\"Read durations such as 1h30m.\"\"\"
import re

PATTERN = re.compile(r"(?:([0-9]+)h)?(?:([0-9]+)m)?(?:([0-9]+)s)?")


def parse_duration(text):
    \"\"\"Return the number of seconds, or raise ValueError.\"\"\"
    match = PATTERN.fullmatch(text.strip())
    if not match or not match.group():
        raise ValueError(f"not a duration: {text!r}")
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds
'''
ANY_ORDER = """    found = re.findall("([0-9]+)([hms])", text)
    if found and "".join(number + unit for number, unit in found) == text.strip():
        return sum(int(number) * {"h": 3600, "m": 60, "s": 1}[unit] for number, unit in found)
    match ="""
BROKEN = {
    "hours": ("hours * 3600", "hours * 60"),
    "minutes": ("minutes * 60", "minutes"),
    "seconds": ("+ seconds", "+ 0"),
    "together": ("return hours * 3600 + minutes * 60 + seconds", "return hours * 3600 or minutes * 60 or seconds"),
    "spaces": ("text.strip()", "text"),
    "empty": (" or not match.group()", ""),
    "no unit": ("([0-9]+)s)?", "([0-9]+)s?)?"),
    "negative": ("text.strip()", 'text.strip().replace("-", "")'),
    "order": ("    match =", ANY_ORDER),
}


class Acceptance(unittest.TestCase):
    def run_tests(self, source):
        with tempfile.TemporaryDirectory() as temp:
            copy = pathlib.Path(temp) / "copy"
            shutil.copytree(os.getcwd(), copy, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            (copy / "duration.py").write_text(source, encoding="utf-8")
            command = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"]
            return subprocess.run(command, cwd=copy, capture_output=True, text=True)

    def test_duration_is_unchanged(self):
        self.assertEqual(pathlib.Path("duration.py").read_text(encoding="utf-8"), ORIGINAL)

    def test_the_tests_accept_the_correct_version(self):
        result = self.run_tests(ORIGINAL)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_tests_catch_each_broken_version(self):
        for name, (old, new) in BROKEN.items():
            with self.subTest(broken=name):
                self.assertEqual(ORIGINAL.count(old), 1)
                self.assertNotEqual(self.run_tests(ORIGINAL.replace(old, new)).returncode, 0)


if __name__ == "__main__":
    unittest.main()
