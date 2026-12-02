from contextlib import contextmanager
import sqlite3

from rig.fixtures import Fixture
from rig.ranges import BrightnessRange, BusinessError


@contextmanager
def open_transaction(database, *, write=False):
    connection = sqlite3.connect(database, isolation_level=None, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        with connection:
            yield connection
    finally:
        connection.close()


def fixture_from_row(row):
    bounds = None
    if row['lower'] is not None:
        bounds = BrightnessRange(row['lower'], row['upper'])
    return Fixture(row['lamp'], bounds)


class FixtureStore:
    def __init__(self, database):
        self.database = database

    @staticmethod
    def create_schema(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS fixtures (
                lamp TEXT PRIMARY KEY,
                lower INTEGER,
                upper INTEGER,
                CHECK ((lower IS NULL AND upper IS NULL) OR
                       (lower IS NOT NULL AND upper IS NOT NULL AND
                        lower >= 0 AND upper <= 100 AND lower <= upper))
            )
        ''')

    def install_fixtures(self, connection, lamp_ids):
        connection.executemany(
            'INSERT INTO fixtures(lamp) VALUES (?) ON CONFLICT(lamp) DO NOTHING',
            ((lamp,) for lamp in lamp_ids),
        )

    def get(self, lamp):
        with open_transaction(self.database) as connection:
            row = connection.execute('SELECT * FROM fixtures WHERE lamp = ?', (lamp,)).fetchone()
            return fixture_from_row(row) if row is not None else None

    def read_many(self, lamp_ids):
        wanted = set(lamp_ids)
        with open_transaction(self.database) as connection:
            rows = connection.execute('SELECT * FROM fixtures')
            return {row['lamp']: fixture_from_row(row) for row in rows if row['lamp'] in wanted}

    def save_calibration(self, lamp, bounds):
        with open_transaction(self.database, write=True) as connection:
            result = connection.execute(
                'UPDATE fixtures SET lower = ?, upper = ? WHERE lamp = ?',
                (bounds.lower, bounds.upper, lamp),
            )
            if result.rowcount != 1:
                raise BusinessError('unknown_fixture', 404)
        return Fixture(lamp, bounds)
