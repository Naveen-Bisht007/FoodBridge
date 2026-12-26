from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from app import database
from app.services.pickup import (
    PickupError,
    assign_volunteer,
    collect_pickup,
)

class TestPickup(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "test.db"

        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(
            setattr, database, "DB_PATH", self.original_db_path
        )

        database.initialize_database()

        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()

        with closing(database.get_connection()) as con, con:
            con.execute(
                "INSERT INTO users (id, name, email, password_hash, role) "
                "VALUES (1, 'Donor', 'donor@test.com', 'demo', 'donor')"
            )
            con.execute(
                "INSERT INTO users (id, name, email, password_hash, role) "
                "VALUES (2, 'NGO', 'ngo@test.com', 'demo', 'ngo')"
            )
            con.execute(
                "INSERT INTO users (id, name, email, password_hash, role) "
                "VALUES (3, 'Volunteer', 'volunteer@test.com', 'demo', 'volunteer')"
            )
            con.execute(
                """
                INSERT INTO organizations
                    (id, user_id, name, organization_type, address, latitude, longitude)
                VALUES
                    (1, 1, 'Donor Org', 'donor', 'Test', 30, 78),
                    (2, 2, 'NGO Org', 'ngo', 'Test', 30, 78)
                """
            )
            # Intentionally inconsistent: pickup assigned, donation still accepted.
            con.execute(
                """
                INSERT INTO donations
                    (id, donor_id, food_name, category, quantity_meals,
                     dietary_type, prepared_at, best_before, pickup_deadline,
                     latitude, longitude, status)
                VALUES (1, 1, 'Test Rice', 'cooked_food', 10,
                        'vegetarian', ?, ?, ?, 30, 78, 'accepted')
                """,
                (future, future, future)
            )
            con.execute(
                """
                INSERT INTO pickups
                    (donation_id, ngo_id, volunteer_id, pickup_status)
                VALUES (1, 2, 3, 'assigned')
                """
            )

    def test_inconsistent_donation_status_rolls_back(self):
        with self.assertRaises(PickupError) as raised:
            collect_pickup(1, 3)

        self.assertEqual(raised.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup = con.execute(
                "SELECT pickup_status, collected_at FROM pickups WHERE donation_id = 1"
            ).fetchone()

            event_count = con.execute(
                "SELECT COUNT(*) FROM status_events WHERE donation_id = 1"
            ).fetchone()[0]

        self.assertEqual(donation["status"], "accepted")
        self.assertEqual(pickup["pickup_status"], "assigned")
        self.assertIsNone(pickup["collected_at"])
        self.assertEqual(event_count, 0)


    def test_successful_collection(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET status = 'pickup_assigned'
                WHERE id = 1
                """
            )

        result = collect_pickup(1, 3)

        self.assertEqual(result["pickup_status"], "collected")
        self.assertEqual(result["donation_status"], "collected")

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup = con.execute(
                """
                SELECT pickup_status, collected_at
                FROM pickups
                WHERE donation_id = 1
                """
            ).fetchone()

            events = con.execute(
                """
                SELECT old_status, new_status, actor_id
                FROM status_events
                WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "collected")
        self.assertEqual(pickup["pickup_status"], "collected")
        self.assertIsNotNone(pickup["collected_at"])

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "pickup_assigned")
        self.assertEqual(events[0]["new_status"], "collected")
        self.assertEqual(events[0]["actor_id"], 3)

    def test_duplicate_collection_does_not_create_extra_event(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET status = 'pickup_assigned'
                WHERE id = 1
                """
            )

        collect_pickup(1, 3)

        with closing(database.get_connection()) as con:
            original_timestamp = con.execute(
                """
                SELECT collected_at
                FROM pickups
                WHERE donation_id = 1
                """
            ).fetchone()["collected_at"]

        with self.assertRaises(PickupError) as raised:
            collect_pickup(1, 3)

        self.assertEqual(raised.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            pickup = con.execute(
                """
                SELECT pickup_status, collected_at
                FROM pickups
                WHERE donation_id = 1
                """
            ).fetchone()

            event_count = con.execute(
                """
                SELECT COUNT(*)
                FROM status_events
                WHERE donation_id = 1
                """
            ).fetchone()[0]

        self.assertEqual(pickup["pickup_status"], "collected")
        self.assertEqual(pickup["collected_at"], original_timestamp)
        self.assertEqual(event_count, 1)

    def test_unauthorized_volunteer_cannot_collect(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                INSERT INTO users
                    (id, name, email, password_hash, role)
                VALUES
                    (4, 'Other Volunteer',
                     'other@test.com', 'demo', 'volunteer')
                """
            )

            con.execute(
                """
                UPDATE donations
                SET status = 'pickup_assigned'
                WHERE id = 1
                """
            )

        with self.assertRaises(PickupError) as raised:
            collect_pickup(1, 4)

        self.assertEqual(raised.exception.status_code, 403)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup = con.execute(
                """
                SELECT pickup_status, collected_at
                FROM pickups
                WHERE donation_id = 1
                """
            ).fetchone()

            event_count = con.execute(
                """
                SELECT COUNT(*)
                FROM status_events
                WHERE donation_id = 1
                """
            ).fetchone()[0]

        self.assertEqual(donation["status"], "pickup_assigned")
        self.assertEqual(pickup["pickup_status"], "assigned")
        self.assertIsNone(pickup["collected_at"])
        self.assertEqual(event_count, 0)

    def test_successful_delivery(self):
        from app.services.pickup import deliver_pickup

        with closing(database.get_connection()) as con, con:
            con.execute(
                "UPDATE donations SET status = 'collected' WHERE id = 1"
            )
            con.execute(
                """
                UPDATE pickups
                SET pickup_status = 'collected',
                    collected_at = CURRENT_TIMESTAMP
                WHERE donation_id = 1
                """
            )

        result = deliver_pickup(1, 3)

        self.assertEqual(result["pickup_status"], "delivered")
        self.assertEqual(result["donation_status"], "delivered")

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup = con.execute(
                """
                SELECT pickup_status, collected_at, delivered_at
                FROM pickups WHERE donation_id = 1
                """
            ).fetchone()

            events = con.execute(
                """
                SELECT old_status, new_status, actor_id
                FROM status_events WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "delivered")
        self.assertEqual(pickup["pickup_status"], "delivered")
        self.assertIsNotNone(pickup["collected_at"])
        self.assertIsNotNone(pickup["delivered_at"])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "collected")
        self.assertEqual(events[0]["new_status"], "delivered")
        self.assertEqual(events[0]["actor_id"], 3)

    def test_delivery_rolls_back_when_donation_status_is_inconsistent(self):
        from app.services.pickup import deliver_pickup

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE pickups
                SET pickup_status = 'collected',
                    collected_at = CURRENT_TIMESTAMP
                WHERE donation_id = 1
                """
            )
            # Donation deliberately remains accepted.

        with self.assertRaises(PickupError) as raised:
            deliver_pickup(1, 3)

        self.assertEqual(raised.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup = con.execute(
                """
                SELECT pickup_status, collected_at, delivered_at
                FROM pickups WHERE donation_id = 1
                """
            ).fetchone()

            event_count = con.execute(
                """
                SELECT COUNT(*) FROM status_events
                WHERE donation_id = 1
                """
            ).fetchone()[0]

        self.assertEqual(donation["status"], "accepted")
        self.assertEqual(pickup["pickup_status"], "collected")
        self.assertIsNotNone(pickup["collected_at"])
        self.assertIsNone(pickup["delivered_at"])
        self.assertEqual(event_count, 0)

    def test_duplicate_delivery_does_not_create_extra_event(self):
        from app.services.pickup import deliver_pickup

        with closing(database.get_connection()) as con, con:
            con.execute(
                "UPDATE donations SET status = 'collected' WHERE id = 1"
            )
            con.execute(
                """
                UPDATE pickups
                SET pickup_status = 'collected',
                    collected_at = CURRENT_TIMESTAMP
                WHERE donation_id = 1
                """
            )

        deliver_pickup(1, 3)

        with closing(database.get_connection()) as con:
            original_timestamp = con.execute(
                """
                SELECT delivered_at FROM pickups
                WHERE donation_id = 1
                """
            ).fetchone()["delivered_at"]

        with self.assertRaises(PickupError) as raised:
            deliver_pickup(1, 3)

        self.assertEqual(raised.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            pickup = con.execute(
                """
                SELECT pickup_status, delivered_at
                FROM pickups WHERE donation_id = 1
                """
            ).fetchone()

            event_count = con.execute(
                """
                SELECT COUNT(*) FROM status_events
                WHERE donation_id = 1
                """
            ).fetchone()[0]

        self.assertEqual(pickup["pickup_status"], "delivered")
        self.assertEqual(pickup["delivered_at"], original_timestamp)
        self.assertEqual(event_count, 1)

    def test_successful_volunteer_assignment(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                "DELETE FROM pickups WHERE donation_id = 1"
            )

            con.execute(
                "UPDATE organizations SET is_verified = 1 WHERE id = 2"
            )

            con.execute(
                """
                INSERT INTO matches (
                    donation_id, ngo_id, match_score,
                    distance_km, explanation, status
                )
                VALUES (1, 2, 100, 1.0, 'Test match', 'accepted')
                """
            )

        result = assign_volunteer(1, 2, 3)

        self.assertEqual(result["donation_id"], 1)
        self.assertEqual(result["ngo_id"], 2)
        self.assertEqual(result["volunteer_id"], 3)
        self.assertEqual(result["pickup_status"], "assigned")
        self.assertEqual(result["donation_status"], "pickup_assigned")

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickups = con.execute(
                """
                SELECT ngo_id, volunteer_id, pickup_status
                FROM pickups WHERE donation_id = 1
                """
            ).fetchall()

            events = con.execute(
                """
                SELECT actor_id, old_status, new_status
                FROM status_events WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "pickup_assigned")

        self.assertEqual(len(pickups), 1)
        self.assertEqual(pickups[0]["ngo_id"], 2)
        self.assertEqual(pickups[0]["volunteer_id"], 3)
        self.assertEqual(pickups[0]["pickup_status"], "assigned")

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["actor_id"], 2)
        self.assertEqual(events[0]["old_status"], "accepted")
        self.assertEqual(events[0]["new_status"], "pickup_assigned")

    def test_duplicate_assignment_does_not_create_extra_pickup_or_event(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                "DELETE FROM pickups WHERE donation_id = 1"
            )

            con.execute(
                "UPDATE organizations SET is_verified = 1 WHERE id = 2"
            )

            con.execute(
                """
                INSERT INTO matches (
                    donation_id, ngo_id, match_score,
                    distance_km, explanation, status
                )
                VALUES (1, 2, 100, 1.0, 'Test match', 'accepted')
                """
            )

        assign_volunteer(1, 2, 3)

        with self.assertRaises(PickupError) as context:
            assign_volunteer(1, 2, 3)

        self.assertEqual(context.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickups = con.execute(
                """
                SELECT volunteer_id, pickup_status
                FROM pickups WHERE donation_id = 1
                """
            ).fetchall()

            events = con.execute(
                """
                SELECT old_status, new_status
                FROM status_events WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "pickup_assigned")

        self.assertEqual(len(pickups), 1)
        self.assertEqual(pickups[0]["volunteer_id"], 3)
        self.assertEqual(pickups[0]["pickup_status"], "assigned")

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "accepted")
        self.assertEqual(events[0]["new_status"], "pickup_assigned")

    def test_invalid_volunteer_cannot_be_assigned(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                "DELETE FROM pickups WHERE donation_id = 1"
            )

            con.execute(
                "UPDATE organizations SET is_verified = 1 WHERE id = 2"
            )

            con.execute(
                """
                INSERT INTO matches (
                    donation_id, ngo_id, match_score,
                    distance_km, explanation, status
                )
                VALUES (1, 2, 100, 1.0, 'Test match', 'accepted')
                """
            )

        with self.assertRaises(PickupError) as context:
            assign_volunteer(1, 2, 999)

        self.assertEqual(context.exception.status_code, 404)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup_count = con.execute(
                "SELECT COUNT(*) FROM pickups WHERE donation_id = 1"
            ).fetchone()[0]

            event_count = con.execute(
                "SELECT COUNT(*) FROM status_events WHERE donation_id = 1"
            ).fetchone()[0]

        self.assertEqual(donation["status"], "accepted")
        self.assertEqual(pickup_count, 0)
        self.assertEqual(event_count, 0)

    def test_concurrent_assignments_have_exactly_one_winner(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                "DELETE FROM pickups WHERE donation_id = 1"
            )

            con.execute(
                "UPDATE organizations SET is_verified = 1 WHERE id = 2"
            )

            con.execute(
                """
                INSERT INTO matches (
                    donation_id, ngo_id, match_score,
                    distance_km, explanation, status
                )
                VALUES (1, 2, 100, 1.0, 'Test match', 'accepted')
                """
            )

            con.execute(
                """
                INSERT INTO users (
                    id, name, email, password_hash, role
                )
                VALUES (4, 'Volunteer Two', 'vol2@test.com',
                        'demo', 'volunteer')
                """
            )

        barrier = Barrier(2)

        def attempt_assignment(volunteer_id):
            barrier.wait(timeout=5)

            try:
                result = assign_volunteer(1, 2, volunteer_id)
                return ("success", volunteer_id, result)

            except PickupError as error:
                return ("error", volunteer_id, error.status_code)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt_assignment, [3, 4]))

        successes = [r for r in results if r[0] == "success"]
        failures = [r for r in results if r[0] == "error"]

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][2], 409)

        winner = successes[0][1]

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickups = con.execute(
                """
                SELECT volunteer_id, pickup_status
                FROM pickups WHERE donation_id = 1
                """
            ).fetchall()

            events = con.execute(
                """
                SELECT old_status, new_status
                FROM status_events WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "pickup_assigned")

        self.assertEqual(len(pickups), 1)
        self.assertEqual(pickups[0]["volunteer_id"], winner)
        self.assertEqual(pickups[0]["pickup_status"], "assigned")

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "accepted")
        self.assertEqual(events[0]["new_status"], "pickup_assigned")

    def test_concurrent_collections_have_exactly_one_winner(self):
        barrier = Barrier(2)

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET status = 'pickup_assigned'
                WHERE id = 1
                """
            )

        def attempt_collection():
            barrier.wait(timeout=5)

            try:
                result = collect_pickup(1, 3)
                return ("success", result)

            except PickupError as error:
                return ("error", error.status_code)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(
                executor.map(lambda _: attempt_collection(), range(2))
            )

        successes = [r for r in results if r[0] == "success"]
        failures = [r for r in results if r[0] == "error"]

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][1], 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup = con.execute(
                """
                SELECT pickup_status, collected_at
                FROM pickups WHERE donation_id = 1
                """
            ).fetchone()

            events = con.execute(
                """
                SELECT old_status, new_status
                FROM status_events WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "collected")
        self.assertEqual(pickup["pickup_status"], "collected")
        self.assertIsNotNone(pickup["collected_at"])

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "pickup_assigned")
        self.assertEqual(events[0]["new_status"], "collected")

    def test_concurrent_deliveries_have_exactly_one_winner(self):
        from app.services.pickup import deliver_pickup

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET status = 'collected'
                WHERE id = 1
                """
            )

            con.execute(
                """
                UPDATE pickups
                SET pickup_status = 'collected',
                    collected_at = CURRENT_TIMESTAMP
                WHERE donation_id = 1
                """
            )

        barrier = Barrier(2)

        def attempt_delivery():
            barrier.wait(timeout=5)

            try:
                return ("success", deliver_pickup(1, 3))

            except PickupError as error:
                return ("error", error.status_code)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(
                executor.map(lambda _: attempt_delivery(), range(2))
            )

        successes = [r for r in results if r[0] == "success"]
        failures = [r for r in results if r[0] == "error"]

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][1], 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup = con.execute(
                """
                SELECT pickup_status, collected_at, delivered_at
                FROM pickups WHERE donation_id = 1
                """
            ).fetchone()

            events = con.execute(
                """
                SELECT old_status, new_status
                FROM status_events WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "delivered")
        self.assertEqual(pickup["pickup_status"], "delivered")
        self.assertIsNotNone(pickup["collected_at"])
        self.assertIsNotNone(pickup["delivered_at"])

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "collected")
        self.assertEqual(events[0]["new_status"], "delivered")

    def test_complete_pickup_lifecycle(self):
        from app.services.pickup import deliver_pickup

        with closing(database.get_connection()) as con, con:
            con.execute(
                "DELETE FROM pickups WHERE donation_id = 1"
            )

            con.execute(
                "UPDATE organizations SET is_verified = 1 WHERE id = 2"
            )

            con.execute(
                """
                INSERT INTO matches (
                    donation_id, ngo_id, match_score,
                    distance_km, explanation, status
                )
                VALUES (1, 2, 100, 1.0, 'Test match', 'accepted')
                """
            )

        assigned = assign_volunteer(1, 2, 3)
        collected = collect_pickup(1, 3)
        delivered = deliver_pickup(1, 3)

        self.assertEqual(assigned["pickup_status"], "assigned")
        self.assertEqual(collected["pickup_status"], "collected")
        self.assertEqual(delivered["pickup_status"], "delivered")

        self.assertEqual(
            assigned["pickup_id"], collected["pickup_id"]
        )
        self.assertEqual(
            collected["pickup_id"], delivered["pickup_id"]
        )

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            pickup = con.execute(
                """
                SELECT pickup_status, collected_at, delivered_at
                FROM pickups WHERE donation_id = 1
                """
            ).fetchone()

            events = con.execute(
                """
                SELECT old_status, new_status
                FROM status_events
                WHERE donation_id = 1
                ORDER BY id
                """
            ).fetchall()

        self.assertEqual(donation["status"], "delivered")
        self.assertEqual(pickup["pickup_status"], "delivered")
        self.assertIsNotNone(pickup["collected_at"])
        self.assertIsNotNone(pickup["delivered_at"])

        transitions = [
            (event["old_status"], event["new_status"])
            for event in events
        ]

        self.assertEqual(
            transitions,
            [
                ("accepted", "pickup_assigned"),
                ("pickup_assigned", "collected"),
                ("collected", "delivered"),
            ],
        )

if __name__ == "__main__":
    unittest.main()