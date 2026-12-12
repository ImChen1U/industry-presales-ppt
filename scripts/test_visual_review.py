import base64
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import visual_review as review
else:
    import visual_review as review

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAABAAAAAJCAIAAAC0SDtlAAAAFElEQVR4nGMQc75C"
    "EmIY1TAoNAAAdMCpUUhmPeIAAAAASUVORK5CYII="
)


class VisualReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "new"
        self.old = Path(tmp.name) / "old"
        self.out = Path(tmp.name) / "proof.html"
        self.folder.mkdir()
        self.old.mkdir()

    def test_cli_sort_and_escaping(self):
        names = ["中文-10.PNG", "slide-2.png", "A&B-01.png"]
        for name in names:
            (self.folder / name).write_bytes(PNG)
        result = subprocess.run([sys.executable, review.__file__, self.folder, "--out", self.out],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.out.read_text(encoding="utf-8")
        self.assertLess(page.index("A&amp;B-01"), page.index("slide-2"))
        self.assertLess(page.index("slide-2"), page.index("中文-10"))
        self.assertEqual(page.count("data:image/png;base64,"), 3)
        self.assertNotIn("<script", page)
        self.assertNotIn(str(self.folder), page)
        self.assertEqual((self.folder / names[0]).read_bytes(), PNG)

    def test_pair_by_number_and_keep_existing(self):
        (self.folder / "02.png").write_bytes(PNG)
        (self.old / "初稿-2.png").write_bytes(PNG)
        review.review(self.folder, self.out, self.old)
        page = self.out.read_text(encoding="utf-8")
        self.assertLess(page.index("改前"), page.index("改后"))
        self.assertIn('href="#p2"', page)
        self.assertRaisesRegex(ValueError, "已存在", review.review, self.folder, self.out)
        self.assertEqual(self.out.read_text(encoding="utf-8"), page)

    def test_ambiguous_duplicate_and_missing(self):
        source = self.folder / "01.png"
        source.write_bytes(PNG)
        for name, error in [("封面.png", "页码不明"), ("slide-1.png", "重复")]:
            path = self.folder / name
            path.write_bytes(PNG)
            self.assertRaisesRegex(ValueError, error, review.review, self.folder, self.out)
            path.unlink()
        (self.old / "2.png").write_bytes(PNG)
        self.assertRaisesRegex(ValueError, "改前缺少第 1 页.*改后缺少第 2 页",
                               review.review, self.folder, self.out, self.old)
        self.assertFalse(self.out.exists())

    def test_invalid_input_leaves_no_output(self):
        (self.folder / "1.png").write_bytes(PNG)
        for name, data in [("2.jpg", PNG), ("2.png", PNG[:-4]), ("2.svg", b"<svg/>")]:
            path = self.folder / name
            path.write_bytes(data)
            self.assertRaises(ValueError, review.review, self.folder, self.out)
            self.assertFalse(self.out.exists())
            path.unlink()

    def test_size_and_count_limits(self):
        for i in (1, 2):
            (self.folder / f"{i}.png").write_bytes(PNG)
        for key, value, message in [("MAX_TOTAL", len(PNG), "合计"),
                                    ("MAX_FILE", len(PNG) - 1, "单图"), ("MAX_PAGES", 1, "最多")]:
            with patch.object(review, key, value):
                self.assertRaisesRegex(ValueError, message, review.review, self.folder, self.out)
                self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
