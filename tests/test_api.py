from contextlib import closing
from datetime import datetime, timedelta, timezone

import tempfile
from pathlib import Path

import app.database as database

import unittest

from fastapi.testclient import TestClient

from app.main import app


class TestAPI(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        original_path = database.DB_PATH
        self.addCleanup(
            setattr, database, "DB_PATH", original_path
        )

        database.DB_PATH = Path(self.temp_dir.name) / "test.db"

    def test_uses_isolated_database(self):
        with TestClient(app) as client:
            self.assertTrue(database.DB_PATH.exists())
            self.assertNotEqual(
                database.DB_PATH.name,
                "foodbridge.db"
            )

    def test_home_endpoint(self):
        with TestClient(app) as client:
            response = client.get("/")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json()["project"],
                "FoodBridge"
            )

    def test_health_endpoint(self):
        with TestClient(app) as client:
            response = client.get("/health")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json()["status"],
                "healthy"
            )


    def test_create_donation_endpoint(self):
        with TestClient(app) as client:
            with closing(database.get_connection()) as con:
                con.execute(
                    """
                    INSERT INTO users
                    (id, name, email, password_hash, role)
                    VALUES (1, 'Test Donor', 'donor@test.com', 'demo', 'donor')
                    """
                )

                con.execute(
                    """
                    INSERT INTO organizations
                    (id, user_id, name, organization_type,
                    address, latitude, longitude, is_verified)
                    VALUES (1, 1, 'Test Kitchen', 'donor',
                    'Test Address', 30.0, 78.0, 1)
                    """
                )
                con.commit()

            now = datetime.now(timezone.utc)

            response = client.post(
                "/donations",
                json={
                    "donor_id": 1,
                    "food_name": "Test Rice",
                    "category": "cooked_food",
                    "quantity_meals": 20,
                    "dietary_type": "vegetarian",
                    "prepared_at": now.isoformat(),
                    "pickup_deadline": (
                        now + timedelta(hours=4)
                    ).isoformat(),
                    "best_before": (
                        now + timedelta(hours=6)
                    ).isoformat(),
                    "latitude": 30.0,
                    "longitude": 78.0,
                },
            )

            self.assertEqual(
                response.status_code,
                201,
                response.text
            )

            donation = response.json()
            self.assertEqual(donation["food_name"], "Test Rice")
            self.assertEqual(donation["status"], "available")

            with closing(database.get_connection()) as con:
                events = con.execute(
                    """
                    SELECT old_status, new_status
                    FROM status_events
                    WHERE donation_id = ?
                    """,
                    (donation["id"],),
                ).fetchall()

            self.assertEqual(len(events), 1)
            self.assertIsNone(events[0]["old_status"])
            self.assertEqual(events[0]["new_status"], "available")

    def test_invalid_donation_is_rejected(self):
        with TestClient(app) as client:
            response = client.post(
                "/donations",
                json={
                    "donor_id": 1,
                    "food_name": "Invalid Rice",
                    "category": "cooked_food",
                    "dietary_type": "vegetarian",
                },
            )

            self.assertEqual(response.status_code, 422)

            with closing(database.get_connection()) as con:
                donation_count = con.execute(
                    "SELECT COUNT(*) FROM donations"
                ).fetchone()[0]

                event_count = con.execute(
                    "SELECT COUNT(*) FROM status_events"
                ).fetchone()[0]

            self.assertEqual(donation_count, 0)
            self.assertEqual(event_count, 0)

    def test_list_donations_endpoint(self):
        with TestClient(app) as client:
            response = client.get("/donations")

            self.assertEqual(
                response.status_code, 200, response.text
            )
            self.assertIsInstance(response.json(), list)
            self.assertEqual(response.json(), [])

    def test_listing_expires_overdue_donation(self):
        with TestClient(app) as client:
            now = datetime.now(timezone.utc)

            with closing(database.get_connection()) as con:
                con.execute(
                    """
                    INSERT INTO users
                    (id, name, email, password_hash, role)
                    VALUES (1, 'Test Donor', 'donor@test.com',
                            'demo', 'donor')
                    """
                )
                con.execute(
                    """
                    INSERT INTO organizations
                    (id, user_id, name, organization_type,
                     address, latitude, longitude, is_verified)
                    VALUES (1, 1, 'Test Kitchen', 'donor',
                            'Test Address', 30.0, 78.0, 1)
                    """
                )
                con.execute(
                    """
                    INSERT INTO donations (
                        id, donor_id, food_name, category,
                        quantity_meals, dietary_type,
                        prepared_at, pickup_deadline, best_before,
                        latitude, longitude, status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        1, 1, "Overdue Rice", "cooked_food",
                        20, "vegetarian",
                        (now - timedelta(hours=3)).isoformat(),
                        (now - timedelta(hours=1)).isoformat(),
                        (now + timedelta(hours=1)).isoformat(),
                        30.0, 78.0, "available",
                    ),
                )
                con.commit()

            response = client.get("/donations")

            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(len(response.json()), 1)
            self.assertEqual(response.json()[0]["status"], "expired")

            with closing(database.get_connection()) as con:
                events = con.execute(
                    """
                    SELECT old_status, new_status
                    FROM status_events
                    WHERE donation_id = 1
                    """
                ).fetchall()

            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["old_status"], "available")
            self.assertEqual(events[0]["new_status"], "expired")

    def test_history_endpoint_for_missing_donation(self):
        with TestClient(app) as client:
            response = client.get("/donations/999/history")

            self.assertEqual(response.status_code, 404)
            self.assertEqual(
                response.json()["detail"],
                "Donation not found"
            )

    def test_history_endpoint_after_donation_creation(self):
        with TestClient(app) as client:
            with closing(database.get_connection()) as con:
                con.execute(
                    """
                    INSERT INTO users
                    (id, name, email, password_hash, role)
                    VALUES (1, 'Test Donor', 'donor@test.com',
                            'demo', 'donor')
                    """
                )
                con.execute(
                    """
                    INSERT INTO organizations
                    (id, user_id, name, organization_type,
                     address, latitude, longitude, is_verified)
                    VALUES (1, 1, 'Test Kitchen', 'donor',
                            'Test Address', 30.0, 78.0, 1)
                    """
                )
                con.commit()

            now = datetime.now(timezone.utc)

            created = client.post(
                "/donations",
                json={
                    "donor_id": 1,
                    "food_name": "History Test Rice",
                    "category": "cooked_food",
                    "quantity_meals": 20,
                    "dietary_type": "vegetarian",
                    "prepared_at": now.isoformat(),
                    "pickup_deadline": (
                        now + timedelta(hours=4)
                    ).isoformat(),
                    "best_before": (
                        now + timedelta(hours=6)
                    ).isoformat(),
                    "latitude": 30.0,
                    "longitude": 78.0,
                },
            )

            self.assertEqual(
                created.status_code, 201, created.text
            )

            donation_id = created.json()["id"]

            response = client.get(
                f"/donations/{donation_id}/history"
            )

            self.assertEqual(
                response.status_code, 200, response.text
            )

            history = response.json()

            self.assertEqual(history["donation_id"], donation_id)
            self.assertEqual(
                history["food_name"], "History Test Rice"
            )
            self.assertEqual(
                history["current_donation_status"], "available"
            )
            self.assertEqual(history["total_events"], 1)
            self.assertEqual(len(history["events"]), 1)

            event = history["events"][0]

            self.assertEqual(event["actor_id"], 1)
            self.assertEqual(event["actor_name"], "Test Donor")
            self.assertEqual(event["actor_role"], "donor")
            self.assertIsNone(event["old_status"])
            self.assertEqual(event["new_status"], "available")

    def test_complete_http_donation_lifecycle(self):
        with TestClient(app) as client:
            with closing(database.get_connection()) as con:
                con.executemany(
                    """
                    INSERT INTO users
                    (id, name, email, password_hash, role)
                    VALUES (?, ?, ?, 'demo', ?)
                    """,
                    [
                        (1, "Donor", "donor@test.com", "donor"),
                        (2, "NGO Admin", "ngo@test.com", "ngo"),
                        (3, "Volunteer", "volunteer@test.com",
                         "volunteer"),
                    ],
                )

                con.executemany(
                    """
                    INSERT INTO organizations
                    (id, user_id, name, organization_type, address,
                     latitude, longitude, capacity_meals,
                     dietary_preferences, is_verified)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    [
                        (1, 1, "Test Kitchen", "donor",
                         "Donor Address", 30.0, 78.0, None, None),
                        (2, 2, "Test NGO", "ngo",
                         "NGO Address", 30.01, 78.01, 100,
                         '["vegetarian"]'),
                    ],
                )
                con.commit()

            now = datetime.now(timezone.utc)

            response = client.post(
                "/donations",
                json={
                    "donor_id": 1,
                    "food_name": "Lifecycle Test Rice",
                    "category": "cooked_food",
                    "quantity_meals": 20,
                    "dietary_type": "vegetarian",
                    "prepared_at": now.isoformat(),
                    "pickup_deadline": (
                        now + timedelta(hours=4)
                    ).isoformat(),
                    "best_before": (
                        now + timedelta(hours=6)
                    ).isoformat(),
                    "latitude": 30.0,
                    "longitude": 78.0,
                },
            )

            self.assertEqual(
                response.status_code, 201, response.text
            )
            donation_id = response.json()["id"]

            response = client.get(
                f"/donations/{donation_id}/matches"
            )
            self.assertEqual(
                response.status_code, 200, response.text
            )
            matching_data = response.json()

            self.assertEqual(
                matching_data["donation_id"], donation_id
            )
            self.assertEqual(matching_data["total_matches"], 1)
            self.assertEqual(
                matching_data["matches"][0]["ngo_id"], 2
            )

            workflow = [
                ("reserve", {"ngo_id": 2}, "reserved"),
                ("accept", {"ngo_id": 2}, "accepted"),
                (
                    "assign-pickup",
                    {"ngo_id": 2, "volunteer_id": 3},
                    "pickup_assigned",
                ),
                (
                    "collect-pickup",
                    {"volunteer_id": 3},
                    "collected",
                ),
                (
                    "deliver-pickup",
                    {"volunteer_id": 3},
                    "delivered",
                ),
            ]

            for endpoint, payload, expected_status in workflow:
                with self.subTest(endpoint=endpoint):
                    response = client.post(
                        f"/donations/{donation_id}/{endpoint}",
                        json=payload,
                    )
                    self.assertEqual(
                        response.status_code, 200,
                        response.text,
                    )
                    data = response.json()
                    actual_status = data.get(
                        "donation_status", data.get("status")
                    )
                    self.assertEqual(
                        actual_status, expected_status
                    )

            response = client.get(
                f"/donations/{donation_id}/history"
            )
            self.assertEqual(
                response.status_code, 200, response.text
            )

            history = response.json()
            self.assertEqual(
                history["current_donation_status"], "delivered"
            )
            self.assertEqual(history["total_events"], 6)

            self.assertEqual(
                [
                    (event["old_status"], event["new_status"])
                    for event in history["events"]
                ],
                [
                    (None, "available"),
                    ("available", "reserved"),
                    ("reserved", "accepted"),
                    ("accepted", "pickup_assigned"),
                    ("pickup_assigned", "collected"),
                    ("collected", "delivered"),
                ],
            )

            self.assertEqual(
                [
                    event["actor_id"]
                    for event in history["events"]
                ],
                [1, 2, 2, 2, 3, 3],
            )

    def test_listing_expires_accepted_donation_once(self):
        with TestClient(app) as client:
            now = datetime.now(timezone.utc)

            # Seed donor and verified NGO.
            with closing(database.get_connection()) as con:
                con.executemany(
                    """
                    INSERT INTO users
                    (id, name, email, password_hash, role)
                    VALUES (?, ?, ?, 'demo', ?)
                    """,
                    [
                        (1, "Test Donor", "donor@test.com", "donor"),
                        (2, "Test NGO Admin", "ngo@test.com", "ngo"),
                    ],
                )

                con.executemany(
                    """
                    INSERT INTO organizations
                    (id, user_id, name, organization_type,
                     address, latitude, longitude,
                     capacity_meals, dietary_preferences, is_verified)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    [
                        (
                            1, 1, "Test Kitchen", "donor",
                            "Donor Address", 30.0, 78.0,
                            None, None,
                        ),
                        (
                            2, 2, "Test NGO", "ngo",
                            "NGO Address", 30.01, 78.01,
                            100, '["vegetarian"]',
                        ),
                    ],
                )
                con.commit()

            # Create a valid donation through the API.
            created = client.post(
                "/donations",
                json={
                    "donor_id": 1,
                    "food_name": "Expiry HTTP Test Rice",
                    "category": "cooked_food",
                    "quantity_meals": 20,
                    "dietary_type": "vegetarian",
                    "prepared_at": now.isoformat(),
                    "pickup_deadline": (
                        now + timedelta(hours=4)
                    ).isoformat(),
                    "best_before": (
                        now + timedelta(hours=6)
                    ).isoformat(),
                    "latitude": 30.0,
                    "longitude": 78.0,
                },
            )

            self.assertEqual(
                created.status_code, 201, created.text
            )

            donation_id = created.json()["id"]

            # Reserve and accept through HTTP.
            reserved = client.post(
                f"/donations/{donation_id}/reserve",
                json={"ngo_id": 2},
            )
            self.assertEqual(
                reserved.status_code, 200, reserved.text
            )

            accepted = client.post(
                f"/donations/{donation_id}/accept",
                json={"ngo_id": 2},
            )
            self.assertEqual(
                accepted.status_code, 200, accepted.text
            )
            self.assertEqual(
                accepted.json()["status"], "accepted"
            )

            # Simulate the deadline passing.
            with closing(database.get_connection()) as con:
                con.execute(
                    """
                    UPDATE donations
                    SET pickup_deadline = ?
                    WHERE id = ?
                    """,
                    (
                        (now - timedelta(hours=1)).isoformat(),
                        donation_id,
                    ),
                )
                con.commit()

            # Listing should trigger automatic expiry.
            first = client.get("/donations")

            self.assertEqual(
                first.status_code, 200, first.text
            )

            donation = next(
                item for item in first.json()
                if item["id"] == donation_id
            )

            self.assertEqual(donation["status"], "expired")

            # Repeat listing to verify idempotency.
            second = client.get("/donations")

            self.assertEqual(
                second.status_code, 200, second.text
            )

            donation = next(
                item for item in second.json()
                if item["id"] == donation_id
            )

            self.assertEqual(donation["status"], "expired")

            # Verify database and audit integrity.
            with closing(database.get_connection()) as con:
                matches = con.execute(
                    """
                    SELECT ngo_id, status
                    FROM matches
                    WHERE donation_id = ?
                    """,
                    (donation_id,),
                ).fetchall()

                events = con.execute(
                    """
                    SELECT old_status, new_status
                    FROM status_events
                    WHERE donation_id = ?
                    ORDER BY id
                    """,
                    (donation_id,),
                ).fetchall()

            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["ngo_id"], 2)
            self.assertEqual(matches[0]["status"], "rejected")

            self.assertEqual(
                [
                    (event["old_status"], event["new_status"])
                    for event in events
                ],
                [
                    (None, "available"),
                    ("available", "reserved"),
                    ("reserved", "accepted"),
                    ("accepted", "expired"),
                ],
            )

if __name__ == "__main__":
    unittest.main()