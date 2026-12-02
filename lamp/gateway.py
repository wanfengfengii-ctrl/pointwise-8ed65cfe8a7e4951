from http.client import HTTPException
import json
import math
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from rig.ranges import BusinessError


class LampUnavailable(Exception):
    pass


def _unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError('duplicate JSON key')
        result[name] = value
    return result


def _invalid_constant(value):
    raise ValueError(f'invalid JSON constant: {value}')


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('unrepresentable JSON number')
    return number


def read_json(raw):
    return json.loads(
        raw.decode('utf-8'), object_pairs_hook=_unique_object,
        parse_constant=_invalid_constant, parse_float=_finite_float,
    )


def exchange(base_url, method, path, *, data=None, query=None):
    url = f'{base_url}{path}'
    if query:
        url += '?' + urlencode(query)
    body = None if data is None else json.dumps(data, allow_nan=False).encode('utf-8')
    request = Request(url, data=body, method=method, headers={'Content-Type': 'application/json'})
    opener = build_opener(ProxyHandler({}))
    try:
        try:
            response = opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            status = response.getcode()
            payload = read_json(response.read())
        if not isinstance(payload, dict):
            raise ValueError('expected object response')
        return status, payload
    except (OSError, HTTPException, ValueError) as error:
        raise LampUnavailable('JSON HTTP response unavailable') from error


class LampGateway:
    def __init__(self, base_url):
        url = urlsplit(base_url)
        if (
            url.scheme != 'http' or url.hostname != '127.0.0.1' or not url.port
            or url.username is not None or url.password is not None
            or url.path not in ('', '/') or url.query or url.fragment
        ):
            raise ValueError('lamp URL must be http://127.0.0.1:<port>')
        self.base_url = f'http://127.0.0.1:{url.port}'

    def _call(self, method, path, *, data=None, query=None):
        status, payload = exchange(self.base_url, method, path, data=data, query=query)
        if status == 200:
            return payload
        error = payload.get('error')
        if 400 <= status < 500 and isinstance(error, dict) and isinstance(error.get('code'), str):
            raise BusinessError(error['code'], status, error.get('details'))
        raise LampUnavailable('lamp did not return an execution result')

    def activate(self, session, scene, revision, targets):
        return self._call('POST', '/_lamp/activate', data={
            'session': session, 'scene': scene, 'revision': revision, 'targets': targets,
        })

    def apply_adjustment(self, lamp, request_id, adjustment_id, delta):
        return self._call('POST', '/_lamp/desk-action', data={
            'kind': 'adjust', 'lamp': lamp, 'request_id': request_id,
            'adjustment_id': adjustment_id, 'delta': delta,
        })

    def apply_withdrawal(self, lamp, request_id, adjustment_id):
        return self._call('POST', '/_lamp/desk-action', data={
            'kind': 'withdraw', 'lamp': lamp, 'request_id': request_id, 'adjustment_id': adjustment_id,
        })

    def apply_adoption(self, lamp, request_id, adjustment_id, session, policy, seen_base, lower, upper, revision):
        return self._call('POST', '/_lamp/desk-action', data={
            'kind': 'adopt', 'lamp': lamp, 'request_id': request_id,
            'adjustment_id': adjustment_id, 'session': session, 'policy': policy,
            'seen_base': seen_base, 'lower': lower, 'upper': upper, 'revision': revision,
        })

    def get_current(self, lamp):
        return self._call('GET', '/current', query={'lamp': lamp})

    def get_receipt(self, request_id):
        return self._call('GET', '/_lamp/execution', query={'request_id': request_id})['execution']

    def get_history(self, session, lamp):
        return self._call('GET', '/_lamp/history', query={'session': session, 'lamp': lamp})['actions']

    def get_activation(self, session):
        return self._call('GET', '/_lamp/activation', query={'session': session})['source']
