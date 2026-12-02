import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from urllib.parse import parse_qs, urlsplit

from lamp.apply import apply_activation, apply_adjustment, apply_adoption, apply_withdrawal
from lamp.base import set_base
from lamp.gateway import LampUnavailable, read_json
from lamp.store import LampStore
from rig.ranges import BusinessError, require_identifier


MAX_BODY_BYTES = 1024 * 1024


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()

    def log_message(self, format, *args):
        logging.getLogger('rehearsal.http').debug(format, *args)

    def _handle(self):
        try:
            path, query = self._parse_target()
            body = self._read_object() if self.command == 'POST' else {}
            reply = self.dispatch(self.command, path, query, body)
        except BusinessError as error:
            reply = error.status, {'error': error.as_payload()}
        except LampUnavailable:
            reply = 503, {'error': {'code': 'lamp_unavailable'}}
        if reply is None:
            self.close_connection = True
            return
        self._write_reply(*reply)

    def _parse_target(self):
        try:
            target = urlsplit(self.path)
            values = parse_qs(target.query, keep_blank_values=True, strict_parsing=True, errors='strict')
        except ValueError as error:
            raise BusinessError('invalid_query') from error
        if any(len(items) != 1 for items in values.values()):
            raise BusinessError('invalid_query')
        return target.path, {name: items[0] for name, items in values.items()}

    def _read_object(self):
        try:
            size = int(self.headers.get('Content-Length', ''))
            if not 0 < size <= MAX_BODY_BYTES:
                raise ValueError('invalid content length')
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError('incomplete body')
            body = read_json(raw)
            if not isinstance(body, dict):
                raise ValueError('JSON object required')
        except (ValueError, RecursionError) as error:
            raise BusinessError('invalid_json_body') from error
        return body

    def _write_reply(self, status, payload):
        body = json.dumps(payload, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


class LampHandler(JsonHandler):
    def dispatch(self, method, path, query, body):
        store = self.server.store
        if method == 'POST':
            if path == '/base':
                receipt = set_base(store, body.get('lamp'), body.get('request_id'), body.get('base'))
                return 200, receipt.as_payload()
            if path == '/_lamp/activate':
                return 200, apply_activation(
                    store, body.get('session'), body.get('scene'), body.get('revision'), body.get('targets'),
                )
            if path == '/_lamp/desk-action':
                return 200, self._desk_action(store, body)
        if method == 'GET':
            with store.transaction() as connection:
                if path == '/current':
                    lamp = require_identifier(query.get('lamp'), 'lamp')
                    snapshot = store.read_state(connection, lamp)
                    return 200, snapshot.as_payload() if snapshot is not None else {'lamp': lamp, 'status': 'inactive'}
                if path == '/_lamp/execution':
                    request_id = require_identifier(query.get('request_id'), 'request_id')
                    return 200, {'execution': store.find_execution(connection, request_id)}
                if path == '/_lamp/history':
                    session = require_identifier(query.get('session'), 'session')
                    lamp = require_identifier(query.get('lamp'), 'lamp')
                    return 200, {'actions': store.read_history(connection, session, lamp)}
                if path == '/_lamp/activation':
                    session = require_identifier(query.get('session'), 'session')
                    return 200, {'source': store.find_activation(connection, session)}
        raise BusinessError('unknown_endpoint', 404)

    @staticmethod
    def _desk_action(store, body):
        lamp = body.get('lamp')
        request_id = body.get('request_id')
        adjustment_id = body.get('adjustment_id')
        if body.get('kind') == 'adjust':
            return apply_adjustment(store, lamp, request_id, adjustment_id, body.get('delta'))
        if body.get('kind') == 'withdraw':
            return apply_withdrawal(store, lamp, request_id, adjustment_id)
        if body.get('kind') == 'adopt':
            return apply_adoption(
                store, lamp, request_id, adjustment_id, body.get('session'),
                body.get('policy'), body.get('seen_base'), body.get('lower'), body.get('upper'),
                body.get('revision'),
            )
        raise BusinessError('invalid_desk_action')


def serve_lamp(database, port=8766):
    store = LampStore(database)
    server = ThreadingHTTPServer(('127.0.0.1', port), LampHandler)
    server.store = store
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal lamp service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8766)
    options = parser.parse_args()
    with serve_lamp(options.db, options.port) as server:
        print(f'Lamp: http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
