from tests.support import WorkbenchCase


class SetupTests(WorkbenchCase):
    def test_preview_then_activate(self):
        rig = self.rig
        self.assertEqual(rig.calibrate(lower=20, upper=80), {'lamp': 'L1', 'lower': 20, 'upper': 80})
        preview = rig.preview()
        self.assertTrue(preview['valid'])
        self.assertEqual(preview['targets'], [{'lamp': 'L1', 'requested': 80, 'expected_base': 80, 'error': None}])
        self.assertEqual(rig.current(), {'lamp': 'L1', 'status': 'inactive'})
        self.assertEqual(rig.history(status=404)['error']['code'], 'unknown_session')
        source = rig.activate()['source']
        self.assertEqual(source['targets'], {'L1': 80})
        self.assertEqual(source['receipts']['L1']['sequence'], 1)
        self.assertEqual(rig.current()['base'], 80)
        self.assertEqual(rig.history()['revision'], 'r1')

    def test_preview_of_new_target_preserves_live_state(self):
        rig = self.rig
        rig.prepare()
        before = rig.current()
        history = rig.history()
        rig.draft('dim', {'L1': 40})
        for _ in range(2):
            self.assertEqual(rig.preview('dim')['targets'][0]['expected_base'], 40)
            self.assertEqual(rig.current(), before)
            self.assertEqual(rig.history(), history)
        self.assertEqual(rig.history('late', status=404)['error']['code'], 'unknown_session')
        rig.activate('late', 'dim')
        self.assertEqual(rig.current()['brightness'], 40)
        self.assertEqual(rig.current()['sequence'], 2)

    def test_fixture_binding_and_diagnostics(self):
        rig = self.rig
        rig.calibrate(lower=40, upper=80)
        rig.draft('mixed', {'L1': 40, 'L2': 55})
        preview = rig.preview('mixed')
        self.assertFalse(preview['valid'])
        self.assertEqual([row['expected_base'] for row in preview['targets']], [40, None])
        self.assertEqual([row['error'] for row in preview['targets']], [None, 'fixture_not_calibrated'])
        self.assertEqual(rig.activate(revision='mixed', status=422)['error']['details'], preview['targets'])
        self.assertEqual([rig.current(lamp)['status'] for lamp in ('L1', 'L2')], ['inactive', 'inactive'])
        rig.draft('bad', {'L1': True, 'unknown': 60})
        self.assertEqual([row['error'] for row in rig.preview('bad')['targets']], ['base_not_integer', 'unknown_fixture'])
        self.assertEqual(rig.calibrate('unknown', status=404)['error']['code'], 'unknown_fixture')
        self.assertEqual(rig.preview('missing', status=404)['error']['code'], 'unknown_revision')

    def test_activation_revalidates_entire_plan(self):
        rig = self.rig
        rig.prepare()
        rig.calibrate('L2', 5, 90)
        rig.draft('pair', {'L1': 35, 'L2': 90})
        self.assertTrue(rig.preview('pair')['valid'])
        before = rig.current()
        rig.calibrate('L2', 5, 89)
        failure = rig.activate('pair-rehearsal', 'pair', status=422)['error']
        self.assertEqual(failure['code'], 'scene_preflight_failed')
        self.assertEqual(failure['details'][1]['error'], 'outside_calibrated_range')
        self.assertEqual(rig.current(), before)
        self.assertEqual(rig.current('L2')['status'], 'inactive')
        self.assertEqual(rig.history('pair-rehearsal', status=404)['error']['code'], 'unknown_session')
        for lower, upper in ((50, 40), (0, 101), (False, 89), (5, 89.0)):
            with self.subTest(lower=lower, upper=upper):
                self.assertEqual(rig.calibrate('L2', lower, upper, status=400)['error']['code'], 'invalid_calibration')
        self.assertEqual(rig.preview('pair')['targets'][1]['error'], 'outside_calibrated_range')

    def test_immutable_revision_and_selected_origin(self):
        rig = self.rig
        rig.calibrate()
        original = rig.draft('selected', {'L1': 40})
        self.assertEqual(rig.preview('selected')['targets'][0]['expected_base'], 40)
        rig.draft('newer', {'L1': 65})
        self.assertEqual(rig.draft('selected', {'L1': 40}), original)
        self.assertEqual(rig.draft('selected', {'L1': 40.0}, status=409)['error']['code'], 'revision_conflict')
        source = rig.activate(revision='selected')['source']
        self.assertEqual((source['revision'], source['targets']['L1']), ('selected', 40))
        self.assertEqual(rig.history()['timeline'][0]['revision'], 'selected')
        self.assertEqual(rig.current()['brightness'], 40)

    def test_valid_multi_lamp_activation_and_replay(self):
        rig = self.rig
        rig.calibrate()
        rig.calibrate('L2', 20, 70)
        rig.draft('pair', {'L2': 20, 'L1': 50})
        first = rig.activate(revision='pair')
        self.assertEqual(first['source']['targets'], {'L1': 50, 'L2': 20})
        self.assertEqual([rig.current(lamp)['sequence'] for lamp in ('L1', 'L2')], [1, 1])
        self.assertEqual(rig.activate(revision='pair'), first)
        self.assertEqual(rig.activate(revision='r1', status=409)['error']['code'], 'session_conflict')
        self.assertEqual([len(rig.history(lamp=lamp)['timeline']) for lamp in ('L1', 'L2')], [1, 1])
