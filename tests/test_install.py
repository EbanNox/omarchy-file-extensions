import json
import hashlib
import shlex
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
    def test_record_details_for_generated_entry_and_refresh_older_record(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data with spaces'; base.mkdir(); menu=Path(root)/'menu.jsonc'
            menu.write_text('{}')
            (base/'installation.json').write_text(json.dumps({'record_format':1,'project_version':'0.1.0','history':[{'old':True}]}))
            digest=lambda value: hashlib.sha256(value.encode()).hexdigest()[:16]
            extension='.7z'; category='Archives'; subcategory='Compressed files'
            entry=menu_store.PREFIX+'.c'+digest(category)+'.s'+digest(subcategory)+'.e'+digest(extension)
            row={'label':extension,'description':'application/x-7z-compressed',
                 'action':shlex.join([str(base/'catalog.py'),'choose','extension',extension])}
            data={extension:{'mime':'application/x-7z-compressed','group':[category,subcategory]}}
            fake=types.SimpleNamespace(generate=lambda persist: ({menu_store.PREFIX:{'label':'Files'},entry:row},data))
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'check_compatibility'), mock.patch.dict(sys.modules,{'catalog':fake}):
                manage.refresh()
            record=json.loads((base/'installation.json').read_text())
            details=record['entry_details'][entry]
            self.assertEqual(details['extension_hash'],digest(extension))
            self.assertEqual(details['mime_type'],'application/x-7z-compressed')
            self.assertEqual(details['action'],{'kind':'choose_extension','extension':extension})
            self.assertEqual(details['source'],'generated')
            self.assertIn(entry,record['menu_entries'])
            self.assertEqual(record['history'][0],{'old':True})

    def test_unmatched_catalog_data_is_not_claimed_as_known(self):
        digest=lambda value: hashlib.sha256(value.encode()).hexdigest()[:16]
        ext='.7z'; category='Archives'; subgroup='Compressed files'
        entry=menu_store.PREFIX+'.c'+digest(category)+'.s'+digest(subgroup)+'.e'+digest(ext)
        data={ext:{'mime':'application/x-7z-compressed','group':[category,subgroup]}}
        wrong={entry:{'label':ext,'action':'/tmp/catalog.py choose extension .other'}}
        self.assertEqual(manage.build_entry_details(wrong,data,Path('/tmp/catalog.py')),{})
        self.assertEqual(manage.build_entry_details({},data,Path('/tmp/catalog.py')),{})
        self.assertEqual(manage.build_entry_details(wrong,{ext:{'mime':'application/x-7z-compressed'}},Path('/tmp/catalog.py')),{})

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
