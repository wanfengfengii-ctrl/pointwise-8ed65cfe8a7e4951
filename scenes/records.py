from dataclasses import asdict, dataclass
import json

from rig.ranges import BusinessError
from rig.store import open_transaction
from scenes.drafts import build_draft


@dataclass(frozen=True)
class ActivationSource:
    session: str
    scene: str
    revision: str
    targets: dict[str, int]
    receipts: dict[str, dict]


def serialize(payload):
    return json.dumps(payload, sort_keys=True, allow_nan=False)


class SceneRegistry:
    def __init__(self, database):
        self.database = database

    @staticmethod
    def create_schema(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS scene_drafts (
                scene TEXT NOT NULL,
                revision TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (scene, revision)
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS scene_activations (
                session TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            )
        ''')

    def save_draft(self, draft, *, connection=None):
        if connection is None:
            with open_transaction(self.database, write=True) as transaction:
                return self.save_draft(draft, connection=transaction)
        row = connection.execute(
            'SELECT payload FROM scene_drafts WHERE scene = ? AND revision = ?',
            (draft.scene, draft.revision),
        ).fetchone()
        payload = serialize(draft.as_payload())
        if row is not None:
            if row['payload'] != payload:
                raise BusinessError('revision_conflict', 409)
            return build_draft(**json.loads(row['payload']))
        connection.execute(
            'INSERT INTO scene_drafts(scene, revision, payload) VALUES (?, ?, ?)',
            (draft.scene, draft.revision, payload),
        )
        return draft

    def get_revision(self, scene, revision):
        with open_transaction(self.database) as connection:
            row = connection.execute(
                'SELECT payload FROM scene_drafts WHERE scene = ? AND revision = ?', (scene, revision),
            ).fetchone()
        if row is None:
            raise BusinessError('unknown_revision', 404)
        return build_draft(**json.loads(row['payload']))

    def record_activation(self, source):
        payload = serialize(asdict(source))
        with open_transaction(self.database, write=True) as connection:
            connection.execute(
                'INSERT INTO scene_activations VALUES (?, ?) ON CONFLICT(session) DO NOTHING',
                (source.session, payload),
            )
            saved = self._read_activation(connection, source.session)
            if saved != source:
                raise BusinessError('session_conflict', 409)
            return saved

    def get_activation(self, session):
        with open_transaction(self.database) as connection:
            return self._read_activation(connection, session)

    @staticmethod
    def _read_activation(connection, session):
        row = connection.execute('SELECT payload FROM scene_activations WHERE session = ?', (session,)).fetchone()
        return ActivationSource(**json.loads(row['payload'])) if row is not None else None
