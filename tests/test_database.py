from contextlib import closing

import tempfile
import unittest
from pathlib import Path

from app import database


class TestDatabase(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "test.db"
        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(
            setattr, database, "DB_PATH", self.original_db_path
        )
        database.initialize_database()

    def test_database_is_created(self):
        self.assertTrue(database.DB_PATH.exists())

    def test_required_tables_exist(self):
        with closing(database.get_connection()) as con:
            tables = {
                row["name"]
                for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }

        expected = {
            "users",
            "organizations",
            "donations",
            "matches",
            "pickups",
            "status_events",
        }

        self.assertTrue(expected.issubset(tables))

    def test_foreign_keys_enabled(self):
        with closing(database.get_connection()) as con:
            enabled = con.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0]

        self.assertEqual(enabled, 1)


if __name__ == "__main__":
    unittest.main()
