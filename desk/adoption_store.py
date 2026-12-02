import json
import sqlite3

from rig.ranges import BusinessError
from rig.store import open_transaction


def _encode(payload):
    return json.dumps(payload, sort_keys=True, allow_nan=False, separators=(',', ':'))


class AdoptionStore:
    def __init__(self, database):
        self.database = database

    @staticmethod
    def create_schema(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS adoption_requests (
                request_id TEXT PRIMARY KEY,
                lamp TEXT NOT NULL,
                scene TEXT NOT NULL,
                revision TEXT NOT NULL,
                identity TEXT NOT NULL,
                approved TEXT NOT NULL,
                status TEXT NOT NULL,
                execution TEXT
            )
        ''')
        connection.execute('''
            CREATE UNIQUE INDEX IF NOT EXISTS adoption_pending_revisions
            ON adoption_requests(scene, revision) WHERE status = 'pending'
        ''')

    def transaction(self, *, write=False):
        return open_transaction(self.database, write=write)

    @staticmethod
    def _row_to_record(row):
        return {
            'request_id': row['request_id'],
            'lamp': row['lamp'],
            'scene': row['scene'],
            'revision': row['revision'],
            'identity': json.loads(row['identity']),
            'approved': json.loads(row['approved']),
            'status': row['status'],
            'execution': json.loads(row['execution']) if row['execution'] is not None else None,
        }

    def find(self, request_id, *, connection=None):
        if connection is None:
            with self.transaction() as transaction:
                return self.find(request_id, connection=transaction)
        row = connection.execute(
            'SELECT * FROM adoption_requests WHERE request_id = ?', (request_id,),
        ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def request_taken(self, request_id, *, connection):
        row = connection.execute(
            'SELECT 1 FROM adoption_requests WHERE request_id = ?', (request_id,),
        ).fetchone()
        return row is not None

    def is_revision_reserved(self, scene, revision, *, connection):
        row = connection.execute('''
            SELECT 1 FROM adoption_requests
            WHERE scene = ? AND revision = ? AND status = 'pending'
        ''', (scene, revision)).fetchone()
        return row is not None

    def insert_pending(self, record):
        try:
            with self.transaction(write=True) as connection:
                if self.is_revision_reserved(connection=connection, scene=record['scene'], revision=record['revision']):
                    raise BusinessError('revision_conflict', 409)
                connection.execute('''
                    INSERT INTO adoption_requests(
                        request_id, lamp, scene, revision, identity, approved, status, execution
                    ) VALUES (?, ?, ?, ?, ?, ?, 'pending', NULL)
                ''', (
                    record['request_id'], record['lamp'], record['scene'], record['revision'],
                    _encode(record['identity']), _encode(record['approved']),
                ))
        except sqlite3.IntegrityError as error:
            with self.transaction() as connection:
                if self.find(record['request_id'], connection=connection) is not None:
                    code = 'request_conflict'
                else:
                    code = 'revision_conflict'
            raise BusinessError(code, 409) from error

    def finish(self, request_id, identity, execution, status):
        with self.transaction(write=True) as connection:
            connection.execute('''
                UPDATE adoption_requests
                SET status = ?, execution = ?
                WHERE request_id = ? AND identity = ? AND status = 'pending'
            ''', (status, _encode(execution), request_id, _encode(identity)))
            return self.find(request_id, connection=connection)
