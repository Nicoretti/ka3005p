# LEGAL NOTE:
# Copyright (C) 2026 Owner of blessini.com (a.k.a Blessia)
# email: blessia AT blessini.com
#
# This program is licenced under the
#   Apache License Version 2.0, January 2004
#     http://www.apache.org/licenses/
#   Licence can be found in the root folder of the repository
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# END OF NOTE

"""Unit tests for scripts/make_release_page.py and scripts/smoke_test.py.

Run:  python -m unittest discover -s scripts -p "test_*.py" -v
Only the standard library; no hardware, no network.
"""

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_release_page as mrp  # noqa: E402
import smoke_test  # noqa: E402

VERSION = "9.8.7"
WHEELS = (
    "ka3005p-9.8.7-cp312-cp312-win_amd64.whl",
    "ka3005p-9.8.7-cp312-cp312-win_arm64.whl",
    "ka3005p-9.8.7-cp312-cp312-macosx_11_0_arm64.whl",
    "ka3005p-9.8.7-cp312-cp312-macosx_10_12_x86_64.whl",
    "ka3005p-9.8.7-cp312-cp312-manylinux_2_39_x86_64.whl",
    "ka3005p-9.8.7-cp312-cp312-linux_aarch64.whl",
)


#**************************************************************
# fake_artifacts
#**************************************************************
def fake_artifacts(root, skip=()):
    """Lay out files the way download-artifact (merge-multiple) leaves them."""
    root.mkdir(parents=True, exist_ok=True)
    names = [p["cli_source"] for p in mrp.PLATFORMS] + list(WHEELS)
    names += ["ka3005p-x86_64-apple-darwin", "ka3005p-aarch64-apple-darwin"]  # per-arch macOS CLIs
    for name in names:
        if name not in skip:
            (root / name).write_bytes(f"content of {name}".encode())
# fake_artifacts END *******************************************


#**************************************************************
# MakeReleasePageTest
#**************************************************************
class MakeReleasePageTest(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.in_dir, self.out_dir = self.tmp / "in", self.tmp / "release"

    def tearDown(self):
        self._tmp.cleanup()

    def run_main(self, *extra):
        return mrp.main(["--in", str(self.in_dir), "--out", str(self.out_dir),
                         "--version", VERSION, "--repo", "owner/ka3005p", *extra])

    def test_wheel_tags(self):
        self.assertEqual(mrp.wheel_tags("ka3005p-0.7.0-cp312-cp312-win_amd64.whl"),
                         ("cp312", "win_amd64"))
        with self.assertRaises(ValueError):
            mrp.wheel_tags("ka3005p.exe")

    def test_python_label(self):
        self.assertEqual(mrp.python_label("cp312"), "Python 3.12")
        self.assertEqual(mrp.python_label("abi3"), "abi3")

    def test_complete_set_is_renamed_and_checksummed(self):
        fake_artifacts(self.in_dir)
        self.assertEqual(self.run_main(), 0)
        expected = {p["cli_asset"].format(v=VERSION) for p in mrp.PLATFORMS} | set(WHEELS)
        produced = {p.name for p in self.out_dir.iterdir()}
        self.assertEqual(produced, expected | {mrp.CHECKSUM_FILE, mrp.PAGE_FILE})
        sums = (self.out_dir / mrp.CHECKSUM_FILE).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(sums), len(expected))
        digest, name = sums[0].split("  ")
        self.assertEqual(digest, hashlib.sha256((self.out_dir / name).read_bytes()).hexdigest())

    def test_output_files_use_lf_line_ends(self):
        # sha256sum -c rejects CRLF; Python writes CRLF on Windows by default
        fake_artifacts(self.in_dir)
        self.run_main()
        for name in (mrp.CHECKSUM_FILE, mrp.PAGE_FILE):
            self.assertNotIn(b"\r", (self.out_dir / name).read_bytes(), name)

    def test_per_arch_macos_cli_not_published(self):
        fake_artifacts(self.in_dir)
        self.run_main()
        self.assertFalse(any("apple-darwin" in p.name for p in self.out_dir.iterdir()))

    def test_page_has_one_row_per_platform_and_links_with_tag(self):
        fake_artifacts(self.in_dir)
        self.run_main("--tag", VERSION)
        page = (self.out_dir / mrp.PAGE_FILE).read_text(encoding="utf-8")
        rows = [line for line in page.splitlines() if line.startswith("| **")]
        self.assertEqual(len(rows), len(mrp.PLATFORMS))
        for wheel in WHEELS:
            self.assertIn(f"/releases/download/{VERSION}/{wheel})", page)
        self.assertIn("Python 3.12", page)
        self.assertIn(f".\\ka3005p-{VERSION}-windows-x64.exe list", page)

    def test_page_without_tag_has_no_links(self):
        fake_artifacts(self.in_dir)
        self.run_main()
        page = (self.out_dir / mrp.PAGE_FILE).read_text(encoding="utf-8")
        self.assertNotIn("/releases/download/", page)

    def test_missing_file_fails_and_writes_nothing(self):
        fake_artifacts(self.in_dir, skip=("ka3005p-aarch64-unknown-linux-gnu",
                                          "ka3005p-9.8.7-cp312-cp312-win_arm64.whl"))
        self.assertEqual(self.run_main(), 1)
        self.assertFalse(self.out_dir.exists())
# MakeReleasePageTest END **************************************


#**************************************************************
# ParseStatusTest
#**************************************************************
class ParseStatusTest(unittest.TestCase):

    def test_status_line_from_lib_rs_display(self):
        line = ("Voltage:  0.00 ( 2.55), Current: 0.000 (2.000), CH1: Cc, CH2: Cv "
                "Lock: Unlocked, Beep: On, Output: Off")
        self.assertEqual(smoke_test.parse_status(line),
                         {"v": 0.0, "v_set": 2.55, "i": 0.0, "i_set": 2.0, "output": "Off"})

    def test_garbage_is_rejected(self):
        with self.assertRaises(AssertionError):
            smoke_test.parse_status("Error: timed out")
# ParseStatusTest END ******************************************


#**************************************************************
# AbsoluteCliTest
#**************************************************************
class AbsoluteCliTest(unittest.TestCase):
    """CI ran the smoke test with --cli ./ka3005p-universal-apple-darwin; the
    bare name it became was looked up on PATH and not found (macOS)."""

    def test_dot_slash_name_becomes_absolute_in_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                result = smoke_test.absolute_cli(Path("./ka3005p-test-cli"))
            finally:
                os.chdir(old_cwd)
            self.assertTrue(result.is_absolute(), result)
            self.assertEqual(result, Path(tmp).resolve() / "ka3005p-test-cli")
            self.assertGreater(len(result.parts), 1)  # never a bare name

    def test_absolute_path_unchanged(self):
        path = Path(tempfile.gettempdir()).resolve() / "ka3005p"
        self.assertEqual(smoke_test.absolute_cli(path), path)
# AbsoluteCliTest END ******************************************


if __name__ == "__main__":
    unittest.main()
