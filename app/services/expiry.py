from datetime import datetime, timezone

from app.database import get_connection


def expire_available_donations() -> list[int]:
    con = get_connection()

    try:
        con.execute("BEGIN IMMEDIATE")

        rows = con.execute(
            """
            SELECT d.id, d.status, d.pickup_deadline, o.user_id
            FROM donations AS d
            JOIN organizations AS o
                ON o.id = d.donor_id
            WHERE d.status IN ('available', 'reserved', 'accepted')
            """
        ).fetchall()

        now = datetime.now(timezone.utc)
        expired_ids = []

        for row in rows:
            deadline = datetime.fromisoformat(
                row["pickup_deadline"]
            )

            if deadline.utcoffset() is None:
                continue

            if now < deadline:
                continue

            updated = con.execute(
                """
                UPDATE donations
                SET status = 'expired'
                WHERE id = ? AND status = ?
                """,
                (row["id"], row["status"])
            )

            if updated.rowcount != 1:
                continue

            # Cancel any pending or accepted NGO match.
            con.execute(
                """
                UPDATE matches
                SET status = 'rejected'
                WHERE donation_id = ?
                  AND status IN ('pending', 'accepted')
                """,
                (row["id"],)
            )

            # Preserve the actual previous donation status.
            con.execute(
                """
                INSERT INTO status_events (
                    donation_id, actor_id, old_status,
                    new_status, description
                )
                VALUES (?, ?, ?, 'expired', ?)
                """,
                (
                    row["id"],
                    row["user_id"],
                    row["status"],
                    "System-generated expiry: pickup deadline passed"
                )
            )

            expired_ids.append(row["id"])

        con.commit()
        return expired_ids

    except Exception:
        con.rollback()
        raise

    finally:
        con.close()