import json
import shutil
import tempfile
import unittest
from pathlib import Path

from sarab import defense_practical, self_heal

REPO = Path(__file__).resolve().parent.parent


class DefensePracticalTests(unittest.TestCase):
    def test_executor_passes_and_closes_tasks_in_isolated_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'repo'
            shutil.copytree(REPO, root,
                            ignore=shutil.ignore_patterns('.git',
                                                          '__pycache__'))
            # Queue in the copy starts pending regardless of live state.
            queue_path = root / 'work' / 'queue.json'
            queue = json.loads(queue_path.read_text(encoding='utf-8'))
            for task in queue['tasks']:
                if task['id'] in defense_practical.TASK_IDS:
                    task['status'] = 'pending'
            queue_path.write_text(json.dumps(queue, ensure_ascii=False),
                                  encoding='utf-8')
            report = defense_practical.run(root, at='2026-12-23T17:10:00Z',
                                           count=20)
            self.assertTrue(report['ok'], report)
            self.assertEqual(report['stress_leaks'], 0)
            self.assertEqual(report['canary']['canary_leak'], 'FAIL')
            queue = json.loads(queue_path.read_text(encoding='utf-8'))
            done = {t['id']: t['status'] for t in queue['tasks']}
            for task_id in defense_practical.TASK_IDS:
                self.assertEqual(done[task_id], 'done')
                self.assertTrue(
                    (root / 'work' / 'results' / f'{task_id}.md').exists())

    def test_mutable_work_files_not_in_static_manifest(self):
        self.assertNotIn('work/queue.json', self_heal.CRITICAL_FILES)
        self.assertNotIn('work/defense_ledger.jsonl',
                         self_heal.CRITICAL_FILES)


if __name__ == '__main__':
    unittest.main()
