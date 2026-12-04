import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class DesignDocumentTests(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / 'docs/design/document-expression.md').read_text(encoding='utf-8')

    def test_default_entry_is_blueprint_with_workboard_switch(self):
        self.assertIn('全景蓝图', self.text)
        self.assertIn('演进看板', self.text)
        self.assertRegex(self.text, r'默认[^。\n]*全景蓝图')

    def test_stale_standalone_understanding_entry_is_removed(self):
        self.assertNotIn('默认首屏项目理解', self.text)
        self.assertNotIn('首屏 `understanding` 视图', self.text)

    def test_valid_understanding_and_review_capabilities_remain(self):
        self.assertIn('ir["understanding"]', self.text)
        self.assertIn('ORPHAN_IMPL', self.text)
        for level in ('L0', 'L1', 'L2'):
            self.assertIn(level, self.text)


if __name__ == '__main__':
    unittest.main()
