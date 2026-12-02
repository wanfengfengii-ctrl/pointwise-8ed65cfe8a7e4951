import argparse
from dataclasses import asdict
from http.server import ThreadingHTTPServer
from pathlib import Path

from desk.adjustments import adjust
from desk.ledger import DeskLedger
from desk.outcomes import lookup_current, lookup_request
from desk.withdrawals import withdraw
from lamp.gateway import LampGateway, read_json
from lamp.http import JsonHandler
from review.lookup import history
from rig.calibration import calibrate
from rig.ranges import BusinessError, require_identifier
from rig.store import FixtureStore, open_transaction
from scenes.activation import activate
from scenes.drafts import build_draft
from scenes.preview import preview
from scenes.records import SceneRegistry


SAMPLE_FILE = Path(__file__).resolve().parents[1] / 'sample.json'


def initialize_workbench(database):
    fixtures = FixtureStore(database)
    registry = SceneRegistry(database)
    ledger = DeskLedger(database)
    sample = read_json(SAMPLE_FILE.read_bytes())
    batch = require_identifier(sample['batch'], 'batch')
    with open_transaction(database, write=True) as connection:
        fixtures.create_schema(connection)
        registry.create_schema(connection)
        ledger.create_schema(connection)
        connection.execute('CREATE TABLE IF NOT EXISTS sample_installations (batch TEXT PRIMARY KEY)')
        installed = connection.execute('SELECT 1 FROM sample_installations WHERE batch = ?', (batch,)).fetchone()
        if installed is None:
            lamp_ids = [require_identifier(lamp, 'lamp') for lamp in sample['fixtures']]
            fixtures.install_fixtures(connection, lamp_ids)
            for data in sample['drafts']:
                registry.save_draft(build_draft(**data), connection=connection)
            connection.execute('INSERT INTO sample_installations VALUES (?)', (batch,))
    return fixtures, registry, ledger


class WorkbenchHandler(JsonHandler):
    def dispatch(self, method, path, query, body):
        fixtures = self.server.fixtures
        registry = self.server.registry
        ledger = self.server.ledger
        gateway = self.server.gateway
        match method, path:
            case 'POST', '/calibrate':
                result = calibrate(fixtures, body.get('lamp'), body.get('lower'), body.get('upper'))
                return 200, asdict(result)
            case 'POST', '/drafts':
                draft = build_draft(body.get('scene'), body.get('revision'), body.get('targets'))
                return 200, registry.save_draft(draft).as_payload()
            case 'GET', '/preview':
                return 200, asdict(preview(registry, fixtures, query.get('scene'), query.get('revision')))
            case 'POST', '/activate':
                result = activate(registry, fixtures, gateway, body.get('session'), body.get('scene'), body.get('revision'))
                return (200 if result.status == 'applied' else 202), asdict(result)
            case 'POST', '/adjust':
                return adjust(fixtures, ledger, gateway, body.get('lamp'), body.get('request_id'), body.get('delta'))
            case 'POST', '/withdraw':
                return withdraw(
                    fixtures, ledger, gateway, body.get('lamp'), body.get('request_id'), body.get('adjustment_id'),
                )
            case 'GET', '/current':
                return 200, lookup_current(fixtures, gateway, query.get('lamp'))
            case 'GET', '/requests':
                return lookup_request(ledger, gateway, query.get('request_id'))
            case 'GET', '/history':
                result = history(fixtures, registry, gateway, query.get('session'), query.get('lamp'))
                return 200, asdict(result)
            case _:
                raise BusinessError('unknown_endpoint', 404)


def serve_workbench(database, lamp_url, port=8765):
    gateway = LampGateway(lamp_url)
    fixtures, registry, ledger = initialize_workbench(database)
    server = ThreadingHTTPServer(('127.0.0.1', port), WorkbenchHandler)
    server.fixtures = fixtures
    server.registry = registry
    server.ledger = ledger
    server.gateway = gateway
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal lighting workbench')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--lamp-url', required=True)
    options = parser.parse_args()
    try:
        server = serve_workbench(options.db, options.lamp_url, options.port)
    except ValueError as error:
        parser.error(str(error))
    with server:
        print(f'Workbench: http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
