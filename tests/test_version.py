import re
import unittest
from pathlib import Path

from lulu_pet import __version__


ROOT = Path(__file__).resolve().parent.parent


class VersionConsistencyTests(unittest.TestCase):
    """VERSION、lulu_pet/__init__.py、pyproject.toml 三处版本号必须一致。"""

    def test_version_format(self):
        self.assertRegex(__version__, r"^\d+(\.\d+)+$")

    def test_version_file_matches_package(self):
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), __version__)

    def test_pyproject_version_matches_package(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        matched = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, flags=re.MULTILINE)
        self.assertIsNotNone(matched, "pyproject.toml 中找不到 version")
        self.assertEqual(matched.group(1), __version__)


if __name__ == "__main__":
    unittest.main()