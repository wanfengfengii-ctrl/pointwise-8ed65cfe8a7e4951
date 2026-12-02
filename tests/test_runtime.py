from tests.support import WorkbenchCase


class RuntimeTests(WorkbenchCase):
    def test_reinitialize_and_reopen_preserve_user_state(self):
        rig = self.rig
        self.assertEqual(rig.current()['status'], 'inactive')
        rig.calibrate(lower=25, upper=78)
        custom = rig.draft('user-r2', {'L1': 70})
        rig.activate(revision='user-r2')
        rig.adjust('A', 30)
        rig.adjust('B', -10)
        rig.lose_reply('W', 'after')
        self.assertEqual(rig.withdraw('W', 'A', status=202)['status'], 'pending')
        rig.base('M', 85)
        state = rig.current()
        history = rig.history()
        rig.restart()
        self.assertEqual(rig.current(), state)
        self.assertEqual(rig.history(), history)
        self.assertEqual(rig.draft('user-r2', {'L1': 70}), custom)
        sample = rig.preview()
        self.assertFalse(sample['valid'])
        self.assertEqual(sample['targets'][0]['requested'], 80)
        self.assertEqual(sample['targets'][0]['error'], 'outside_calibrated_range')
        self.assertEqual(rig.current('L2')['status'], 'inactive')
        original = rig.request('W')['receipt']
        self.assertEqual((original['brightness'], original['sequence']), (60, 4))
        self.assertEqual(rig.request('B')['receipt']['brightness'], 90)
        self.assertEqual(state['brightness'], 75)
        self.assertEqual(state['active'], {'B': -10})
        self.assertEqual(rig.withdraw('W', 'A')['receipt'], original)
        self.assertEqual(rig.current(), state)

    def test_base_and_contributions_survive_next_scene_activation(self):
        rig = self.rig
        rig.prepare()
        rig.adjust('still-live', -12)
        rig.draft('next', {'L1': 50})
        source = rig.activate('next-session', 'next')['source']
        self.assertEqual(source['receipts']['L1']['brightness'], 38)
        self.assertEqual(rig.current()['active'], {'still-live': -12})
        self.assertEqual(rig.withdraw('clear', 'still-live')['receipt']['brightness'], 50)
        self.assertEqual([row['brightness'] for row in rig.history()['timeline']], [80, 68])
        self.assertEqual([row['brightness'] for row in rig.history('next-session')['timeline']], [38, 50])
