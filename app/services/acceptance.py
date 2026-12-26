from contextlib import closing

from datetime import datetime, timezone

from app.database import get_connection


class AcceptanceError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def accept_donation(donation_id: int, ngo_id: int) -> dict:

    with closing(get_connection()) as con:
        try:
            con.execute("BEGIN IMMEDIATE")

            donation = con.execute(
                "SELECT * FROM donations WHERE id = ?",
                (donation_id,)
            ).fetchone()

            if donation is None:
                raise AcceptanceError(
                    404, "Donation not found"
                )

            if donation["status"] != "reserved":
                raise AcceptanceError(
                    409, "Donation is not reserved"
                )

            deadline = datetime.fromisoformat(
                donation["pickup_deadline"]
            )

            if deadline <= datetime.now(timezone.utc):
                raise AcceptanceError(
                    409, "Donation has expired"
                )

            match = con.execute(
                """
                SELECT m.id, o.user_id
                FROM matches AS m
                JOIN organizations AS o ON o.id = m.ngo_id
                WHERE m.donation_id = ?
                  AND m.ngo_id = ?
                  AND m.status = 'pending'
                  AND o.organization_type = 'ngo'
                  AND o.is_verified = 1
                """,
                (donation_id, ngo_id)
            ).fetchone()

            if match is None:
                raise AcceptanceError(
                    404, "Pending match for this verified NGO not found"
                )

            updated = con.execute(
                """
                UPDATE donations
                SET status = 'accepted'
                WHERE id = ? AND status = 'reserved'
                """,
                (donation_id,)
            )

            if updated.rowcount != 1:
                raise AcceptanceError(
                    409, "Donation is no longer reserved"
                )

            updated_match = con.execute(
                """
                UPDATE matches
                SET status = 'accepted'
                WHERE id = ? AND status = 'pending'
                """,
                (match["id"],)
            )

            if updated_match.rowcount != 1:
                raise AcceptanceError(
                    409, "Match is no longer pending"
                )

            con.execute(
                """
                INSERT INTO status_events (
                    donation_id,
                    actor_id,
                    old_status,
                    new_status,
                    description
                )
                VALUES (?, ?, 'reserved', 'accepted', ?)
                """,
                (
                    donation_id,
                    match["user_id"],
                    f"Accepted by NGO {ngo_id}"
                )
            )

            con.commit()

            return {
                "donation_id": donation_id,
                "ngo_id": ngo_id,
                "status": "accepted"
            }

        except Exception:
            con.rollback()
            raise