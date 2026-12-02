from tempfile import TemporaryDirectory
import unittest

from adoption_fixture import AdoptionRehearsal, prepare
from desk.http import serve_workbench
from tests.support import running, scenario


class AdoptionCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(AdoptionRehearsal(directory))


class OnsiteRehearsal(AdoptionRehearsal):
    def open_desk(self):
        server = serve_workbench(self.desk_database, self.relay_url, 0, adoption_policy='onsite')
        self.desk_url = self.workbench.enter_context(running(server))


class AdoptionHappyPathTests(AdoptionCase):
    def test_fixed_adoption_consumes_fill_and_checks_out_revision(self):
        rig = self.rig
        prepare(rig)
        self.assertEqual(rig.adoption_policy(), {'policy': 'fixed'})
        before = rig.current()
        self.assertEqual((before['base'], before['brightness'], before['active']),
                         (60, 100, {'A': 10, 'B': 40}))

        result = rig.adopt('adopt-a', 'A')
        self.assertEqual(result['status'], 'applied')
        self.assertEqual(result['policy'], 'fixed')
        self.assertEqual((result['lamp'], result['scene'], result['revision'], result['adjustment_id']),
                         ('L1', 'opening', 'r2', 'A'))
        receipt = result['receipt']
        self.assertEqual(receipt['kind'], 'adopt')
        self.assertEqual(receipt['scope'], 'desk')
        self.assertEqual(receipt['parameters'], {'adjustment_id': 'A'})
        self.assertEqual(receipt['base'], 70)
        self.assertEqual(receipt['brightness'], 100)
        self.assertEqual((receipt['session'], receipt['scene'], receipt['revision']),
                         ('S', 'opening', 'warmup'))

        current = rig.current()
        self.assertEqual((current['base'], current['active'], current['brightness']),
                         (70, {'B': 40}, 100))
        self.assertEqual(rig.preview('r2')['targets'][0]['expected_base'], 70)

        timeline = rig.history('S')['timeline']
        self.assertEqual([entry['kind'] for entry in timeline],
                         ['activate', 'adjust', 'adjust', 'adopt'])
        self.assertEqual(timeline[-1]['revision'], 'warmup')
        self.assertEqual(rig.withdraw('remove-b', 'B')['receipt']['brightness'], 70)

        # raw unclipped total keeps the non-adopted fill; only A's precise increment moved into base
        self.assertEqual(rig.adopt('adopt-a', 'A'), result)
        scenario(
            'adoption.fixed',
            {'base': 60, 'A': 10, 'B': 40, 'revision': 'opening/r2'},
            {'receipt_base': 70, 'shown': 100, 'remaining': {'B': 40}, 'preview_base': 70},
            {'receipt_base': receipt['base'], 'shown': current['brightness'],
             'remaining': current['active'],
             'preview_base': rig.preview('r2')['targets'][0]['expected_base']},
            {'shift_actions': ['activate', 'adjust', 'adjust', 'adopt']},
            {'shift_actions': [entry['kind'] for entry in timeline]},
            ['desk/adoptions.py', 'lamp/apply.py', 'scenes/records.py', 'review/timeline.py'],
            'Adopting A folds its +10 into base 70, keeps B, clips the displayed total at 100',
        )

    def test_replay_with_different_parameters_conflicts(self):
        rig = self.rig
        prepare(rig)
        first = rig.adopt('adopt-a', 'A')
        self.assertEqual(rig.adopt('adopt-a', 'A'), first)
        conflict = rig.adopt('adopt-a', 'B', status=409)
        self.assertEqual(conflict['error']['code'], 'request_conflict')
        self.assertEqual(rig.adoption('adopt-a'), first)
        self.assertEqual([entry['kind'] for entry in rig.history('S')['timeline']].count('adopt'), 1)


