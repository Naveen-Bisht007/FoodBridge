from datetime import datetime, timezone

from app.database import get_connection


class PickupError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def assign_volunteer(
    donation_id: int,
    ngo_id: int,
    volunteer_id: int
) -> dict:

    con = get_connection()
    try:
        con.execute("BEGIN IMMEDIATE")

        donation = con.execute(
            "SELECT * FROM donations WHERE id = ?",
            (donation_id,)
        ).fetchone()

        if donation is None:
            raise PickupError(404, "Donation not found")

        if donation["status"] != "accepted":
            raise PickupError(
                409, "Donation must be accepted"
            )

        deadline = datetime.fromisoformat(
            donation["pickup_deadline"]
        )

        if deadline <= datetime.now(timezone.utc):
            raise PickupError(409, "Pickup deadline has passed")

        match = con.execute(
            """
            SELECT m.id, o.user_id
            FROM matches AS m
            JOIN organizations AS o ON o.id = m.ngo_id
            WHERE m.donation_id = ?
            AND m.ngo_id = ?
            AND m.status = 'accepted'
            AND o.organization_type = 'ngo'
            AND o.is_verified = 1
            """,
            (donation_id, ngo_id)
        ).fetchone()

        if match is None:
            raise PickupError(
                404, "Accepted match for this verified NGO not found"
            )

        volunteer = con.execute(
            """
            SELECT id, name
            FROM users
            WHERE id = ? AND role = 'volunteer'
            """,
            (volunteer_id,)
        ).fetchone()

        if volunteer is None:
            raise PickupError(404, "Volunteer not found")

        existing = con.execute(
            "SELECT id FROM pickups WHERE donation_id = ?",
            (donation_id,)
        ).fetchone()

        if existing:
            raise PickupError(
                409, "A pickup already exists for this donation"
            )

        cursor = con.execute(
            """
            INSERT INTO pickups (
            donation_id,
            ngo_id,
            volunteer_id,
            pickup_status
            )
            VALUES (?, ?, ?, 'assigned')
            """,
            (donation_id, ngo_id, volunteer_id)
        )

        pickup_id = cursor.lastrowid
        con.execute(
            """
            UPDATE donations
            SET status = 'pickup_assigned'
            WHERE id = ?
            """,
            (donation_id,)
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
            VALUES (?, ?, 'accepted', 'pickup_assigned', ?)
            """,
            (
                donation_id,
                match["user_id"],
                f"Pickup {pickup_id} assigned to volunteer {volunteer_id}"
            )
        )

        con.commit()

        return {
            "pickup_id": pickup_id,
            "donation_id": donation_id,
            "ngo_id": ngo_id,
            "volunteer_id": volunteer_id,
            "pickup_status": "assigned",
            "donation_status": "pickup_assigned"
        }

    except Exception:
        con.rollback()
        raise

    finally:
        con.close()

def collect_pickup(
    donation_id: int,
    volunteer_id: int
) -> dict:

    con = get_connection()

    try:
        con.execute("BEGIN IMMEDIATE")

        pickup = con.execute(
            """
            SELECT *
            FROM pickups
            WHERE donation_id = ?
            """,
            (donation_id,)
        ).fetchone()
        

        if pickup is None:
            raise PickupError(404, "Pickup not found")

        if pickup["volunteer_id"] != volunteer_id:
            raise PickupError(
                403, "Volunteer is not assigned to this pickup"
            )

        cursor = con.execute(
            """
            UPDATE donations
            SET status = 'collected'
            WHERE id = ?
            AND status = 'pickup_assigned'
            """,
            (donation_id,)
        )

        if cursor.rowcount != 1:
             raise PickupError(
                409, "Donation must have pickup_assigned status"
            )

        if pickup["pickup_status"] != "assigned":
            raise PickupError(
                409, "Pickup must be assigned before collection"
            )

        con.execute(
            """
            UPDATE pickups
            SET pickup_status = 'collected',
            collected_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (pickup["id"],)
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
            VALUES (?, ?, 'pickup_assigned', 'collected', ?)
            """,
            (
                donation_id,
                volunteer_id,
                f"Pickup {pickup['id']} collected by volunteer {volunteer_id}"
            )
        )

        con.commit()

        return {
            "pickup_id": pickup["id"],
            "donation_id": donation_id,
            "volunteer_id": volunteer_id,
            "pickup_status": "collected",
            "donation_status": "collected"
        }

    except Exception:
        con.rollback()
        raise

    finally:
        con.close()

def deliver_pickup(
    donation_id: int,
    volunteer_id: int
    ) -> dict:

    con = get_connection()

    try:
        con.execute("BEGIN IMMEDIATE")

        pickup = con.execute(
            """
            SELECT *
            FROM pickups
            WHERE donation_id = ?
            """,
            (donation_id,)
        ).fetchone()

        if pickup is None:
            raise PickupError(404, "Pickup not found")

        if pickup["volunteer_id"] != volunteer_id:
            raise PickupError(
                403, "Volunteer is not assigned to this pickup"
            )

        if pickup["pickup_status"] != "collected":
            raise PickupError(
                409, "Pickup must be collected before delivery"
            )

        con.execute(
            """
            UPDATE pickups
            SET pickup_status = 'delivered',
                delivered_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (pickup["id"],)
        )

        cursor = con.execute(
            """
            UPDATE donations
            SET status = 'delivered'
            WHERE id = ?
            AND status = 'collected'
            """,
            (donation_id,)
        )

        if cursor.rowcount != 1:
            raise PickupError(
                409, "Donation must have collected status"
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
            VALUES (?, ?, 'collected', 'delivered', ?)
            """,
            (
                donation_id,
                volunteer_id,
                f"Pickup {pickup['id']} delivered by volunteer {volunteer_id}"
            )
        )

        con.commit()

        return {
            "pickup_id": pickup["id"],
            "donation_id": donation_id,
            "volunteer_id": volunteer_id,
            "pickup_status": "delivered",
            "donation_status": "delivered"
        }

    except Exception:
        con.rollback()
        raise

    finally:
        con.close()