import asyncio
import unittest
from unittest.mock import patch

from app.main import expiry_scheduler

import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import database


class TestScheduler(unittest.IsolatedAsyncioTestCase):

    async def test_scheduler_executes_expiry(self):
        stop_event = asyncio.Event()
        executed = asyncio.Event()

        def fake_expiry():
            asyncio.get_running_loop  # No database access.
            return [1, 2]

        with patch(
            "app.main.EXPIRY_INTERVAL_SECONDS", 0.01
        ), patch(
            "app.main.expire_available_donations",
            return_value=[1, 2],
        ) as mock_expiry:
            task = asyncio.create_task(
                expiry_scheduler(stop_event)
            )

            try:
                async with asyncio.timeout(2):
                    while not mock_expiry.called:
                        await asyncio.sleep(0.01)

                self.assertTrue(mock_expiry.called)

            finally:
                stop_event.set()
                await asyncio.wait_for(task, timeout=2)

            self.assertTrue(task.done())


    async def test_scheduler_expires_real_donation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            original_path = database.DB_PATH
            database.DB_PATH = Path(temp_dir) / "test.db"

            try:
                database.initialize_database()
                now = datetime.now(timezone.utc)

                # Seed an overdue donation directly because
                # the public creation endpoint rejects past deadlines.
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
                            1, 1, "Scheduler Test Rice",
                            "cooked_food", 20, "vegetarian",
                            (now - timedelta(hours=3)).isoformat(),
                            (now - timedelta(hours=1)).isoformat(),
                            (now + timedelta(hours=1)).isoformat(),
                            30.0, 78.0, "available",
                        ),
                    )
                    con.commit()

                stop_event = asyncio.Event()

                with patch(
                    "app.main.EXPIRY_INTERVAL_SECONDS", 0.01
                ):
                    task = asyncio.create_task(
                        expiry_scheduler(stop_event)
                    )

                    try:
                        async with asyncio.timeout(2):
                            while True:
                                with closing(
                                    database.get_connection()
                                ) as con:
                                    status = con.execute(
                                        """
                                        SELECT status
                                        FROM donations
                                        WHERE id = 1
                                        """
                                    ).fetchone()["status"]

                                if status == "expired":
                                    break

                                await asyncio.sleep(0.01)

                    finally:
                        stop_event.set()
                        await asyncio.wait_for(task, timeout=2)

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

            finally:
                database.DB_PATH = original_path

if __name__ == "__main__":
    unittest.main()