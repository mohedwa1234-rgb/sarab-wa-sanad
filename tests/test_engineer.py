"""حلقة المهندس العام: أي مجال، معيار معيار، إصلاح وتعلم."""
import json
import tempfile
import unittest
from pathlib import Path

from sarab import engineer


class ReadTaskTest(unittest.TestCase):
    def test_ready_with_clear_criteria(self):
        spec = engineer.read_task({
            'title': 'وكيل هندسي', 'domain': 'engineering',
            'criteria': ['يحل مهمة هندسية واحدة صح',
                         'يرجع النتيجة بصيغة JSON']})
        self.assertTrue(spec['ready'])
        self.assertEqual(spec['domain'], 'engineering')

    def test_no_criteria_not_ready(self):
        spec = engineer.read_task({'title': 'شيء'})
        self.assertFalse(spec['ready'])
        self.assertTrue(spec['unknowns'])

    def test_vague_criterion_flagged(self):
        spec = engineer.read_task({'title': 'x', 'criteria': ['جيد']})
        self.assertFalse(spec['ready'])


class ClassifyTest(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(engineer.classify_failure(
            'missing test evidence'), 'missing_evidence')
        self.assertEqual(engineer.classify_failure(
            'submitted late past deadline'), 'deadline')
        self.assertEqual(engineer.classify_failure('???'), 'unknown')


class LoopTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_test_fix_until_pass(self):
        attempts = []

        def builder(spec, failures):
            attempts.append([f['criterion'] for f in failures])
            return {'fixed': bool(failures)}

        def tester(delivery, criterion):
            if 'JSON' in criterion and not delivery['fixed']:
                return False, 'not JSON yet'
            return True, 'ok'

        out = engineer.run_loop(
            {'title': 'أداة صوت', 'domain': 'voice',
             'criteria': ['يكشف مشكلة الوكيل الصوتي',
                          'يرجع التقرير بصيغة JSON']},
            builder, tester, root=self.root)
        self.assertTrue(out['delivered'])
        self.assertEqual(len(out['rounds']), 2)
        # الجولة الثانية تلقت الفاشل فقط — تركيز دقيق
        self.assertEqual(attempts[1], ['يرجع التقرير بصيغة JSON'])
        self.assertEqual(out['evidence']['tests_passed'], 2)

    def test_failure_records_lesson(self):
        out = engineer.run_loop(
            {'title': 'لعبة', 'domain': 'games',
             'criteria': ['يلعب لعبة لم يرها من قبل']},
            lambda spec, failures: {},
            lambda delivery, criterion: (False, 'broken quality'),
            root=self.root, max_rounds=2)
        self.assertFalse(out['delivered'])
        log = (self.root / 'work' / 'learning_log.jsonl').read_text(
            encoding='utf-8')
        entry = json.loads(log.strip())
        self.assertIn('quality', entry['root_cause'])
        self.assertTrue(entry['exercise'])

    def test_unready_task_refused_without_building(self):
        called = []
        out = engineer.run_loop(
            {'title': 'غامض'},
            lambda spec, failures: called.append(1),
            lambda delivery, criterion: (True, 'ok'),
            root=self.root)
        self.assertFalse(out['delivered'])
        self.assertEqual(called, [])

    def test_lessons_read_before_next_task(self):
        engineer.learn_from_rejection(
            self.root, 'مهمة سابقة', 'no test evidence provided')
        lessons = engineer.relevant_lessons(self.root)
        self.assertTrue(any('دليل اختبار' in l for l in lessons))


if __name__ == '__main__':
    unittest.main()
