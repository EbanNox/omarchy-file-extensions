import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import manage
import menu_store


class UninstallTests(unittest.TestCase):
    def test_removes_known_files_preserves_backup_and_other_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / 'data'
            base.mkdir()
            (base / 'catalog.py').write_text('helper')
            (base / 'catalog.json').write_text('{}')
            (base / 'personal.txt').write_text('keep')
            menu = Path(directory) / 'menu.jsonc'
            menu.write_text(menu_store.merge('{"other": {"label": "Keep"}}',
                                            {menu_store.PREFIX: {'label': 'Files'}}))
            with mock.patch.object(manage, 'BASE', base), mock.patch.object(manage, 'MENU', menu):
                manage.uninstall()
            self.assertFalse((base / 'catalog.py').exists())
            self.assertFalse((base / 'catalog.json').exists())
            self.assertTrue((base / 'personal.txt').exists())
            self.assertEqual(len(list((base / 'backups').glob('menu-*.jsonc'))), 1)
            self.assertIn('other', menu_store.parse(menu.read_text()))
            self.assertNotIn(menu_store.PREFIX, menu_store.parse(menu.read_text()))

    def test_damaged_menu_leaves_helpers(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / 'data'
            base.mkdir()
            helper = base / 'catalog.py'
            helper.write_text('helper')
            menu = Path(directory) / 'menu.jsonc'
            original = '{\n' + menu_store.START + '}'
            menu.write_text(original)
            with mock.patch.object(manage, 'BASE', base), mock.patch.object(manage, 'MENU', menu):
                with self.assertRaises(ValueError):
                    manage.uninstall()
            self.assertEqual(menu.read_text(), original)
            self.assertTrue(helper.exists())

    def test_missing_menu_still_removes_helpers(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / 'data'
            base.mkdir()
            (base / 'manage.py').write_text('helper')
            with mock.patch.object(manage, 'BASE', base), mock.patch.object(manage, 'MENU', Path(directory) / 'missing'):
                manage.uninstall()
            self.assertFalse((base / 'manage.py').exists())
