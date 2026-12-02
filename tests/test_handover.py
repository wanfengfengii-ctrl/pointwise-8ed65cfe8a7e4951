from tests.support import WorkbenchCase, scenario


class HandoverTests(WorkbenchCase):
    def test_actual_history_includes_unacknowledged_commit_only(self):
        rig = self.rig
        rig.prepare()
        rig.start_boosts()
        rig.base('M1', 70)
        rig.draft('preview-only', {'L1': 42})
        self.assertEqual(rig.preview('preview-only')['targets'][0]['expected_base'], 42)
        rig.base('rejected-base', 101, status=400)
        rig.lose_reply('uncommitted', 'before')
        rig.withdraw('uncommitted', 'B', status=202)
        rig.lose_reply('committed', 'after')
        rig.withdraw('committed', 'A', status=202)
        rig.base('M2', 85)
        shift = rig.history()
        entries = shift['timeline']
        self.assertEqual(shift['activation']['brightness'], 80)
        self.assertEqual([entry['sequence'] for entry in entries], [1, 2, 3, 4, 5, 6])
        self.assertEqual([entry['request_id'] for entry in entries], ['rehearsal', 'A', 'B', 'M1', 'committed', 'M2'])
        self.assertTrue(all(entry['revision'] == 'r1' and entry['session'] == 'rehearsal' for entry in entries))
        self.assertEqual(rig.request('uncommitted', status=202)['status'], 'pending')
        original = rig.request('committed')['receipt']
        scenario(
            'v8.actual_source', {'before_commit': 'uncommitted', 'after_commit': 'committed', 'later_base': 85},
            [80, 100, 100, 90, 60, 75], [entry['brightness'] for entry in entries],
            {'first_receipt': 60, 'current': 75},
            {'first_receipt': original['brightness'], 'current': rig.current()['brightness']},
            ['lamp/store.py', 'review/sessions.py', 'review/timeline.py', 'review/summary.py', 'desk/outcomes.py'],
            'Only the recorded activation, two boosts, two manual changes and one actual withdrawal reach the history',
        )

    def test_session_history_preserves_revision_and_sequence(self):
        rig = self.rig
        rig.prepare()
        rig.base('old-manual', 45)
        rig.draft('later-revision', {'L1': 70})
        rig.activate('later-session', 'later-revision')
        rig.base('new-manual', 65)
        old = rig.history()
        new = rig.history('later-session')
        self.assertEqual((old['revision'], new['revision']), ('r1', 'later-revision'))
        self.assertEqual([entry['sequence'] for entry in old['timeline']], [1, 2])
        self.assertEqual([entry['sequence'] for entry in new['timeline']], [3, 4])
        self.assertEqual([entry['brightness'] for entry in old['timeline']], [80, 45])
        self.assertEqual([entry['brightness'] for entry in new['timeline']], [70, 65])
        self.assertTrue(all(entry['session'] == 'rehearsal' and entry['revision'] == 'r1' for entry in old['timeline']))
        self.assertTrue(all(entry['session'] == 'later-session' and entry['revision'] == 'later-revision' for entry in new['timeline']))
        self.assertEqual(rig.request('old-manual', status=404)['error']['code'], 'unknown_request')
        self.assertEqual(rig.base('old-manual', 45)['session'], 'rehearsal')
        self.assertEqual(rig.current()['brightness'], 65)

    def test_unknown_shift_and_fixture_are_explicit(self):
        rig = self.rig
        rig.prepare()
        self.assertEqual(rig.history('missing', status=404)['error']['code'], 'unknown_session')
        self.assertEqual(rig.history(lamp='absent', status=404)['error']['code'], 'unknown_fixture')
        self.assertEqual(rig.history(lamp='L2', status=404)['error']['code'], 'lamp_not_in_session')
