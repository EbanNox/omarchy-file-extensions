import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import manage
import menu_store


class InstallTests(unittest.TestCase):
    def test_update_removes_recorded_old_modules(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu.jsonc'
            menu.write_text(menu_store.merge('{}',{menu_store.PREFIX:{'label':'Old'}}))
            for name in manage.LEGACY_HELPERS: (base/name).write_text('old helper')
            (base/'installation.json').write_text(json.dumps({'record_format':1,'project_version':'0.1.0','installed_files':list(manage.LEGACY_HELPERS),'history':[]}))
            fake=types.SimpleNamespace(generate=lambda persist: ({menu_store.PREFIX:{'label':'New'}},{}))
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'check_compatibility'), mock.patch.dict(sys.modules,{'catalog':fake}):
                manage.install()
            for name in manage.LEGACY_HELPERS: self.assertFalse((base/name).exists())
            self.assertTrue((base/'manage.py').exists())

    def test_legacy_install_is_tracked_and_refresh_updates_inventory(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; menu=Path(root)/'menu.jsonc'
            menu.write_text(menu_store.merge('{"other": {}}',{menu_store.PREFIX:{'label':'Old'}}))
            fake=types.SimpleNamespace(generate=lambda persist: ({menu_store.PREFIX:{'label':'New'}},{'.txt':{'mime':'text/plain'}}))
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'check_compatibility'), mock.patch.dict(sys.modules,{'catalog':fake}):
                manage.install()
                record=json.loads((base/'installation.json').read_text())
                self.assertIn(menu_store.PREFIX,record['menu_entries'])
                self.assertEqual(record['state'],'complete')
                self.assertEqual(menu_store.parse(menu.read_text())['other'],{})
                self.assertEqual(menu_store.parse(menu.read_text())[menu_store.PREFIX]['label'],'New')
                manage.refresh()
                record=json.loads((base/'installation.json').read_text())
                self.assertEqual(len(record['history']),2)
                self.assertFalse((base/'operation.json').exists())

    def test_failure_after_menu_write_rolls_back_old_install(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; menu=Path(root)/'menu.jsonc'; menu.write_text('{"other":{}}')
            fake=types.SimpleNamespace(generate=lambda persist: ({menu_store.PREFIX:{'label':'New'}},{}))
            original=manage.Transaction.write
            def failing(tx,name,data,mode=0o600,**kwargs):
                original(tx,name,data,mode,**kwargs)
                if name=='menu': raise RuntimeError('simulated failure')
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'check_compatibility'), mock.patch.dict(sys.modules,{'catalog':fake}), mock.patch.object(manage.Transaction,'write',failing):
                with self.assertRaises(RuntimeError): manage.install()
                self.assertEqual(menu.read_text(),'{"other":{}}')
                self.assertFalse((base/'catalog.py').exists())
                self.assertFalse((base/'operation.json').exists())
