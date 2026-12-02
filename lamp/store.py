from dataclasses import asdict, dataclass
import json

from lamp.receipts import ActionReceipt, applied_execution
from rig.store import open_transaction


@dataclass(frozen=True)
class LampSnapshot:
    lamp: str
    base: int
    brightness: int
    sequence: int
    session: str
    scene: str
    revision: str
    active: dict[str, int]

    def as_payload(self):
        return {'status': 'active', **asdict(self)}


def encode(payload):
    return json.dumps(payload, sort_keys=True, allow_nan=False)


class LampStore:
    def __init__(self, database):
        self.database = database
        with self.transaction(write=True) as connection:
            self._create_schema(connection)

    @staticmethod
    def _create_schema(connection):
        connection.execute('CREATE TABLE IF NOT EXISTS lamp_state (lamp TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS light_actions (
                lamp TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                scope TEXT NOT NULL,
                request_id TEXT NOT NULL,
                session TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (lamp, sequence)
            )
        ''')
        connection.execute('''
            CREATE UNIQUE INDEX IF NOT EXISTS light_request_identity
            ON light_actions(scope, request_id) WHERE scope != 'activation'
        ''')
        connection.execute('''
            CREATE INDEX IF NOT EXISTS light_session_order ON light_actions(session, lamp, sequence)
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS light_rejections (request_id TEXT PRIMARY KEY, payload TEXT NOT NULL)
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS light_executions (request_id TEXT PRIMARY KEY, payload TEXT NOT NULL)
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS light_activations (session TEXT PRIMARY KEY, payload TEXT NOT NULL)
        ''')

    def transaction(self, *, write=False):
        return open_transaction(self.database, write=write)

    def read_state(self, connection, lamp):
        row = connection.execute('SELECT payload FROM lamp_state WHERE lamp = ?', (lamp,)).fetchone()
        return LampSnapshot(**json.loads(row['payload'])) if row is not None else None

    def write_effect(self, connection, snapshot, receipt):
        connection.execute('''
            INSERT INTO lamp_state VALUES (?, ?)
            ON CONFLICT(lamp) DO UPDATE SET payload = excluded.payload
        ''', (snapshot.lamp, encode(asdict(snapshot))))
        connection.execute('''
            INSERT INTO light_actions(lamp, sequence, scope, request_id, session, payload)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (receipt.lamp, receipt.sequence, receipt.scope, receipt.request_id, receipt.session, encode(receipt.as_payload())))

    def find_receipt(self, connection, scope, request_id):
        row = connection.execute('''
            SELECT payload FROM light_actions WHERE scope = ? AND request_id = ?
        ''', (scope, request_id)).fetchone()
        return ActionReceipt(**json.loads(row['payload'])) if row is not None else None

    def find_execution(self, connection, request_id):
        row = connection.execute(
            'SELECT payload FROM light_executions WHERE request_id = ?', (request_id,),
        ).fetchone()
        if row is not None:
            return json.loads(row['payload'])
        receipt = self.find_receipt(connection, 'desk', request_id)
        if receipt is not None:
            return applied_execution(receipt)
        row = connection.execute('SELECT payload FROM light_rejections WHERE request_id = ?', (request_id,)).fetchone()
        return json.loads(row['payload']) if row is not None else None

    def save_execution_detail(self, connection, request_id, execution):
        connection.execute(
            'INSERT INTO light_executions VALUES (?, ?) ON CONFLICT(request_id) DO NOTHING',
            (request_id, encode(execution)),
        )

    def save_rejection(self, connection, request_id, execution):
        connection.execute('INSERT INTO light_rejections VALUES (?, ?)', (request_id, encode(execution)))

    def read_history(self, connection, session, lamp):
        rows = connection.execute('''
            SELECT payload FROM light_actions WHERE session = ? AND lamp = ? ORDER BY sequence
        ''', (session, lamp))
        return [json.loads(row['payload']) for row in rows]

    def find_activation(self, connection, session):
        row = connection.execute('SELECT payload FROM light_activations WHERE session = ?', (session,)).fetchone()
        return json.loads(row['payload']) if row is not None else None

    def save_activation(self, connection, session, source):
        connection.execute('INSERT INTO light_activations VALUES (?, ?)', (session, encode(source)))
