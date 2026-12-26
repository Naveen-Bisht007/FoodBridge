from app.services.pickup import (
    assign_volunteer,
    collect_pickup,
    deliver_pickup,
)

from app.services.expiry import expire_available_donations

from app.services.acceptance import accept_donation, AcceptanceError

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from app import database
from app.services.reservation import (
    ReservationError,
    reserve_donation,
)


class TestReservation(unittest.TestCase):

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
        prepared = now.isoformat()
        deadline = (now + timedelta(hours=4)).isoformat()
        best_before = (now + timedelta(hours=6)).isoformat()

        with closing(database.get_connection()) as con, con:
            con.executemany(
                """
                INSERT INTO users
                    (id, name, email, password_hash, role)
                VALUES (?, ?, ?, 'demo', ?)
                """,
                [
                    (1, "Donor", "donor@test.com", "donor"),
                    (2, "NGO One", "ngo1@test.com", "ngo"),
                    (3, "NGO Two", "ngo2@test.com", "ngo"),
                ],
            )

            con.executemany(
                """
                INSERT INTO organizations
                    (id, user_id, name, organization_type, address,
                     latitude, longitude, capacity_meals,
                     dietary_preferences, is_verified)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (1, 1, "Donor Org", "donor", "Test",
                     30.0, 78.0, None, None, 1),
                    (2, 2, "NGO One", "ngo", "Test",
                     30.01, 78.01, 100, '["vegetarian"]', 1),
                    (3, 3, "NGO Two", "ngo", "Test",
                     30.02, 78.02, 100, '["vegetarian"]', 1),
                ],
            )

            con.execute(
                """
                INSERT INTO donations
                    (id, donor_id, food_name, category,
                     quantity_meals, dietary_type, prepared_at,
                     best_before, pickup_deadline, latitude,
                     longitude, status)
                VALUES
                    (1, 1, 'Test Rice', 'cooked_food', 20,
                     'vegetarian', ?, ?, ?, 30.0, 78.0, 'available')
                """,
                (prepared, best_before, deadline),
            )

    def test_fixture_initialized(self):
        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

        self.assertEqual(donation["status"], "available")

    def test_successful_reservation(self):
        result = reserve_donation(1, 2)

        self.assertEqual(result["donation_id"], 1)
        self.assertEqual(result["ngo_id"], 2)
        self.assertEqual(result["status"], "reserved")
        self.assertGreaterEqual(result["distance_km"], 0)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            matches = con.execute(
                """
                SELECT ngo_id, status, distance_km
                FROM matches WHERE donation_id = 1
                """
            ).fetchall()

            events = con.execute(
                """
                SELECT actor_id, old_status, new_status
                FROM status_events WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "reserved")

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["ngo_id"], 2)
        self.assertEqual(matches[0]["status"], "pending")
        self.assertGreaterEqual(matches[0]["distance_km"], 0)

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["actor_id"], 2)
        self.assertEqual(events[0]["old_status"], "available")
        self.assertEqual(events[0]["new_status"], "reserved")

    def test_duplicate_reservation_does_not_create_extra_match_or_event(self):
        reserve_donation(1, 2)

        with self.assertRaises(ReservationError) as error:
            reserve_donation(1, 3)

        self.assertEqual(error.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            matches = con.execute(
                "SELECT ngo_id, status FROM matches WHERE donation_id = 1"
            ).fetchall()

            events = con.execute(
                "SELECT old_status, new_status FROM status_events WHERE donation_id = 1"
            ).fetchall()

        self.assertEqual(donation["status"], "reserved")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["ngo_id"], 2)
        self.assertEqual(matches[0]["status"], "pending")

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "available")
        self.assertEqual(events[0]["new_status"], "reserved")

    def test_expired_donation_cannot_be_reserved(self):
        now = datetime.now(timezone.utc)

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET prepared_at = ?,
                    pickup_deadline = ?,
                    best_before = ?
                WHERE id = 1
                """,
                (
                    (now - timedelta(hours=3)).isoformat(),
                    (now - timedelta(hours=1)).isoformat(),
                    (now + timedelta(hours=1)).isoformat(),
                ),
            )

        with self.assertRaises(ReservationError) as error:
            reserve_donation(1, 2)

        self.assertEqual(error.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            match_count = con.execute(
                "SELECT COUNT(*) FROM matches WHERE donation_id = 1"
            ).fetchone()[0]

            event_count = con.execute(
                "SELECT COUNT(*) FROM status_events WHERE donation_id = 1"
            ).fetchone()[0]

        self.assertEqual(donation["status"], "available")
        self.assertEqual(match_count, 0)
        self.assertEqual(event_count, 0)

    def test_insufficient_capacity_cannot_reserve_donation(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                "UPDATE organizations SET capacity_meals = 10 WHERE id = 2"
            )

        with self.assertRaises(ReservationError) as error:
            reserve_donation(1, 2)

        self.assertEqual(error.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            match_count = con.execute(
                "SELECT COUNT(*) FROM matches WHERE donation_id = 1"
            ).fetchone()[0]

            event_count = con.execute(
                "SELECT COUNT(*) FROM status_events WHERE donation_id = 1"
            ).fetchone()[0]

        self.assertEqual(donation["status"], "available")
        self.assertEqual(match_count, 0)
        self.assertEqual(event_count, 0)

    def test_incompatible_diet_cannot_reserve_donation(self):
        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE organizations
                SET dietary_preferences = '["non_vegetarian"]'
                WHERE id = 2
                """
            )

        with self.assertRaises(ReservationError) as error:
            reserve_donation(1, 2)

        self.assertEqual(error.exception.status_code, 409)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            match_count = con.execute(
                "SELECT COUNT(*) FROM matches WHERE donation_id = 1"
            ).fetchone()[0]

            event_count = con.execute(
                "SELECT COUNT(*) FROM status_events WHERE donation_id = 1"
            ).fetchone()[0]

        self.assertEqual(donation["status"], "available")
        self.assertEqual(match_count, 0)
        self.assertEqual(event_count, 0)

    def test_concurrent_reservations_have_exactly_one_winner(self):
        barrier = Barrier(2, timeout=10)

        def attempt_reservation(ngo_id):
            barrier.wait()

            try:
                result = reserve_donation(1, ngo_id)
                return ("success", result["ngo_id"])
            except ReservationError as error:
                return ("error", error.status_code)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt_reservation, [2, 3]))

        successes = [r for r in results if r[0] == "success"]
        failures = [r for r in results if r[0] == "error"]

        self.assertEqual(len(successes), 1)
        self.assertEqual(failures, [("error", 409)])

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            matches = con.execute(
                "SELECT ngo_id, status FROM matches WHERE donation_id = 1"
            ).fetchall()

            events = con.execute(
                "SELECT old_status, new_status FROM status_events WHERE donation_id = 1"
            ).fetchall()

        self.assertEqual(donation["status"], "reserved")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["ngo_id"], successes[0][1])
        self.assertEqual(matches[0]["status"], "pending")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "available")
        self.assertEqual(events[0]["new_status"], "reserved")

    def test_concurrent_acceptance_has_exactly_one_winner(self):
        reserve_donation(1, 2)

        barrier = Barrier(2, timeout=10)

        def attempt_acceptance():
            barrier.wait()

            try:
                result = accept_donation(1, 2)
                return ("success", result["status"])
            except AcceptanceError as error:
                return ("error", error.status_code)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                lambda _: attempt_acceptance(),
                range(2)
            ))

        self.assertEqual(
            results.count(("success", "accepted")),
            1
        )
        self.assertEqual(
            results.count(("error", 409)),
            1
        )

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            match = con.execute(
                """
                SELECT status FROM matches
                WHERE donation_id = 1 AND ngo_id = 2
                """
            ).fetchone()

            events = con.execute(
                """
                SELECT actor_id, old_status, new_status
                FROM status_events
                WHERE donation_id = 1
                ORDER BY id
                """
            ).fetchall()

        self.assertEqual(donation["status"], "accepted")
        self.assertEqual(match["status"], "accepted")

        self.assertEqual(len(events), 2)

        self.assertEqual(events[0]["old_status"], "available")
        self.assertEqual(events[0]["new_status"], "reserved")

        self.assertEqual(events[1]["actor_id"], 2)
        self.assertEqual(events[1]["old_status"], "reserved")
        self.assertEqual(events[1]["new_status"], "accepted")

    def test_unauthorized_ngo_cannot_accept_donation(self):
        reserve_donation(1, 2)

        with self.assertRaises(AcceptanceError) as error:
            accept_donation(1, 3)

        self.assertEqual(error.exception.status_code, 404)

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            matches = con.execute(
                """
                SELECT ngo_id, status
                FROM matches
                WHERE donation_id = 1
                """
            ).fetchall()

            events = con.execute(
                """
                SELECT old_status, new_status
                FROM status_events
                WHERE donation_id = 1
                ORDER BY id
                """
            ).fetchall()

        self.assertEqual(donation["status"], "reserved")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["ngo_id"], 2)
        self.assertEqual(matches[0]["status"], "pending")

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["old_status"], "available")
        self.assertEqual(events[0]["new_status"], "reserved")

    def test_expiry_updates_overdue_donation_and_creates_event(self):
        now = datetime.now(timezone.utc)

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET prepared_at = ?,
                    pickup_deadline = ?,
                    best_before = ?
                WHERE id = 1
                """,
                (
                    (now - timedelta(hours=3)).isoformat(),
                    (now - timedelta(hours=1)).isoformat(),
                    (now + timedelta(hours=1)).isoformat(),
                ),
            )

        expired_ids = expire_available_donations()

        self.assertEqual(expired_ids, [1])

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            events = con.execute(
                """
                SELECT actor_id, old_status, new_status, description
                FROM status_events
                WHERE donation_id = 1
                """
            ).fetchall()

        self.assertEqual(donation["status"], "expired")
        self.assertEqual(len(events), 1)

        self.assertEqual(events[0]["actor_id"], 1)
        self.assertEqual(events[0]["old_status"], "available")
        self.assertEqual(events[0]["new_status"], "expired")
        self.assertIn("System-generated expiry", events[0]["description"])

    def test_expiry_is_idempotent(self):
        now = datetime.now(timezone.utc)

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET prepared_at = ?,
                    pickup_deadline = ?,
                    best_before = ?
                WHERE id = 1
                """,
                (
                    (now - timedelta(hours=3)).isoformat(),
                    (now - timedelta(hours=1)).isoformat(),
                    (now + timedelta(hours=1)).isoformat(),
                ),
            )

        self.assertEqual(expire_available_donations(), [1])
        self.assertEqual(expire_available_donations(), [])

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            event_count = con.execute(
                "SELECT COUNT(*) FROM status_events WHERE donation_id = 1"
            ).fetchone()[0]

        self.assertEqual(donation["status"], "expired")
        self.assertEqual(event_count, 1)

    def test_expiry_preserves_future_donation(self):
        self.assertEqual(expire_available_donations(), [])

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            event_count = con.execute(
                "SELECT COUNT(*) FROM status_events WHERE donation_id = 1"
            ).fetchone()[0]

        self.assertEqual(donation["status"], "available")
        self.assertEqual(event_count, 0)

    def test_expiry_expires_reserved_donation(self):
        reserve_donation(1, 2)

        past = datetime.now(timezone.utc) - timedelta(hours=1)

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET pickup_deadline = ?
                WHERE id = 1
                """,
                (past.isoformat(),)
            )

        self.assertEqual(expire_available_donations(), [1])

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            matches = con.execute(
                """
                SELECT ngo_id, status
                FROM matches
                WHERE donation_id = 1
                """
            ).fetchall()

            events = con.execute(
                """
                SELECT old_status, new_status
                FROM status_events
                WHERE donation_id = 1
                ORDER BY id
                """
            ).fetchall()

        self.assertEqual(donation["status"], "expired")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["ngo_id"], 2)
        self.assertEqual(matches[0]["status"], "rejected")

        self.assertEqual(len(events), 2)
        self.assertEqual(
            (events[-1]["old_status"], events[-1]["new_status"]),
            ("reserved", "expired")
        )

    def test_expired_reserved_donation_cannot_be_accepted(self):
        reserve_donation(1, 2)

        now = datetime.now(timezone.utc)

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET prepared_at = ?,
                    pickup_deadline = ?,
                    best_before = ?
                WHERE id = 1
                """,
                (
                    (now - timedelta(hours=3)).isoformat(),
                    (now - timedelta(hours=1)).isoformat(),
                    (now + timedelta(hours=1)).isoformat(),
                ),
            )

        with self.assertRaises(AcceptanceError) as error:
            accept_donation(1, 2)

        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(error.exception.message, "Donation has expired")

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            match = con.execute(
                "SELECT status FROM matches WHERE donation_id = 1"
            ).fetchone()

            event_count = con.execute(
                "SELECT COUNT(*) FROM status_events WHERE donation_id = 1"
            ).fetchone()[0]

        self.assertEqual(donation["status"], "reserved")
        self.assertEqual(match["status"], "pending")
        self.assertEqual(event_count, 1)                

    def test_complete_donation_lifecycle(self):
        # Add a volunteer to the temporary database
        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                INSERT INTO users (
                    id, name, email, password_hash, role
                )
                VALUES (
                    4, 'Volunteer One',
                    'volunteer@test.com', 'demo', 'volunteer'
                )
                """
            )

        # 1. Reserve
        reserved = reserve_donation(1, 2)
        self.assertEqual(reserved["status"], "reserved")

        # 2. Accept
        accepted = accept_donation(1, 2)
        self.assertEqual(accepted["status"], "accepted")

        # 3. Assign volunteer
        assigned = assign_volunteer(1, 2, 4)
        self.assertEqual(
            assigned["donation_status"], "pickup_assigned"
        )

        # 4. Collect
        collected = collect_pickup(1, 4)
        self.assertEqual(
            collected["donation_status"], "collected"
        )

        # 5. Deliver
        delivered = deliver_pickup(1, 4)
        self.assertEqual(
            delivered["donation_status"], "delivered"
        )

        # Verify pickup identity remains unchanged
        self.assertEqual(
            assigned["pickup_id"], collected["pickup_id"]
        )
        self.assertEqual(
            collected["pickup_id"], delivered["pickup_id"]
        )

        # Inspect final database state
        with closing(database.get_connection()) as con:
            donation = con.execute(
                """
                SELECT status FROM donations
                WHERE id = 1
                """
            ).fetchone()

            matches = con.execute(
                """
                SELECT ngo_id, status FROM matches
                WHERE donation_id = 1
                """
            ).fetchall()

            pickups = con.execute(
                """
                SELECT ngo_id, volunteer_id, pickup_status,
                       collected_at, delivered_at
                FROM pickups WHERE donation_id = 1
                """
            ).fetchall()

            events = con.execute(
                """
                SELECT actor_id, old_status, new_status
                FROM status_events
                WHERE donation_id = 1
                ORDER BY id
                """
            ).fetchall()

        # Final donation state
        self.assertEqual(donation["status"], "delivered")

        # Exactly one accepted match
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["ngo_id"], 2)
        self.assertEqual(matches[0]["status"], "accepted")

        # Exactly one delivered pickup
        self.assertEqual(len(pickups), 1)
        self.assertEqual(pickups[0]["ngo_id"], 2)
        self.assertEqual(pickups[0]["volunteer_id"], 4)
        self.assertEqual(pickups[0]["pickup_status"], "delivered")

        # Both timestamps recorded
        self.assertIsNotNone(pickups[0]["collected_at"])
        self.assertIsNotNone(pickups[0]["delivered_at"])

        # Verify exact audit history
        transitions = [
            (event["old_status"], event["new_status"])
            for event in events
        ]

        self.assertEqual(
            transitions,
            [
                ("available", "reserved"),
                ("reserved", "accepted"),
                ("accepted", "pickup_assigned"),
                ("pickup_assigned", "collected"),
                ("collected", "delivered"),
            ],
        )

        # NGO performs reservation, acceptance and assignment.
        # Volunteer performs collection and delivery.
        self.assertEqual(
            [event["actor_id"] for event in events],
            [2, 2, 2, 4, 4],
        )

    def test_expiry_expires_accepted_donation(self):
        reserve_donation(1, 2)
        accept_donation(1, 2)

        past = datetime.now(timezone.utc) - timedelta(hours=1)

        with closing(database.get_connection()) as con, con:
            con.execute(
                """
                UPDATE donations
                SET pickup_deadline = ?
                WHERE id = 1
                """,
                (past.isoformat(),)
            )

        self.assertEqual(expire_available_donations(), [1])

        with closing(database.get_connection()) as con:
            donation = con.execute(
                "SELECT status FROM donations WHERE id = 1"
            ).fetchone()

            matches = con.execute(
                """
                SELECT ngo_id, status
                FROM matches
                WHERE donation_id = 1
                """
            ).fetchall()

            events = con.execute(
                """
                SELECT old_status, new_status
                FROM status_events
                WHERE donation_id = 1
                ORDER BY id
                """
            ).fetchall()

        self.assertEqual(donation["status"], "expired")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["ngo_id"], 2)
        self.assertEqual(matches[0]["status"], "rejected")

        self.assertEqual(
            [
                (event["old_status"], event["new_status"])
                for event in events
            ],
            [
                ("available", "reserved"),
                ("reserved", "accepted"),
                ("accepted", "expired")
            ]
        )

        # Running expiry again must not duplicate events.
        self.assertEqual(expire_available_donations(), [])

        with closing(database.get_connection()) as con:
            event_count = con.execute(
                """
                SELECT COUNT(*) AS total
                FROM status_events
                WHERE donation_id = 1
                """
            ).fetchone()["total"]

        self.assertEqual(event_count, 3)

if __name__ == "__main__":
    unittest.main()