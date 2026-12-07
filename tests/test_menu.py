import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import menu_store

class MenuTests(unittest.TestCase):
    def test_roundtrip_preserves_comments_and_other_entries(self):
        original='{\n  // User choice\n  "custom.row": {"label":"https://example.com"},\n}\n'
        entries={'setup.default.file-extensions':{'label':'File Extensions'}}
        installed=menu_store.merge(original,entries)
        self.assertIn('// User choice',installed)
        self.assertIn('custom.row',menu_store.parse(installed))
        self.assertEqual(installed,menu_store.merge(installed,entries))
        cleaned,_=menu_store.clean(installed)
        self.assertIn('// User choice',cleaned)
        self.assertNotIn('setup.default.file-extensions',menu_store.parse(cleaned))
    def test_empty_menu(self):
        self.assertIn('setup.default.file-extensions',menu_store.parse(menu_store.merge('{}\n',{'setup.default.file-extensions':{'label':'Files'}})))
    def test_rejects_unmanaged_collision(self):
        with self.assertRaises(ValueError): menu_store.merge('{"setup.default.file-extensions":{}}',{})
    def test_rejects_damaged_markers(self):
        with self.assertRaises(ValueError): menu_store.clean('{\n'+menu_store.START+'}')
    def test_refuses_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'real';p.write_text('{}'); link=Path(d)/'link';link.symlink_to(p)
            with self.assertRaises(ValueError): menu_store.write_atomic(link,'{}')
            self.assertEqual(p.read_text(),'{}')

if __name__=='__main__': unittest.main()
