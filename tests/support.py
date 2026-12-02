from contextlib import ExitStack, contextmanager
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
import unittest

from desk.http import serve_workbench
from lamp.gateway import exchange
from lamp.http import JsonHandler, serve_lamp


class LampRelay(JsonHandler):
    def dispatch(self, method, path, query, body):
        window = None
        if method == 'POST' and path == '/_lamp/desk-action':
            with self.server.loss_lock:
                window = self.server.losses.pop(body.get('request_id'), None)
        if window == 'before':
            return None
        response = exchange(
            self.server.upstream, method, path, data=body if method == 'POST' else None, query=query,
        )
        if window == 'after':
            return None
        return response


@contextmanager
def running(server):
    with server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            worker.join()


def expect(actual, expected):
    if actual != expected:
        raise AssertionError(f'expected {expected!r}, received {actual!r}')


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    expect(actual, expected)
    expect(downstream_actual, downstream_expected)
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, sort_keys=True, ensure_ascii=False))


class Rehearsal:
    def __init__(self, directory):
        directory = Path(directory)
        self.lamp_database = directory / 'lamp.sqlite3'
        self.desk_database = directory / 'desk.sqlite3'
        self.devices = ExitStack()
        self.workbench = ExitStack()
        self.losses = {}
        self.loss_lock = Lock()

    def __enter__(self):
        try:
            self.start()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *error):
        self.close()

    def start(self):
        self.lamp_url = self.devices.enter_context(running(serve_lamp(self.lamp_database, 0)))
        relay = ThreadingHTTPServer(('127.0.0.1', 0), LampRelay)
        relay.upstream = self.lamp_url
        relay.losses = self.losses
        relay.loss_lock = self.loss_lock
        self.relay_url = self.devices.enter_context(running(relay))
        self.open_desk()

    def open_desk(self):
        server = serve_workbench(self.desk_database, self.relay_url, 0)
        self.desk_url = self.workbench.enter_context(running(server))

    def close(self):
        try:
            self.workbench.close()
        finally:
            self.devices.close()

    def restart(self):
        self.close()
        self.start()

    @contextmanager
    def desk_disconnected(self):
        self.workbench.close()
        try:
            yield
        finally:
            self.open_desk()

    def lose_reply(self, request_id, window):
        if window not in ('before', 'after'):
            raise ValueError('use a before or after commit window')
        with self.loss_lock:
            self.losses[request_id] = window

    @staticmethod
    def call(url, method, path, *, data=None, status=200, **query):
        actual_status, payload = exchange(url, method, path, data=data, query=query)
        if actual_status != status:
            raise AssertionError(f'{method} {path}: expected HTTP {status}, received {actual_status}: {payload}')
        return payload

    def desk(self, method, path, *, data=None, status=200, **query):
        return self.call(self.desk_url, method, path, data=data, status=status, **query)

    def lamp(self, method, path, *, data=None, status=200, **query):
        return self.call(self.lamp_url, method, path, data=data, status=status, **query)

    def calibrate(self, lamp='L1', lower=0, upper=100, *, status=200):
        return self.desk('POST', '/calibrate', data={'lamp': lamp, 'lower': lower, 'upper': upper}, status=status)

    def draft(self, revision, targets, *, scene='opening', status=200):
        return self.desk('POST', '/drafts', data={'scene': scene, 'revision': revision, 'targets': targets}, status=status)

    def preview(self, revision='r1', *, scene='opening', status=200):
        return self.desk('GET', '/preview', scene=scene, revision=revision, status=status)

    def activate(self, session='rehearsal', revision='r1', *, scene='opening', status=200):
        return self.desk('POST', '/activate', data={
            'session': session, 'scene': scene, 'revision': revision,
        }, status=status)

    def base(self, request_id, base, *, lamp='L1', status=200):
        return self.lamp('POST', '/base', data={'lamp': lamp, 'request_id': request_id, 'base': base}, status=status)

    def adjust(self, request_id, delta, *, lamp='L1', status=200):
        return self.desk('POST', '/adjust', data={'lamp': lamp, 'request_id': request_id, 'delta': delta}, status=status)

    def withdraw(self, request_id, target, *, lamp='L1', status=200):
        return self.desk('POST', '/withdraw', data={
            'lamp': lamp, 'request_id': request_id, 'adjustment_id': target,
        }, status=status)

    def adopt(self, request_id, target, *, lamp='L1', session='S', revision='r2',
              seen_base=60, lower=70, upper=80, status=200):
        return self.desk('POST', '/adoptions', data={
            'request_id': request_id, 'lamp': lamp, 'session': session,
            'adjustment_id': target, 'seen_base': seen_base,
            'lower': lower, 'upper': upper, 'revision': revision,
        }, status=status)

    def adoption(self, request_id, *, status=200):
        return self.desk('GET', '/adoptions', request_id=request_id, status=status)

    def adoption_policy(self):
        return self.desk('GET', '/adoptions/policy')

    def current(self, lamp='L1'):
        return self.desk('GET', '/current', lamp=lamp)

    def request(self, request_id, *, status=200):
        return self.desk('GET', '/requests', request_id=request_id, status=status)

    def history(self, session='rehearsal', lamp='L1', *, status=200):
        return self.desk('GET', '/history', session=session, lamp=lamp, status=status)

    def prepare(self, base=80):
        self.calibrate()
        self.activate()
        if base != 80:
            self.base('initial-manual', base)

    def start_boosts(self):
        self.adjust('A', 30)
        return self.adjust('B', -10)


class WorkbenchCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(Rehearsal(directory))


def demo():
    with TemporaryDirectory() as directory, Rehearsal(directory) as rig:
        calibration = rig.calibrate(lower=20, upper=95)
        draft = rig.draft('evening-r2', {'L1': 80})
        previewed = rig.preview('evening-r2')
        expect(previewed['targets'][0]['expected_base'], 80)
        expect(rig.current()['status'], 'inactive')
        activated = rig.activate(revision='evening-r2')
        expect(activated['source']['receipts']['L1']['brightness'], 80)
        rig.base('M1', 80)
        both = rig.start_boosts()['receipt']['brightness']
        with rig.desk_disconnected():
            manual = rig.base('M2', 70)['brightness']
        rig.lose_reply('W', 'after')
        pending = rig.withdraw('W', 'A', status=202)
        expect(pending['status'], 'pending')
        expect('receipt' in pending, False)
        remaining = rig.current()
        rig.base('M3', 85)
        receipt = rig.request('W')['receipt']
        present = rig.current()['brightness']
        shift = rig.history()
        removed = [entry for entry in shift['timeline'] if entry['kind'] == 'withdraw']
        expect([entry['request_id'] for entry in removed], ['W'])
        expect(removed[0]['sequence'], receipt['sequence'])
        expect(shift['revision'], draft['revision'])
        scenario(
            'v6', {'base': 80, 'A': 30, 'B': -10, 'manual': [70, 85], 'withdraw': 'A'},
            [100, 90, 60, 75], [both, manual, receipt['brightness'], present],
            {'target': 'A', 'remaining': {'B': -10}, 'historical': 60},
            {'target': receipt['parameters']['adjustment_id'], 'remaining': remaining['active'],
             'historical': removed[0]['brightness']},
            ['desk/handoff.py', 'lamp/apply.py', 'lamp/blend.py', 'desk/outcomes.py', 'review/timeline.py'],
            '80 + 30 - 10 reaches 100; 70 + 30 - 10 = 90; removing A gives 60; 85 - 10 = 75',
        )
        print(json.dumps({
            'calibration': calibration, 'draft': draft, 'preview': previewed,
            'activation': activated, 'withdrawal': receipt, 'current': rig.current(), 'handover': shift,
        }, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    demo()
