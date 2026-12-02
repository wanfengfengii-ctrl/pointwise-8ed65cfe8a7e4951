from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory

from tests.support import Rehearsal, WorkbenchCase, scenario


class RehearsalTests(WorkbenchCase):
    def test_simple_adjust_and_withdraw(self):
        rig = self.rig
        rig.prepare(50)
        opening = rig.adjust('A', 15)
        self.assertEqual(opening['receipt']['brightness'], 65)
        self.assertEqual(rig.request('A'), opening)
        removal = rig.withdraw('W', 'A')
        self.assertEqual(removal['receipt']['brightness'], 50)
        self.assertEqual(removal['receipt']['parameters'], {'adjustment_id': 'A'})
        self.assertEqual(rig.current()['active'], {})
        self.assertEqual(rig.withdraw('unknown-target', 'missing', status=404)['error']['code'], 'unknown_adjustment')
        self.assertEqual(rig.request('unknown-target', status=404)['error']['code'], 'unknown_request')

    def test_bad_base_is_not_clipped_or_committed(self):
        rig = self.rig
        rig.prepare(50)
        self.assertEqual(rig.current()['brightness'], 50)
        before = rig.current()
        for bad in (101, -1, True, 50.0, None):
            with self.subTest(bad=bad):
                self.assertEqual(rig.base('bad', bad, status=400)['error']['code'], 'invalid_base')
                self.assertEqual(rig.current(), before)
        self.assertEqual(rig.base('bad', 50)['sequence'], before['sequence'] + 1)

    def test_offline_base_and_targeted_withdrawal_under_saturation(self):
        rig = self.rig
        rig.prepare()
        both = rig.start_boosts()['receipt']
        self.assertEqual(both['sequence'], 3)
        with rig.desk_disconnected():
            manual = rig.base('M', 70)
            self.assertEqual(rig.lamp('GET', '/current', lamp='L1')['active'], {'A': 30, 'B': -10})
        removal = rig.withdraw('W', 'A')['receipt']
        remaining = rig.current()
        end = rig.withdraw('WB', 'B')['receipt']
        self.assertEqual([manual['sequence'], removal['sequence'], end['sequence']], [4, 5, 6])
        scenario(
            'v5', {'base': 80, 'deltas': [30, -10], 'manual': 70, 'withdraw': ['A', 'B']},
            [100, 90, 60, 70], [both['brightness'], manual['brightness'], removal['brightness'], end['brightness']],
            {'remaining': {'B': -10}, 'actual_target': 'A'},
            {'remaining': remaining['active'], 'actual_target': removal['parameters']['adjustment_id']},
            ['desk/withdrawals.py', 'desk/handoff.py', 'lamp/base.py', 'lamp/apply.py', 'lamp/blend.py'],
            'Cap 80 + 30 - 10 at 100; 70 + 30 - 10 = 90; deleting only A leaves 60; deleting B leaves 70',
        )

    def test_equal_saturated_values_have_different_withdrawal_results(self):
        for base, expected_after in ((80, 70), (95, 85)):
            with self.subTest(base=base), TemporaryDirectory() as directory, Rehearsal(directory) as rig:
                rig.prepare(base)
                rig.adjust('B', -10)
                rig.adjust('A', 30)
                self.assertEqual(rig.current()['brightness'], 100)
                withdrawn = rig.withdraw('W', 'A')['receipt']
                self.assertEqual((withdrawn['brightness'], rig.current()['brightness']), (expected_after, expected_after))
                self.assertEqual(rig.current()['active'], {'B': -10})

    def test_signed_integer_contributions_and_zero_still_record_actions(self):
        rig = self.rig
        rig.prepare(40)
        huge = 10 ** 45
        self.assertEqual(rig.adjust('neg', -huge)['receipt']['brightness'], 0)
        self.assertEqual(rig.adjust('pos', huge)['receipt']['brightness'], 40)
        before = rig.current()
        zero = rig.adjust('zero', 0)['receipt']
        self.assertEqual((zero['brightness'], zero['sequence']), (40, before['sequence'] + 1))
        self.assertEqual(rig.withdraw('unpos', 'pos')['receipt']['brightness'], 0)
        self.assertEqual(rig.withdraw('unneg', 'neg')['receipt']['brightness'], 40)
        for value in (False, 1.5, None):
            with self.subTest(value=value):
                self.assertEqual(rig.adjust('invalid', value, status=400)['error']['code'], 'invalid_delta')
        self.assertEqual(rig.current()['active'], {'zero': 0})

    def test_lost_reply_after_commit_preserves_original_result(self):
        rig = self.rig
        rig.prepare()
        rig.start_boosts()
        rig.base('M', 70)
        rig.lose_reply('W', 'after')
        pending = rig.withdraw('W', 'A', status=202)
        self.assertEqual(pending['status'], 'pending')
        self.assertNotIn('receipt', pending)
        self.assertEqual(rig.current()['brightness'], 60)
        changed = rig.base('later', 85)
        recovered = rig.request('W')
        self.assertEqual(recovered['receipt']['sequence'], 5)
        self.assertEqual(changed['sequence'], 6)
        self.assertEqual(rig.withdraw('W', 'A'), recovered)
        withdrawals = [row for row in rig.history()['timeline'] if row['kind'] == 'withdraw']
        scenario(
            'v6', {'withdraw': 'A', 'reply': 'lost after commit', 'later_base': 85},
            {'target': 'A', 'brightness': 60, 'sequence': 5},
            {'target': recovered['receipt']['parameters']['adjustment_id'],
             'brightness': recovered['receipt']['brightness'], 'sequence': recovered['receipt']['sequence']},
            {'current': 75, 'withdrawals': [['W', 60, 5]]},
            {'current': rig.current()['brightness'],
             'withdrawals': [[row['request_id'], row['brightness'], row['sequence']] for row in withdrawals]},
            ['lamp/store.py', 'lamp/apply.py', 'desk/outcomes.py', 'review/lookup.py'],
            'Removal leaves 70 - 10 at the fifth commit; manual base 85 gives 75 at the sixth commit',
        )

    def test_lost_reply_before_commit_lookup_does_not_dispatch(self):
        rig = self.rig
        rig.prepare()
        rig.start_boosts()
        rig.base('M', 70)
        before = rig.current()
        rig.lose_reply('W', 'before')
        pending = rig.withdraw('W', 'A', status=202)
        self.assertNotIn('receipt', pending)
        self.assertEqual(rig.request('W', status=202), pending)
        self.assertEqual(rig.current(), before)
        self.assertEqual([row['kind'] for row in rig.history()['timeline']], ['activate', 'adjust', 'adjust', 'base'])
        first = rig.withdraw('W', 'A')
        self.assertEqual((first['receipt']['brightness'], first['receipt']['sequence']), (60, 5))
        self.assertEqual(rig.withdraw('W', 'A'), first)
        self.assertEqual(rig.current()['sequence'], 5)

    def test_open_receipt_loss_does_not_prevent_withdrawal(self):
        rig = self.rig
        rig.prepare()
        rig.lose_reply('A', 'after')
        self.assertEqual(rig.adjust('A', 30, status=202)['status'], 'pending')
        rig.adjust('B', -10)
        self.assertEqual(rig.base('M', 70)['brightness'], 90)
        self.assertEqual(rig.withdraw('W', 'A')['receipt']['brightness'], 60)
        opening = rig.request('A')['receipt']
        self.assertEqual((opening['brightness'], opening['sequence']), (100, 2))
        self.assertEqual(rig.current()['active'], {'B': -10})

    def test_replay_with_different_target_does_not_withdraw_it(self):
        rig = self.rig
        rig.prepare()
        rig.start_boosts()
        first = rig.withdraw('W', 'A')
        before = rig.current()
        self.assertEqual(rig.withdraw('W', 'B', status=409)['error']['code'], 'request_conflict')
        self.assertEqual(rig.request('W'), first)
        self.assertEqual(rig.current(), before)
        self.assertEqual(before['active'], {'B': -10})
        self.assertEqual(rig.withdraw('WB', 'B')['receipt']['brightness'], 80)

    def test_wrong_lamp_target_and_manual_request_identity(self):
        rig = self.rig
        rig.prepare()
        rig.calibrate('L2')
        rig.draft('only-L2', {'L2': 40})
        rig.activate('second', 'only-L2')
        rig.adjust('A', 7)
        self.assertEqual(rig.withdraw('W', 'A', lamp='L2', status=404)['error']['code'], 'unknown_adjustment')
        first = rig.base('M', 66)
        rig.base('M2', 67)
        self.assertEqual(rig.base('M', 66), first)
        self.assertEqual(rig.base('M', 66, lamp='L2', status=409)['error']['code'], 'request_conflict')
        self.assertEqual(rig.current()['brightness'], 74)
        self.assertEqual(rig.current('L2')['brightness'], 40)

    def test_definitive_rejection_survives_loss_and_later_target_activation(self):
        rig = self.rig
        rig.prepare()
        rig.lose_reply('A', 'before')
        rig.adjust('A', 15, status=202)
        rig.lose_reply('W', 'after')
        self.assertEqual(rig.withdraw('W', 'A', status=202)['status'], 'pending')
        self.assertEqual(rig.adjust('A', 15)['status'], 'applied')
        rejected = rig.request('W', status=409)
        self.assertEqual((rejected['status'], rejected['error']['code']), ('rejected', 'adjustment_not_active'))
        self.assertNotIn('receipt', rejected)
        self.assertEqual(rig.withdraw('W', 'A', status=409), rejected)
        self.assertEqual(rig.current()['active'], {'A': 15})
        self.assertEqual(rig.current()['sequence'], 2)
        self.assertEqual(rig.withdraw('W2', 'A')['receipt']['sequence'], 3)

    def test_competing_withdrawals_commit_once(self):
        rig = self.rig
        rig.prepare()
        rig.adjust('A', 9)
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(Rehearsal.call, rig.desk_url, 'GET', '/current', lamp='L1')]
            self.assertEqual(attempts[0].result()['brightness'], 89)
            results = list(pool.map(lambda request_id: self._withdraw_response(request_id), ('W1', 'W2')))
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        self.assertEqual(rig.current()['brightness'], 80)
        self.assertEqual([row['kind'] for row in rig.history()['timeline']], ['activate', 'adjust', 'withdraw'])
        for status, response in results:
            self.assertEqual(rig.request(response['request_id'], status=status), response)

    def _withdraw_response(self, request_id):
        from lamp.gateway import exchange

        return exchange(self.rig.desk_url, 'POST', '/withdraw', data={
            'lamp': 'L1', 'request_id': request_id, 'adjustment_id': 'A',
        })
