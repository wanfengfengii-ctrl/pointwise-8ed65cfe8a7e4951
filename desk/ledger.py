from dataclasses import dataclass
import json

from lamp.receipts import assert_same_request, encode_identity
from rig.ranges import BusinessError
from rig.store import open_transaction


@dataclass(frozen=True)
class DeskIntent:
    lamp: str
    request_id: str
    kind: str
    parameters: dict
    execution: dict | None = None

    def identity(self):
        return {
            'lamp': self.lamp, 'request_id': self.request_id,
            'kind': self.kind, 'parameters': self.parameters,
        }

    def as_result(self):
        payload = self.identity()
        if self.execution is None:
            return 202, {**payload, 'status': 'pending'}
        if self.execution['status'] == 'applied':
            return 200, {**payload, 'status': 'applied', 'receipt': self.execution['receipt']}
        return self.execution['http_status'], {**payload, 'status': 'rejected', 'error': self.execution['error']}


def intent_from_row(row):
    execution = json.loads(row['execution']) if row['execution'] is not None else None
    return DeskIntent(**json.loads(row['identity']), execution=execution)


class DeskLedger:
    def __init__(self, database):
        self.database = database

    @staticmethod
    def create_schema(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS desk_intents (
                request_id TEXT PRIMARY KEY,
                lamp TEXT NOT NULL,
                kind TEXT NOT NULL,
                identity TEXT NOT NULL,
                execution TEXT
            )
        ''')

    def accept(self, intent):
        with open_transaction(self.database, write=True) as connection:
            original = self._find(connection, intent.request_id)
            if original is not None:
                assert_same_request(original.identity(), intent.identity())
                return original
            if intent.kind == 'withdraw':
                target = self.find_adjustment(intent.lamp, intent.parameters['adjustment_id'], connection=connection)
                if target is None:
                    raise BusinessError('unknown_adjustment', 404)
            connection.execute('''
                INSERT INTO desk_intents(request_id, lamp, kind, identity) VALUES (?, ?, ?, ?)
            ''', (intent.request_id, intent.lamp, intent.kind, encode_identity(intent.identity())))
            return intent

    def find(self, request_id):
        with open_transaction(self.database) as connection:
            return self._find(connection, request_id)

    @staticmethod
    def _find(connection, request_id):
        row = connection.execute('SELECT * FROM desk_intents WHERE request_id = ?', (request_id,)).fetchone()
        return intent_from_row(row) if row is not None else None

    def find_adjustment(self, lamp, adjustment_id, *, connection=None):
        if connection is None:
            with open_transaction(self.database) as transaction:
                return self.find_adjustment(lamp, adjustment_id, connection=transaction)
        row = connection.execute('''
            SELECT * FROM desk_intents WHERE request_id = ? AND lamp = ? AND kind = 'adjust'
        ''', (adjustment_id, lamp)).fetchone()
        return intent_from_row(row) if row is not None else None

    def store_outcome(self, intent, execution):
        with open_transaction(self.database, write=True) as connection:
            connection.execute('''
                UPDATE desk_intents SET execution = ?
                WHERE request_id = ? AND identity = ? AND execution IS NULL
            ''', (encode_identity(execution), intent.request_id, encode_identity(intent.identity())))
            return self._find(connection, intent.request_id)
