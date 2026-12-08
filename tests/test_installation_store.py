import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import manage


class InstallationStoreTests(unittest.TestCase):
    def test_roundtrip_and_bounded_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'installation.json'
            record = {'record_format': 1, 'history': [], 'menu_entries': {'example': {'role': 'root'}}}
            for number in range(60):
                manage.add_history(record, {'number': number})
            manage.write_record(path, record)
            saved = manage.load_record(path)
            self.assertEqual(saved, record)
            self.assertEqual(len(saved['history']), 50)
            self.assertEqual(saved['history'][0]['number'], 10)

    def test_rejects_unknown_format_and_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'record'
            path.write_text(json.dumps({'record_format': 999}))
            with self.assertRaises(ValueError):
                manage.load_record(path)
            link = Path(directory) / 'link'
            link.symlink_to(path)
            with self.assertRaises(ValueError):
                manage.write_record(link, {'record_format': 1})
            self.assertEqual(json.loads(path.read_text())['record_format'], 999)
