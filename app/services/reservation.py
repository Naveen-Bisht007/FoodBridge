from contextlib import closing

import json
from datetime import datetime, timezone

from app.database import get_connection
from app.services.matching import calculate_distance_km


class ReservationError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def reserve_donation(donation_id: int, ngo_id: int) -> dict:

    with closing(get_connection()) as con:
        try:
            con.execute("BEGIN IMMEDIATE")

            donation = con.execute(
                "SELECT * FROM donations WHERE id = ?",
                (donation_id,)
            ).fetchone()

            if donation is None:
                raise ReservationError(404, "Donation not found")

            if donation["status"] != "available":
                raise ReservationError(409, "Donation is not available")

            deadline = datetime.fromisoformat(
                donation["pickup_deadline"]
            )

            if deadline.utcoffset() is None:
                raise ReservationError(
                    409, "Donation deadline has no timezone"
                )

            if datetime.now(timezone.utc) >= deadline:
                raise ReservationError(
                    409, "Pickup deadline has passed"
                )

            ngo = con.execute(
                """
                SELECT *
                FROM organizations
                WHERE id = ?
                  AND organization_type = 'ngo'
                  AND is_verified = 1
                """,
                (ngo_id,)
            ).fetchone()

            if ngo is None:
                raise ReservationError(
                    404, "Verified NGO not found"
                )

            if (
                ngo["capacity_meals"] is None
                or ngo["capacity_meals"] < donation["quantity_meals"]
            ):
                raise ReservationError(
                    409, "Insufficient NGO capacity"
                )

            preferences = json.loads(
                ngo["dietary_preferences"] or "[]"
            )

            if donation["dietary_type"] not in preferences:
                raise ReservationError(
                    409, "Dietary preferences incompatible"
                )

            distance = calculate_distance_km(
                donation["latitude"],
                donation["longitude"],
                ngo["latitude"],
                ngo["longitude"]
            )

            updated = con.execute(
                """
                UPDATE donations
                SET status = 'reserved'
                WHERE id = ? AND status = 'available'
                """,
                (donation_id,)
            )

            if updated.rowcount != 1:
                raise ReservationError(
                    409, "Donation is no longer available"
                )

            score = round(max(0.0, 100 - distance), 2)

            con.execute(
                """
                INSERT INTO matches (
                    donation_id, ngo_id, match_score,
                    distance_km, explanation, status
                )
                VALUES (?, ?, ?, ?, ?, 'pending')
                """,
                (
                    donation_id,
                    ngo_id,
                    score,
                    distance,
                    "Eligible: verified, capacity and diet compatible"
                )
            )

            con.execute(
                """
                INSERT INTO status_events (
                    donation_id, actor_id, old_status,
                    new_status, description
                )
                VALUES (?, ?, 'available', 'reserved', ?)
                """,
                (
                    donation_id,
                    ngo["user_id"],
                    f"Reserved by NGO {ngo_id}"
                )
            )

            con.commit()

            return {
                "donation_id": donation_id,
                "ngo_id": ngo_id,
                "status": "reserved",
                "distance_km": round(distance, 2)
            }

        except Exception:
            con.rollback()
            raise