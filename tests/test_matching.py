import unittest

from app.services.matching import calculate_match_score

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile

from app import database
from app.services.matching import find_matches

class TestMatching(unittest.TestCase):

    def test_known_score(self):
        result = calculate_match_score(
            distance_km=0.47,
            quantity_meals=80,
            capacity_meals=100
        )

        self.assertEqual(
            result["priority_score"],
            90.71
        )

        self.assertEqual(
            result["distance_score"],
            95.3
        )

        self.assertEqual(
            result["capacity_utilization"],
            80.0
        )

    def test_closer_ngo_scores_higher_when_capacity_equal(self):
        close = calculate_match_score(1, 50, 100)
        far = calculate_match_score(5, 50, 100)

        self.assertGreater(
            close["priority_score"],
            far["priority_score"]
        )

    def test_better_capacity_utilization_scores_higher(self):
        efficient = calculate_match_score(1, 80, 100)
        inefficient = calculate_match_score(1, 80, 200)

        self.assertGreater(
            efficient["priority_score"],
            inefficient["priority_score"]
        )

    def test_scores_stay_within_range(self):
        examples = [
            (0, 100, 100),
            (1, 50, 100),
            (10, 20, 100),
            (100, 1, 1000)
        ]

        for distance, meals, capacity in examples:
            result = calculate_match_score(
                distance,
                meals,
                capacity
            )

            for score in result.values():
                self.assertGreaterEqual(score, 0)
                self.assertLessEqual(score, 100)

    def test_negative_distance_rejected(self):
        with self.assertRaises(ValueError):
            calculate_match_score(-1, 50, 100)

    def test_insufficient_capacity_rejected(self):
        with self.assertRaises(ValueError):
            calculate_match_score(1, 100, 50)

class TestMatchingDatabase(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "test.db"

        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(
            setattr, database, "DB_PATH", self.original_db_path
        )

        database.initialize_database()

        now = datetime.now(timezone.utc)

        with closing(database.get_connection()) as con, con:
            con.executemany(
                """
                INSERT INTO users
                    (id, name, email, password_hash, role)
                VALUES (?, ?, ?, 'demo', ?)
                """,
                [
                    (1, "Donor", "donor@test.com", "donor"),
                    (2, "Close NGO", "close@test.com", "ngo"),
                    (3, "Efficient NGO", "efficient@test.com", "ngo"),
                ],
            )

            con.executemany(
                """
                INSERT INTO organizations
                    (id, user_id, name, organization_type,
                     address, latitude, longitude,
                     capacity_meals, dietary_preferences,
                     is_verified)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (1, 1, "Donor Org", "donor", "Test",
                     30.0, 78.0, None, None, 1),
                    (2, 2, "Close NGO", "ngo", "Test",
                     30.0, 78.001, 200, '["vegetarian"]', 1),
                    (3, 3, "Efficient NGO", "ngo", "Test",
                     30.0, 78.002, 80, '["vegetarian"]', 1),
                ],
            )

            con.execute(
                """
                INSERT INTO donations
                    (id, donor_id, food_name, category,
                     quantity_meals, dietary_type, prepared_at,
                     best_before, pickup_deadline,
                     latitude, longitude, status)
                VALUES
                    (1, 1, 'Test Rice', 'cooked_food',
                     80, 'vegetarian', ?, ?, ?,
                     30.0, 78.0, 'available')
                """,
                (
                    now.isoformat(),
                    (now + timedelta(hours=6)).isoformat(),
                    (now + timedelta(hours=4)).isoformat(),
                ),
            )

    def test_higher_scoring_ngo_ranked_first(self):
        matches = find_matches(1)

        self.assertEqual(len(matches), 2)

        # NGO 2 is closer, but NGO 3 uses its capacity
        # more efficiently.
        self.assertEqual(matches[0]["ngo_id"], 3)
        self.assertEqual(matches[1]["ngo_id"], 2)

        self.assertLess(
            matches[1]["distance_km"],
            matches[0]["distance_km"],
        )

        self.assertGreater(
            matches[0]["priority_score"],
            matches[1]["priority_score"],
        )

        self.assertEqual(
            matches[0]["capacity_utilization"], 100.0
        )

        self.assertEqual(
            matches[1]["capacity_utilization"], 40.0
        )

if __name__ == "__main__":
    unittest.main()