class PendingRevisionTests(AdoptionCase):
    def test_reserved_revision_blocks_drafts_preview_and_activation(self):
        rig = self.rig
        prepare(rig)
        rig.lose_lamp_post('before', path='/_lamp/desk-action')
        pending = rig.adopt('adopt-a', 'A', status=202)
        self.assertEqual(pending['status'], 'pending')
        self.assertNotIn('receipt', pending)
        self.assertEqual(rig.adoption('adopt-a', status=202), pending)

        actions = rig.lamp('GET', '/_lamp/history', session='S', lamp='L1')['actions']
        self.assertNotIn('adopt', [entry['kind'] for entry in actions])

        self.assertEqual(rig.preview('r2', status=404)['error']['code'], 'unknown_revision')
        self.assertEqual(rig.activate('later', 'r2', scene='opening', status=404)['error']['code'],
                         'unknown_revision')
        for targets in ({'L1': 70}, {'L1': 60}):
            with self.subTest(targets=targets):
                self.assertEqual(rig.draft('r2', targets, status=409)['error']['code'],
                                 'revision_conflict')
        self.assertEqual(
            rig.adopt('adopt-other', 'A', status=409)['error']['code'], 'revision_conflict',
        )

    def test_fixed_policy_rejects_when_base_moved_and_releases_revision(self):
        rig = self.rig
        prepare(rig)
        rig.lose_lamp_post('before', path='/_lamp/desk-action')
        self.assertEqual(rig.adopt('adopt-a', 'A', status=202)['status'], 'pending')
        rig.base('manual-65', 65)
        rejected = rig.adopt('adopt-a', 'A', status=409)
        self.assertEqual((rejected['status'], rejected['error']['code']),
                         ('rejected', 'adoption_base_changed'))
        self.assertNotIn('receipt', rejected)
        self.assertEqual(rig.adoption('adopt-a', status=409), rejected)
        self.assertEqual(rig.draft('r2', {'L1': 60})['revision'], 'r2')
        self.assertEqual(rig.current()['active'], {'A': 10, 'B': 40})


class OnsitePolicyTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(OnsiteRehearsal(directory))

    def test_onsite_adopts_current_base_plus_delta_inside_interval(self):
        rig = self.rig
        prepare(rig)
        self.assertEqual(rig.adoption_policy(), {'policy': 'onsite'})
        rig.lose_lamp_post('before', path='/_lamp/desk-action')
        self.assertEqual(rig.adopt('adopt-a', 'A', status=202)['status'], 'pending')
        rig.base('manual-65', 65)
        applied = rig.adopt('adopt-a', 'A')
        self.assertEqual(applied['policy'], 'onsite')
        self.assertEqual(applied['receipt']['base'], 75)
        self.assertEqual((rig.current()['base'], rig.current()['active']), (75, {'B': 40}))
        self.assertEqual(rig.preview('r2')['targets'][0]['expected_base'], 75)

    def test_value_outside_interval_rejects_under_onsite(self):
        rig = self.rig
        prepare(rig)
        rig.base('manual-75', 75)
        rejected = rig.adopt('adopt-a', 'A', status=409)
        self.assertEqual(rejected['error']['code'], 'adoption_out_of_range')
        self.assertEqual(rig.adoption('adopt-a', status=409), rejected)
        self.assertEqual(rig.draft('r2', {'L1': 70})['revision'], 'r2')
        self.assertEqual(rig.current()['active'], {'A': 10, 'B': 40})


