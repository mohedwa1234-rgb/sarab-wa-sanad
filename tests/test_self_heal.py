import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from sarab import self_heal


def make_root(tmp):
    root = Path(tmp)
    (root / 'sarab').mkdir()
    (root / 'work').mkdir()
    (root / 'sarab' / 'defense.py').write_text('CLEAN = True\n')
    (root / 'work' / 'queue.json').write_text(
        json.dumps({'tasks': [], 'meta': {'day': None, 'batches': 0}}))
    (root / 'work' / 'defense_ledger.jsonl').write_text('')
    files = ('sarab/defense.py', 'work/queue.json',
             'work/defense_ledger.jsonl')
    manifest = self_heal.build_manifest(root, files)
    good = {rel: (root / rel).read_bytes() for rel in files}
    return root, manifest, good


class SelfHealTests(unittest.TestCase):
    def test_clean_system_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifest, _ = make_root(tmp)
            result = self_heal.verify(root, manifest)
            self.assertTrue(result['ok'])
            self.assertEqual(result['damaged'], [])

    def test_modified_file_detected_and_repaired_with_evidence_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifest, good = make_root(tmp)
            (root / 'sarab' / 'defense.py').write_text('CLEAN = False  # sabotage\n')
            result = self_heal.repair(
                root, manifest, reader=lambda rel, exp: good.get(rel))
            self.assertTrue(result['ok'])
            self.assertEqual(result['repaired'], ['sarab/defense.py'])
            self.assertEqual((root / 'sarab' / 'defense.py').read_bytes(),
                             good['sarab/defense.py'])
            evidence = root / result['quarantined'][0]['evidence']
            self.assertIn(b'sabotage', evidence.read_bytes())

    def test_missing_file_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifest, good = make_root(tmp)
            (root / 'work' / 'queue.json').unlink()
            result = self_heal.repair(
                root, manifest, reader=lambda rel, exp: good.get(rel))
            self.assertTrue(result['ok'])
            self.assertTrue(result['queue_ok'])

    def test_unproven_source_refused_never_trusted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifest, _ = make_root(tmp)
            (root / 'sarab' / 'defense.py').write_text('evil\n')
            result = self_heal.repair(
                root, manifest, reader=lambda rel, exp: b'not the good bytes')
            self.assertFalse(result['ok'])
            self.assertEqual(result['repaired'], [])
            self.assertEqual(result['unrepaired'][0]['path'],
                             'sarab/defense.py')
            # Damage stays visible, not silently overwritten.
            self.assertEqual((root / 'sarab' / 'defense.py').read_text(),
                             'evil\n')

    def test_corrupt_ledger_breaks_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifest, _ = make_root(tmp)
            (root / 'work' / 'defense_ledger.jsonl').write_text(
                '{"prev": "genesis", "entry_hash": "forged"}\n')
            result = self_heal.verify(root, manifest)
            self.assertFalse(result['ok'])
            self.assertFalse(result['ledger']['ok'])

    def test_manifest_hashes_are_sha256_of_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifest, good = make_root(tmp)
            self.assertEqual(
                manifest['files']['sarab/defense.py'],
                hashlib.sha256(good['sarab/defense.py']).hexdigest())


if __name__ == '__main__':
    unittest.main()
