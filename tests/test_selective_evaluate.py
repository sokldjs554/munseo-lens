"""Exercise the selective scoring contract on invented, independent fixtures."""
import copy
import unittest

from experiments.selective.evaluate import ARMS, FIELDS, arm_order, field_state, score


def observation(index, ref, arm, repeat, values, reread):
    return {**{k: ref[k] for k in ('id', 'document', 'family', 'quality')},
            'arm': arm, 'position': arm_order(index, repeat).index(arm), 'repeat': repeat, 'image_sha256': '0' * 64, 'elapsed_ns': repeat * 1000000,
            'prediction': {'fields': dict(zip(FIELDS, values)), 'audit': {
                'reread': reread, 'crop_ocr_calls': 2 if reread else 0, 'reason': 'test',
                'fields': {f: {'reason': 'fixture'} for f in FIELDS}}}}


def fixture():
    refs, rows = [], []
    for i, values in enumerate([('A', '2024', None), ('B', '2024', '10')]):
        for quality in ('a', 'b'):
            ref = {'id': f'{i}-{quality}', 'document': str(i), 'quality': quality, 'family': 'f',
                   'fields': dict(zip(FIELDS, values)), 'image': f'{i}-{quality}.png'}
            refs.append(ref)
            for arm in ARMS:
                prediction = (None, 'bad', '77') if i == 0 and arm == 'always' else values
                for repeat in (1, 2):
                    rows.append(observation(len(refs) - 1, ref, arm, repeat, prediction, arm == 'always'))
    return refs, rows


class SelectiveEvaluation(unittest.TestCase):
    def test_null_denominators_and_clustered_transitions(self):
        refs, rows = fixture()
        result = score(refs, rows, 2)
        a = result['groups']['overall']['always']
        self.assertEqual((a['wrong'], a['wrong_on_absent'], a['held'], a['appropriate_null']), (4, 2, 2, 0))
        self.assertEqual((a['slots'], a['exact'], a['filled'], a['fully_answerable_pages']), (12, 6, 10, 2))
        self.assertEqual((a['fully_answered_correct'], a['all_decisions_correct']), (2, 2))
        self.assertEqual((a['reread_pages'], a['timed_runs'], a['median_ms']), (4, 8, 1.5))
        b = result['groups']['overall']['selective']
        self.assertEqual((b['held'], b['appropriate_null'], b['withheld_answerable']), (2, 2, 0))
        self.assertEqual((b['fully_answered_correct'], b['all_decisions_correct']), (2, 4))
        t = result['transitions']['always_to_selective']['all_fields']
        self.assertEqual((t['wrong']['exact'], t['wrong']['appropriate_null'], t['held']['exact']), (2, 2, 2))
        p = result['paired']['always_to_selective']['wrong_per_page']
        self.assertEqual(p['delta'], -1)
        self.assertEqual(p['ci95'], [-2, 0])
        self.assertEqual(result['transactions']['0']['always']['wrong'], 4)
        self.assertEqual(result['all_views']['selective'], {'transactions': 2, 'fully_answerable_transactions': 1,
                         'all_views_fully_answered_correct': 1, 'all_views_all_decisions_correct': 2})

    def test_literal_match_and_null_semantics(self):
        self.assertEqual(field_state('03', '3'), 'wrong')
        self.assertEqual(field_state(None, '3'), 'wrong')
        self.assertEqual(field_state(None, None), 'appropriate_null')
        self.assertEqual(field_state('3', None), 'held')
        self.assertEqual(field_state('3', '3'), 'exact')

    def test_duplicate_missing_mismatched_and_unstable_repeats_fail_closed(self):
        refs, rows = fixture()
        duplicate = rows + rows[:1]
        bad_tx = copy.deepcopy(rows)
        bad_tx[0]['document'] = 'other'
        unstable = copy.deepcopy(rows)
        unstable[1]['prediction']['audit']['reason'] = 'other'
        for invalid in (duplicate, rows[1:], bad_tx, unstable):
            with self.subTest(), self.assertRaises(ValueError):
                score(refs, invalid, 2)


class CaptureAndFreeze(unittest.TestCase):
    def test_each_observation_decodes_new_pixels_and_rotates_arms(self):
        import gzip
        import json
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        from PIL import Image
        from experiments.selective import evaluate as ev

        refs, _ = fixture()
        events = []

        class Reader:
            def __init__(self, arm):
                self.arm = arm

            def predict(self, image):
                self_outer.assertEqual(image.getpixel((0, 0)), (1, 2, 3))
                image.putpixel((0, 0), (0, 0, 0))
                events.append(self.arm)
                return observation(0, refs[0], self.arm, 1, ('A', 'B', 'C'), False)['prediction']

        self_outer = self
        with tempfile.TemporaryDirectory() as tmp, patch.object(ev, 'CORPUS', Path(tmp)):
            for ref in refs:
                Image.new('RGB', (4, 5), (1, 2, 3)).save(Path(tmp) / ref['image'])
            path = Path(tmp) / 'data.gz'
            hashes = {r['id']: ev.digest(Path(tmp) / r['image']) for r in refs}
            ev.capture(refs, hashes, 2, path, {arm: Reader(arm) for arm in ARMS})
            with gzip.open(path, 'rt') as stream:
                observed = [json.loads(line) for line in stream]
            self.assertEqual(events, [arm for r in (1, 2) for i in range(len(refs)) for arm in arm_order(i, r)])
            self.assertEqual(ev.from_log(path, refs, hashes, 2)['groups']['overall']['baseline']['timed_runs'], 8)
            observed[0]['image_sha256'] = 'different'
            with self.assertRaisesRegex(ValueError, 'Input hash changed'):
                score(refs, observed, 2, hashes)

    def test_refuses_mutated_frozen_inputs_and_uncommitted_freeze(self):
        import json
        from pathlib import Path
        import subprocess
        import tempfile
        from unittest.mock import patch
        from experiments.selective import evaluate as ev

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            here = root / 'experiments/selective'
            corpus = here / 'corpus'
            corpus.mkdir(parents=True)
            freeze = here / 'freeze.json'
            test = corpus / 'test.json'
            refs, _ = fixture()
            test.write_text(json.dumps(refs))
            tracked = [test, here / 'protocol.md', here / 'policy.py', here / 'evaluate.py']
            for p in tracked[1:]:
                p.write_text('fixture')
            for ref in refs:
                path = corpus / ref['image']
                path.write_text(ref['id'])
                tracked.append(path)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, stderr=subprocess.DEVNULL)
            git('init')
            git('add', '.')
            git('-c', 'user.email=test@example.org', '-c', 'user.name=test', 'commit', '-qm', 'inputs')
            commit = git('rev-parse', 'HEAD').decode().strip()
            freeze.write_text(json.dumps({'files': {str(p.relative_to(root)): ev.digest(p) for p in tracked},
                                         'policy_commit': commit, 'corpus_commit': commit}))
            git('add', '.')
            git('-c', 'user.email=test@example.org', '-c', 'user.name=test', 'commit', '-qm', 'freeze')
            with patch.multiple(ev, ROOT=root, HERE=here, CORPUS=corpus, FREEZE=freeze, __file__=str(here / 'evaluate.py')):
                self.assertEqual(ev.verify_lock()[0], refs)
                tracked[-1].write_text('changed bytes')
                with self.assertRaisesRegex(ValueError, 'Frozen file mismatch'):
                    ev.verify_lock()
                freeze.write_text('{}')
                with self.assertRaisesRegex(ValueError, 'committed HEAD'):
                    ev.verify_lock()