class RejectionConditionTests(AdoptionCase):
    def test_withdrawn_adjustment_is_rejected(self):
        rig = self.rig
        prepare(rig)
        rig.lose_lamp_post('before', path='/_lamp/desk-action')
        self.assertEqual(rig.adopt('adopt-a', 'A', status=202)['status'], 'pending')
        rig.withdraw('pull-a', 'A')
        rejected = rig.adopt('adopt-a', 'A', status=409)
        self.assertEqual(rejected['error']['code'], 'adjustment_not_active')
        self.assertEqual(rig.adoption('adopt-a', status=409), rejected)
        self.assertEqual(rig.draft('r2', {'L1': 70})['revision'], 'r2')

    def test_session_change_is_rejected(self):
        rig = self.rig
        prepare(rig)
        rig.draft('next', {'L1': 50})
        rig.lose_lamp_post('before', path='/_lamp/desk-action')
        self.assertEqual(rig.adopt('adopt-a', 'A', status=202)['status'], 'pending')
        rig.activate('T', 'next')
        rejected = rig.adopt('adopt-a', 'A', status=409)
        self.assertEqual(rejected['error']['code'], 'session_changed')

    def test_invalid_requests_and_unknown_references(self):
        rig = self.rig
        prepare(rig)
        valid = {'request_id': 'x', 'lamp': 'L1', 'session': 'S', 'adjustment_id': 'A',
                 'seen_base': 60, 'lower': 70, 'upper': 80, 'revision': 'r9'}
        for field, value, code in (
            ('lower', 81, 'invalid_adoption_interval'),
            ('upper', 69, 'invalid_adoption_interval'),
            ('seen_base', 101, 'invalid_base'),
            ('seen_base', 60.0, 'invalid_base'),
        ):
            with self.subTest(field=field):
                body = dict(valid, **{field: value})
                self.assertEqual(rig.desk('POST', '/adoptions', data=body, status=400)['error']['code'], code)
        self.assertEqual(rig.adopt('x', 'A', lamp='L9', revision='r9', status=404)['error']['code'],
                         'unknown_fixture')
        self.assertEqual(rig.adopt('x', 'A', session='nope', revision='r9', status=404)['error']['code'],
                         'unknown_session')
        self.assertEqual(rig.adopt('x', 'Z', revision='r9', status=404)['error']['code'],
                         'unknown_adjustment')
        self.assertEqual(rig.adoption('missing', status=404)['error']['code'], 'unknown_request')

    def test_interval_must_fit_calibrated_range_at_acceptance(self):
        rig = self.rig
        prepare(rig)
        rig.calibrate('L1', 20, 75)
        rejected = rig.adopt('x', 'A', lower=70, upper=80, status=400)
        self.assertEqual(rejected['error']['code'], 'outside_calibrated_range')
        self.assertEqual(rig.adoption('x', status=404)['error']['code'], 'unknown_request')
        # rejected acceptance leaves the revision free
        self.assertEqual(rig.draft('r2', {'L1': 70})['revision'], 'r2')


class RecoveryTests(AdoptionCase):
    def test_lost_reply_then_restart_reclaims_original_first_execution(self):
        rig = self.rig
        prepare(rig)
        rig.lose_lamp_post('after', path='/_lamp/desk-action')
        self.assertEqual(rig.adopt('adopt-a', 'A', status=202)['status'], 'pending')
        actions = rig.lamp('GET', '/_lamp/history', session='S', lamp='L1')['actions']
        self.assertIn('adopt', [entry['kind'] for entry in actions])
        self.assertEqual(rig.preview('r2', status=404)['error']['code'], 'unknown_revision')

        rig.base('manual-55', 55)
        rig.restart()
        self.assertEqual(rig.current()['base'], 55)
        recovered = rig.adoption('adopt-a')
        self.assertEqual(recovered['status'], 'applied')
        self.assertEqual(recovered['receipt']['base'], 70)
        self.assertEqual(rig.current()['base'], 55)
        self.assertEqual(rig.preview('r2')['targets'][0]['expected_base'], 70)
        self.assertEqual(rig.adopt('adopt-a', 'A'), recovered)
        timeline = rig.history('S')['timeline']
        self.assertEqual([entry['kind'] for entry in timeline].count('adopt'), 1)

    def test_request_id_namespace_is_shared_with_ordinary_actions(self):
        rig = self.rig
        prepare(rig)
        self.assertEqual(rig.adopt('adopt-a', 'A')['status'], 'applied')
        self.assertEqual(rig.adjust('adopt-a', 5, status=409)['error']['code'], 'request_conflict')
        rig.adjust('shared-id', 3)
        self.assertEqual(
            rig.adopt('shared-id', 'A', revision='r3', status=409)['error']['code'],
            'request_conflict',
        )
