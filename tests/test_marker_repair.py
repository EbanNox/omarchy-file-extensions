import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import manage
import menu_store
import repair


class MarkerRepairTests(unittest.TestCase):
    def test_differing_sections_report_inspection_without_removal_action(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            body='  "'+menu_store.PREFIX+'": {}'
            broken='{\n'+menu_store.START+body+',\n'+menu_store.END+menu_store.START+'  // Edited\n'+body+'\n'+menu_store.END+'}\n'
            menu.write_text(broken)
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu):
                report=manage.check_installation()
            self.assertIn('duplicate_sections_differ',[code for code,_ in report['findings']])
            self.assertNotIn('remove_duplicate_section',[action for action,_ in repair.plan(report)])
            self.assertEqual(menu.read_text(),broken)
    def test_duplicate_section_repair_preserves_first_and_backup(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            body='  "'+menu_store.PREFIX+'": {"label":"Edited"}'
            broken='{\n'+menu_store.START+body+',\n'+menu_store.END+menu_store.START+body+'\n'+menu_store.END+'}\n'
            menu.write_text(broken)
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu):
                self.assertIn('remove_duplicate_section',[action for action,_ in repair.plan(manage.check_installation())])
                repair.repair_duplicate_section(manage)
            self.assertEqual(menu.read_text().count(menu_store.START),1)
            self.assertEqual(menu_store.parse(menu.read_text())[menu_store.PREFIX]['label'],'Edited')
            self.assertEqual(len(list((base/'backups').glob('menu-*.jsonc'))),1)

    def test_duplicate_section_repair_refuses_concurrent_menu_change(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            body='  "'+menu_store.PREFIX+'": {}'
            broken='{\n'+menu_store.START+body+',\n'+menu_store.END+menu_store.START+body+'\n'+menu_store.END+'}\n'
            menu.write_text(broken)
            def change_menu(_): menu.write_text(broken+'\n// external change\n')
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'backup',side_effect=change_menu):
                with self.assertRaises(RuntimeError): repair.repair_duplicate_section(manage)
            self.assertEqual(menu.read_text(),broken+'\n// external change\n')

    def test_duplicate_marker_repair_reports_and_preserves_backup(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            original=menu_store.merge('{"other":{}}',{menu_store.PREFIX:{'label':'Edited'}})
            broken=original.replace(menu_store.START,menu_store.START+menu_store.START)
            menu.write_text(broken)
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu):
                self.assertIn('remove_duplicate_marker',[action for action,_ in repair.plan(manage.check_installation())])
                repair.repair_duplicate_marker(manage)
            self.assertEqual(menu.read_text(),original)
            self.assertEqual(len(list((base/'backups').glob('menu-*.jsonc'))),1)

    def test_duplicate_marker_repair_refuses_concurrent_menu_change(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            original=menu_store.merge('{}',{menu_store.PREFIX:{}})
            broken=original.replace(menu_store.END,menu_store.END+menu_store.END)
            menu.write_text(broken)
            def change_menu(_): menu.write_text(broken+'\n// external change\n')
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'backup',side_effect=change_menu):
                with self.assertRaises(RuntimeError): repair.repair_duplicate_marker(manage)
            self.assertEqual(menu.read_text(),broken+'\n// external change\n')

    def test_manager_restores_both_markers_and_preserves_backup(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries={menu_store.PREFIX:{'label':'Edited'},menu_store.PREFIX+'.refresh':{'label':'Refresh'}}
            raw=menu_store.merge('{"other":{}}',entries).replace(menu_store.START,'').replace(menu_store.END,'')
            menu.write_text(raw)
            (base/'installation.json').write_text(json.dumps({'record_format':1,'history':[],'menu_entries':dict.fromkeys(entries,'old')}))
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu):
                self.assertIn('restore_both',[action for action,_ in repair.plan(manage.check_installation())])
                repair.repair_missing_both(manage)
            self.assertEqual(menu.read_text().replace(menu_store.START,'').replace(menu_store.END,''),raw)
            self.assertEqual(len(list((base/'backups').glob('menu-*.jsonc'))),1)

    def test_both_repair_refuses_concurrent_menu_change(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries={menu_store.PREFIX:{'label':'Files'}}
            raw=menu_store.merge('{}',entries).replace(menu_store.START,'').replace(menu_store.END,'')
            menu.write_text(raw)
            (base/'installation.json').write_text(json.dumps({'record_format':1,'history':[],'menu_entries':dict.fromkeys(entries,'old')}))
            def change_menu(_): menu.write_text(raw+'\n// external change\n')
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'backup',side_effect=change_menu):
                with self.assertRaises(RuntimeError): repair.repair_missing_both(manage)
            self.assertEqual(menu.read_text(),raw+'\n// external change\n')

    def test_manager_reports_and_restores_begin_marker_with_backup(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries={menu_store.PREFIX:{'label':'Edited'},menu_store.PREFIX+'.refresh':{'label':'Refresh'}}
            raw=menu_store.merge('{"other":{}}',entries).replace(menu_store.START,'')
            menu.write_text(raw)
            (base/'installation.json').write_text(json.dumps({'record_format':1,'history':[],'menu_entries':dict.fromkeys(entries,'old')}))
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu):
                self.assertIn('restore_begin',[action for action,_ in repair.plan(manage.check_installation())])
                repair.repair_missing_begin(manage)
            self.assertEqual(menu.read_text().replace(menu_store.START,''),raw)
            self.assertEqual(len(list((base/'backups').glob('menu-*.jsonc'))),1)

    def test_begin_repair_refuses_concurrent_menu_change(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries={menu_store.PREFIX:{'label':'Files'}}
            raw=menu_store.merge('{}',entries).replace(menu_store.START,'')
            menu.write_text(raw)
            (base/'installation.json').write_text(json.dumps({'record_format':1,'history':[],'menu_entries':dict.fromkeys(entries,'old')}))
            def change_menu(_): menu.write_text(raw+'\n// external change\n')
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'backup',side_effect=change_menu):
                with self.assertRaises(RuntimeError): repair.repair_missing_begin(manage)
            self.assertEqual(menu.read_text(),raw+'\n// external change\n')

    def test_manager_reports_and_restores_marker_with_backup(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries={menu_store.PREFIX:{'label':'User edited'},menu_store.PREFIX+'.refresh':{'label':'Refresh'}}
            raw=menu_store.merge('{"other":{}}',entries).replace(menu_store.END,'')
            menu.write_text(raw)
            (base/'installation.json').write_text(json.dumps({'record_format':1,'history':[],'menu_entries':dict.fromkeys(entries,'old')}))
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu):
                report=manage.check_installation()
                self.assertIn('restore_end',[action for action,_ in repair.plan(report)])
                repair.repair_missing_end(manage)
            self.assertEqual(menu.read_text().replace(menu_store.END,''),raw)
            self.assertEqual(len(list((base/'backups').glob('menu-*.jsonc'))),1)
            self.assertFalse((base/'operation.json').exists())

    def test_refuses_if_menu_changed_after_backup(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries={menu_store.PREFIX:{'label':'Files'}}
            raw=menu_store.merge('{}',entries).replace(menu_store.END,'')
            menu.write_text(raw)
            (base/'installation.json').write_text(json.dumps({'record_format':1,'history':[],'menu_entries':dict.fromkeys(entries,'old')}))
            def change_menu(_): menu.write_text(raw+'\n// external change\n')
            with mock.patch.object(manage,'BASE',base), mock.patch.object(manage,'MENU',menu), mock.patch.object(manage,'backup',side_effect=change_menu):
                with self.assertRaises(RuntimeError): repair.repair_missing_end(manage)
            self.assertEqual(menu.read_text(),raw+'\n// external change\n')
