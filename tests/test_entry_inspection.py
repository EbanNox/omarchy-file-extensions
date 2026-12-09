import copy
import hashlib
import json
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import manage
import menu_store
import repair


class EntryInspectionTests(unittest.TestCase):
    def make_data(self, runner):
        h=lambda value: hashlib.sha256(value.encode()).hexdigest()[:16]
        group=['Archives','Compressed files']
        data={ext:{'mime':mime,'group':group} for ext,mime in
              (('.7z','application/x-7z-compressed'),('.rar123','application/example'))}
        entries={}
        keys={}
        for ext,info in data.items():
            key=menu_store.PREFIX+'.c'+h(group[0])+'.s'+h(group[1])+'.e'+h(ext)
            keys[ext]=key
            entries[key]={'label':ext,'description':info['mime'],
                          'action':shlex.join([str(runner),'choose','extension',ext])}
        details=manage.build_entry_details(entries,data,runner)
        return entries,{'entry_details':details},data,keys

    def test_correct_entries_and_shared_mime_are_not_duplicates(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        data['.rar123']['mime']=data['.7z']['mime']
        entries[keys['.rar123']]['description']=data['.7z']['mime']
        record['entry_details']=manage.build_entry_details(entries,data,runner)
        result=repair.inspect_entries(entries,record,data,runner)
        self.assertTrue(result['available'])
        self.assertEqual(result['findings'],[])

    def test_swapped_entries_report_hashes_and_related_rows_without_mutation(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        for left,right in (('.7z','.rar123'),('.rar123','.7z')):
            entries[keys[left]]['label']=right
            entries[keys[left]]['action']=shlex.join([str(runner),'choose','extension',right])
        before=copy.deepcopy((entries,record,data))
        result=repair.inspect_entries(entries,record,data,runner)
        found={item['key']:item for item in result['findings']}
        self.assertEqual(set(found),set(keys.values()))
        self.assertIn(keys['.rar123'],found[keys['.7z']]['related_keys'])
        self.assertEqual(found[keys['.7z']]['hash_candidates'],['.7z'])
        self.assertEqual((entries,record,data),before)

    def test_unknown_tracking_and_nonstandard_action_are_reported(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        self.assertFalse(repair.inspect_entries(entries,{},data,runner)['available'])
        entries[keys['.7z']]['action']='unexpected command; no execution'
        result=repair.inspect_entries(entries,record,data,runner)
        self.assertIn('action is not a recognized extension selection',result['findings'][0]['issues'])

    def test_inspection_reads_menu_through_handler_and_leaves_files_untouched(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            runner=base/'catalog.py'; entries,record,data,_=self.make_data(runner)
            import json
            menu.write_text(menu_store.merge('{}',entries))
            record.update({'record_format':1,'history':[]})
            (base/'installation.json').write_text(json.dumps(record))
            (base/'catalog.json').write_text(json.dumps(data))
            before={p:p.read_bytes() for p in (menu,base/'installation.json',base/'catalog.json')}
            with mock.patch.object(manage,'BASE',base),mock.patch.object(manage,'MENU',menu),mock.patch.object(menu_store,'retrieve',wraps=menu_store.retrieve) as retrieve:
                result=repair.inspect_entry_information(manage)
            self.assertTrue(result['available'])
            self.assertEqual(result['findings'],[])
            retrieve.assert_called_once_with(menu,format='entry_pairs')
            self.assertEqual({p:p.read_bytes() for p in before},before)

    def test_duplicate_keys_are_preserved_and_reported_separately(self):
        import json
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        key=keys['.7z']; other=copy.deepcopy(entries[key]); other['label']='.rar123'
        raw='{'+json.dumps(key)+':'+json.dumps(entries[key])+','+json.dumps(key)+':'+json.dumps(other)+'}'
        pairs=menu_store.parse_entry_pairs(raw)
        result=repair.inspect_entries(pairs,record,data,runner)
        found=[item for item in result['findings'] if item['key']==key]
        self.assertEqual([item['occurrence'] for item in found],[1,2])
        self.assertTrue(all('duplicate menu key (2 occurrences)' in item['issues'] for item in found))
        self.assertIn(key+' (occurrence 2)',found[0]['related_keys'])

    def test_findings_are_not_reported_as_a_clean_inspection(self):
        from io import StringIO
        finding={'key':'example','occurrence':1,'issues':['mismatch'],'hash_candidates':[],'related_keys':[]}
        inspection={'available':True,'reason':None,'findings':[finding]}
        with mock.patch.object(manage,'check_installation',return_value={'findings':[]}), \
             mock.patch.object(repair,'investigate_entry_information',return_value={'available':True,'cases':[]}), \
             mock.patch.object(repair,'inspect_entry_information',return_value=inspection), \
             mock.patch('sys.stdout',new_callable=StringIO) as output:
            self.assertFalse(repair.run(manage))
            self.assertNotIn('No problems detected',output.getvalue())

    def test_clear_label_repair_preserves_menu_text_and_backup(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries,record,data,keys=self.make_data(base/'catalog.py')
            record.update({'record_format':1,'history':[],'menu_entries':{
                key:hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                for key,row in entries.items()}})
            expected=menu_store.merge('{\n  // unrelated comment\n  "other": {}\n}\n',entries)
            entries[keys['.rar123']]['label']='.7z'
            raw=menu_store.merge('{\n  // unrelated comment\n  "other": {}\n}\n',entries)
            menu.write_text(raw)
            (base/'installation.json').write_text(json.dumps(record))
            (base/'catalog.json').write_text(json.dumps(data))
            with mock.patch.object(manage,'BASE',base),mock.patch.object(manage,'MENU',menu):
                fixes=repair.repair_clear_labels(manage)
            self.assertEqual([(x['before'],x['after']) for x in fixes],[('.7z','.rar123')])
            self.assertEqual(menu.read_text(),expected)
            self.assertEqual(len(list((base/'backups').glob('menu-*.jsonc'))),1)

    def test_automatic_repair_declines_action_conflict_and_changed_original(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        record['menu_entries']={key:hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest() for key,row in entries.items()}
        entries[keys['.rar123']]['label']='.7z'
        entries[keys['.rar123']]['action']=shlex.join([str(runner),'choose','extension','.7z'])
        self.assertEqual(repair.label_correction_proposals(menu_store.merge('{}',entries),record,data,runner),[])
        entries[keys['.rar123']]['action']=shlex.join([str(runner),'choose','extension','.rar123'])
        entries[keys['.rar123']]['description']='custom description'
        self.assertEqual(repair.label_correction_proposals(menu_store.merge('{}',entries),record,data,runner),[])

    def test_related_swap_is_not_repaired_as_label_only(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        record['menu_entries']={key:hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest() for key,row in entries.items()}
        entries[keys['.rar123']]['label']='.7z'
        entries[keys['.7z']]['label']='.rar123'
        self.assertEqual(repair.label_correction_proposals(menu_store.merge('{}',entries),record,data,runner),[])

    def test_catalog_change_during_repair_leaves_menu_unchanged(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries,record,data,keys=self.make_data(base/'catalog.py')
            record.update({'record_format':1,'history':[],'menu_entries':{
                key:hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                for key,row in entries.items()}})
            entries[keys['.rar123']]['label']='.7z'
            raw=menu_store.merge('{}',entries); menu.write_text(raw)
            (base/'installation.json').write_text(json.dumps(record))
            catalog=base/'catalog.json'; catalog.write_text(json.dumps(data))
            def change_catalog(_): catalog.write_text('{}')
            with mock.patch.object(manage,'BASE',base),mock.patch.object(manage,'MENU',menu),mock.patch.object(manage,'backup',side_effect=change_catalog):
                with self.assertRaises(RuntimeError): repair.repair_clear_labels(manage)
            self.assertEqual(menu.read_text(),raw)

    def test_investigation_groups_swapped_entries_and_reports_clues(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        for left,right in (('.7z','.rar123'),('.rar123','.7z')):
            entries[keys[left]]['label']=right
            entries[keys[left]]['action']=shlex.join([str(runner),'choose','extension',right])
        before=copy.deepcopy((entries,record,data))
        result=repair.investigate_entries(entries,record,data,runner)
        self.assertTrue(result['available'])
        self.assertEqual(len(result['cases']),1)
        case=result['cases'][0]
        self.assertEqual({entry['key'] for entry in case['entries']},set(keys.values()))
        self.assertTrue(any('swapped' in value for value in case['possible_explanations']))
        self.assertTrue(case['unresolved_questions'])
        self.assertEqual((entries,record,data),before)

    def test_planner_proposes_both_sides_of_swap_without_mutating_evidence(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        for left,right in (('.7z','.rar123'),('.rar123','.7z')):
            entries[keys[left]]['label']=right
            entries[keys[left]]['action']=shlex.join([str(runner),'choose','extension',right])
        investigation=repair.investigate_entries(entries,record,data,runner)
        before=copy.deepcopy(investigation)
        result=repair.plan_investigation(investigation)
        self.assertTrue(result['available'])
        plans=result['cases'][0]
        tracked=next(item for item in plans['candidates'] if 'tracking' in item['basis'])
        self.assertEqual({(item['key'],item['field']) for item in tracked['changes']},
                         {(key,field) for key in keys.values() for field in ('label','action_extension')})
        self.assertTrue(any('Different clues' in text for text in plans['unresolved']))
        self.assertEqual(investigation,before)

    def test_planner_keeps_hash_and_tracking_disagreement_as_alternatives(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        entries[keys['.7z']]['label']='.rar123'
        record['entry_details'][keys['.7z']]['extension']='.rar123'
        investigation=repair.investigate_entries(entries,record,data,runner)
        result=repair.plan_investigation(investigation)
        plans=result['cases'][0]
        self.assertGreaterEqual(len(plans['candidates']),2)
        self.assertTrue(any('Different clues' in text for text in plans['unresolved']))
        self.assertTrue(any('collision' in concern.lower() for item in plans['candidates'] for concern in item['concerns']))

    def test_planner_reports_missing_evidence_and_unrecognized_actions(self):
        runner=Path('/tmp/catalog.py')
        entries,_,_,keys=self.make_data(runner)
        entries[keys['.7z']]['action']='unknown command'
        investigation=repair.investigate_entries(entries,None,None,runner)
        plans=repair.plan_investigation(investigation)['cases']
        self.assertTrue(plans)
        self.assertTrue(any('unrecognized action' in concern.lower() for plan in plans for candidate in plan['candidates'] for concern in candidate['concerns']))

    def test_investigation_follows_longer_chain_without_including_unrelated(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        h=lambda value: hashlib.sha256(value.encode()).hexdigest()[:16]
        group=['Archives','Compressed files']
        for ext in ('.third','.unrelated'):
            key=menu_store.PREFIX+'.c'+h(group[0])+'.s'+h(group[1])+'.e'+h(ext)
            keys[ext]=key; data[ext]={'mime':'application/example','group':group}
            entries[key]={'label':ext,'description':'application/example',
                          'action':shlex.join([str(runner),'choose','extension',ext])}
        record['entry_details']=manage.build_entry_details(entries,data,runner)
        for left,right in (('.7z','.rar123'),('.rar123','.third'),('.third','.7z')):
            entries[keys[left]]['label']=right
            entries[keys[left]]['action']=shlex.join([str(runner),'choose','extension',right])
        result=repair.investigate_entries(entries,record,data,runner)
        self.assertEqual(len(result['cases']),1)
        self.assertEqual({entry['key'] for entry in result['cases'][0]['entries']},
                         {keys['.7z'],keys['.rar123'],keys['.third']})
        self.assertNotIn(keys['.unrelated'],{entry['key'] for entry in result['cases'][0]['entries']})

    def test_investigation_missing_tracking_and_catalog_reports_uncertainty(self):
        runner=Path('/tmp/catalog.py')
        entries,_,_,keys=self.make_data(runner)
        entries[keys['.7z']]['label']='.rar123'
        result=repair.investigate_entries(entries,None,None,runner)
        self.assertTrue(result['available'])
        self.assertTrue(result['cases'])
        questions=result['cases'][0]['unresolved_questions']
        self.assertIn('Detailed tracking data is unavailable.',questions)
        self.assertIn('Catalog data is unavailable.',questions)

    def test_missing_tracking_alone_does_not_create_spurious_cases(self):
        runner=Path('/tmp/catalog.py')
        entries,_,data,_=self.make_data(runner)
        result=repair.investigate_entries(entries,None,data,runner)
        self.assertEqual(result['cases'],[])
        self.assertIn('Detailed tracking data is unavailable.',result['limitations'])

    def test_investigation_uses_menu_handler_and_does_not_change_files(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; base.mkdir(); menu=Path(root)/'menu'
            entries,record,data,keys=self.make_data(base/'catalog.py')
            entries[keys['.7z']]['label']='.rar123'
            menu.write_text(menu_store.merge('{}',entries))
            record.update({'record_format':1,'history':[]})
            (base/'installation.json').write_text(json.dumps(record))
            (base/'catalog.json').write_text(json.dumps(data))
            paths=(menu,base/'installation.json',base/'catalog.json')
            before={path:path.read_bytes() for path in paths}
            with mock.patch.object(manage,'BASE',base),mock.patch.object(manage,'MENU',menu),mock.patch.object(menu_store,'retrieve',wraps=menu_store.retrieve) as retrieve:
                result=repair.investigate_entry_information(manage)
            self.assertTrue(result['cases'])
            retrieve.assert_called_once_with(menu,format='entry_pairs')
            self.assertEqual({path:path.read_bytes() for path in paths},before)

    def test_investigation_reports_duplicate_occurrences_without_assuming_duplicate_content(self):
        runner=Path('/tmp/catalog.py')
        entries,record,data,keys=self.make_data(runner)
        key=keys['.7z']; changed=copy.deepcopy(entries[key]); changed['label']='.rar123'
        pairs=[(key,entries[key]),(key,changed),(keys['.rar123'],entries[keys['.rar123']])]
        result=repair.investigate_entries(pairs,record,data,runner)
        case=next(item for item in result['cases'] if any(row['key']==key for row in item['entries']))
        self.assertEqual(sorted(row['occurrence'] for row in case['entries'] if row['key']==key),[1,2])
        self.assertTrue(any('repeated menu key' in text for text in case['possible_explanations']))
