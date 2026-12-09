import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import menu_store
import repair

class MenuTests(unittest.TestCase):
    def test_parser_preserves_punctuation_and_comment_text_inside_strings(self):
        raw='''{
          "other": {
            "label": "hello, }",
            "description": "a, ] and https://example.com/a//b",
            "quoted": "escaped \\\" // still text, }",
          }, // actual comment
        }'''
        data=menu_store.parse(raw)
        self.assertEqual(data['other']['label'],'hello, }')
        self.assertEqual(data['other']['description'],'a, ] and https://example.com/a//b')
        self.assertEqual(data['other']['quoted'],'escaped " // still text, }')
    def test_retrieve_menu_in_requested_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'menu.jsonc'
            original='{\n  // comment\n  "other": {}\n}\n'
            path.write_text(original)
            self.assertEqual(menu_store.retrieve(path),original)
            self.assertEqual(menu_store.retrieve(path,format='bytes'),original.encode())
            self.assertEqual(menu_store.retrieve(path,format='entries'),{'other':{}})
            self.assertIsNone(menu_store.retrieve(Path(directory)/'absent'))
            with self.assertRaises(ValueError): menu_store.retrieve(path,format='other')
            link=Path(directory)/'link'; link.symlink_to(path)
            with self.assertRaises(ValueError): menu_store.retrieve(link)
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
    def test_duplicate_keys_are_rejected(self):
        with self.assertRaises(ValueError): menu_store.parse('{"other": {}, "other": {}}')
    def test_nested_foreign_section_is_not_removed(self):
        raw='{\n'+menu_store.START+'  // BEGIN another-extension\n  // END another-extension\n'+menu_store.END+'}\n'
        with self.assertRaises(ValueError): menu_store.clean(raw)
    def test_missing_end_marker_proposal_preserves_edited_entry_and_other_rows(self):
        entries={menu_store.PREFIX:{'label':'Edited'},menu_store.PREFIX+'.refresh':{'label':'Refresh'}}
        raw=menu_store.merge('{\n  "other": {"label":"Keep"}\n}\n',entries).replace(menu_store.END,'')
        proposal=repair.missing_end_proposal(raw,dict.fromkeys(entries,'fingerprint'))
        self.assertIsNotNone(proposal)
        repaired,last=proposal
        self.assertEqual(last,menu_store.PREFIX+'.refresh')
        self.assertEqual(repaired.replace(menu_store.END,''),raw)
        self.assertEqual(menu_store.parse(repaired)[menu_store.PREFIX]['label'],'Edited')
        self.assertIn('other',menu_store.parse(menu_store.clean(repaired)[0]))
    def test_missing_end_marker_refuses_untracked_project_entry(self):
        entries={menu_store.PREFIX:{},menu_store.PREFIX+'.custom':{}}
        raw=menu_store.merge('{}',entries).replace(menu_store.END,'')
        self.assertIsNone(repair.missing_end_proposal(raw,{menu_store.PREFIX:'x'}))
    def test_missing_end_marker_refuses_nested_marker_and_missing_record(self):
        entries={menu_store.PREFIX:{},menu_store.PREFIX+'.refresh':{}}
        raw=menu_store.merge('{}',entries).replace(menu_store.END,'')
        raw=raw.replace('  "'+menu_store.PREFIX+'.refresh"','  // BEGIN another-extension\n  "'+menu_store.PREFIX+'.refresh"')
        self.assertIsNone(repair.missing_end_proposal(raw,dict.fromkeys(entries,'x')))
        self.assertIsNone(repair.missing_end_proposal(raw,None))
    def test_missing_begin_marker_proposal_preserves_edits_and_other_rows(self):
        entries={menu_store.PREFIX:{'label':'Edited'},menu_store.PREFIX+'.refresh':{'label':'Refresh'}}
        raw=menu_store.merge('{\n  "other": {}\n}\n',entries).replace(menu_store.START,'')
        proposal=repair.missing_begin_proposal(raw,dict.fromkeys(entries,'old'))
        self.assertIsNotNone(proposal)
        repaired,first=proposal
        self.assertEqual(first,menu_store.PREFIX)
        self.assertEqual(repaired.replace(menu_store.START,''),raw)
        self.assertEqual(menu_store.parse(repaired)[menu_store.PREFIX]['label'],'Edited')
        self.assertIn('other',menu_store.parse(menu_store.clean(repaired)[0]))
    def test_missing_begin_marker_declines_untracked_and_missing_inventory(self):
        entries={menu_store.PREFIX:{},menu_store.PREFIX+'.custom':{}}
        raw=menu_store.merge('{}',entries).replace(menu_store.START,'')
        self.assertIsNone(repair.missing_begin_proposal(raw,{menu_store.PREFIX:'old'}))
        self.assertIsNone(repair.missing_begin_proposal(raw,None))
    def test_missing_begin_marker_declines_nested_marker_or_moved_end(self):
        entries={menu_store.PREFIX:{},menu_store.PREFIX+'.refresh':{}}
        raw=menu_store.merge('{}',entries).replace(menu_store.START,'')
        nested=raw.replace('  "'+menu_store.PREFIX+'.refresh"','  // BEGIN another-extension\n  "'+menu_store.PREFIX+'.refresh"')
        self.assertIsNone(repair.missing_begin_proposal(nested,dict.fromkeys(entries,'old')))
        moved=raw.replace(menu_store.END,'\n'+menu_store.END)
        self.assertIsNone(repair.missing_begin_proposal(moved,dict.fromkeys(entries,'old')))
        wrapped=raw.replace('  "'+menu_store.PREFIX+'"','  // BEGIN another-extension\n  "'+menu_store.PREFIX+'"')
        self.assertIsNone(repair.missing_begin_proposal(wrapped,dict.fromkeys(entries,'old')))
    def test_both_missing_proposal_preserves_edits_and_unrelated_entries(self):
        entries={menu_store.PREFIX:{'label':'Edited'},menu_store.PREFIX+'.refresh':{'label':'Refresh'}}
        raw=menu_store.merge('{\n  "other": {}\n}\n',entries).replace(menu_store.START,'').replace(menu_store.END,'')
        proposed,first,last=repair.missing_both_proposal(raw,dict.fromkeys(entries,'old'))
        self.assertEqual((first,last),(menu_store.PREFIX,menu_store.PREFIX+'.refresh'))
        self.assertEqual(proposed.replace(menu_store.START,'').replace(menu_store.END,''),raw)
        self.assertEqual(menu_store.parse(proposed)[menu_store.PREFIX]['label'],'Edited')
        self.assertIn('other',menu_store.parse(menu_store.clean(proposed)[0]))
    def test_both_missing_refuses_unknown_and_nested_entries(self):
        entries={menu_store.PREFIX:{},menu_store.PREFIX+'.custom':{}}
        raw=menu_store.merge('{}',entries).replace(menu_store.START,'').replace(menu_store.END,'')
        self.assertIsNone(repair.missing_both_proposal(raw,None))
        self.assertIsNone(repair.missing_both_proposal(raw,{menu_store.PREFIX:'old'}))
        nested=raw.replace('  "'+menu_store.PREFIX+'.custom"','  // BEGIN another-extension\n  "'+menu_store.PREFIX+'.custom"')
        self.assertIsNone(repair.missing_both_proposal(nested,dict.fromkeys(entries,'old')))
    def test_adjacent_duplicate_marker_proposals_preserve_section(self):
        original=menu_store.merge('{"other":{}}',{menu_store.PREFIX:{'label':'Edited'}})
        for marker,label in ((menu_store.START,'begin'),(menu_store.END,'end')):
            broken=original.replace(marker,marker+marker)
            self.assertEqual(repair.duplicate_marker_proposal(broken),(original,label))
    def test_duplicate_marker_repair_declines_ambiguous_or_invalid_cases(self):
        original=menu_store.merge('{}',{menu_store.PREFIX:{}})
        separated=original.replace(menu_store.START,menu_store.START+'  // unrelated comment\n'+menu_store.START)
        self.assertIsNone(repair.duplicate_marker_proposal(separated))
        duplicate_sections=original.replace(menu_store.START,menu_store.START+menu_store.START).replace(menu_store.END,menu_store.END+menu_store.END)
        self.assertIsNone(repair.duplicate_marker_proposal(duplicate_sections))
        malformed=original.replace(menu_store.START,menu_store.START+menu_store.START)+' broken'
        self.assertIsNone(repair.duplicate_marker_proposal(malformed))
    def test_duplicate_exact_sections_remove_second_with_separator_difference(self):
        body='  "'+menu_store.PREFIX+'": {"label":"Edited"}'
        first=menu_store.START+body+',\n'+menu_store.END
        second=menu_store.START+body+'\n'+menu_store.END
        raw='{\n'+first+'\n'+second+'}\n'
        proposed=repair.duplicate_section_proposal(raw)
        self.assertIsNotNone(proposed)
        self.assertEqual(proposed.count(menu_store.START),1)
        self.assertEqual(menu_store.parse(proposed)[menu_store.PREFIX]['label'],'Edited')
    def test_duplicate_exact_sections_keep_other_entries_and_comments(self):
        body='  // User comment\n  "'+menu_store.PREFIX+'": {}'
        section=menu_store.START+body+',\n'+menu_store.END
        raw='{\n'+section+'\n  // Between sections\n'+section+'  "other": {}\n}\n'
        proposed=repair.duplicate_section_proposal(raw)
        self.assertIsNotNone(proposed)
        self.assertIn('// Between sections',proposed)
        self.assertEqual(proposed.count('// User comment'),1)
        self.assertIn('other',menu_store.parse(proposed))
    def test_duplicate_sections_refuse_different_or_overlapping_content(self):
        body='  "'+menu_store.PREFIX+'": {}'
        first=menu_store.START+body+',\n'+menu_store.END
        for extra in ('  // different comment\n','  // BEGIN another-extension\n'):
            second=menu_store.START+extra+body+'\n'+menu_store.END
            self.assertIsNone(repair.duplicate_section_proposal('{\n'+first+second+'}\n'))

if __name__=='__main__': unittest.main()
