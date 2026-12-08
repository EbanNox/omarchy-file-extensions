import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import manage
import repair


class TransactionTests(unittest.TestCase):
    def test_interrupted_operation_restores_original_and_removes_new_file(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; menu=Path(root)/'menu'; helper=base/'helper'
            menu.write_bytes(b'old')
            targets={'menu':menu,'helper':helper}
            tx=manage.Transaction(base,targets,'install')
            tx.write('menu',b'new'); tx.write('helper',b'created')
            tx.close()
            self.assertTrue(repair.recover_operation(manage,base,targets))
            self.assertEqual(menu.read_bytes(),b'old')
            self.assertFalse(helper.exists())
            self.assertFalse((base/'operation.json').exists())

    def test_recovery_refuses_external_change_without_restoring_other_files(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; first=Path(root)/'first'; second=Path(root)/'second'
            first.write_bytes(b'one'); second.write_bytes(b'two')
            targets={'first':first,'second':second}
            tx=manage.Transaction(base,targets,'install')
            tx.write('first',b'new-one'); tx.write('second',b'new-two')
            tx.close()
            first.write_bytes(b'external')
            with self.assertRaises(RuntimeError): repair.recover_operation(manage,base,targets)
            self.assertEqual(second.read_bytes(),b'new-two')
            self.assertEqual(first.read_bytes(),b'external')
            self.assertTrue((base/'operation.json').exists())

    def test_pending_change_not_yet_applied_is_safe_to_recover(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; path=Path(root)/'file'; path.write_bytes(b'old')
            tx=manage.Transaction(base,{'file':path},'install')
            tx.write('file',b'new')
            tx.close()
            path.write_bytes(b'old')
            repair.recover_operation(manage,base,{'file':path})
            self.assertEqual(path.read_bytes(),b'old')

    def test_write_refuses_change_since_menu_inspection(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; path=Path(root)/'menu'; path.write_bytes(b'changed')
            tx=manage.Transaction(base,{'menu':path},'install')
            with self.assertRaises(RuntimeError): tx.write('menu',b'ours',expected=b'previous')
            self.assertEqual(path.read_bytes(),b'changed')
            tx.close()
            repair.recover_operation(manage,base,{'menu':path})

    def test_second_operation_cannot_take_active_lock(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root)/'data'; path=Path(root)/'menu'
            tx=manage.Transaction(base,{'menu':path},'install')
            with self.assertRaises(RuntimeError): manage.Transaction(base,{'menu':path},'install')
            tx.close()
            repair.recover_operation(manage,base,{'menu':path})
