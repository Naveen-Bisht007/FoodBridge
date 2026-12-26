from contextlib import closing
from app.schemas.donation import PickupDeliveryCreate

from app.services.expiry import expire_available_donations

from app.schemas.donation import PickupAssignmentCreate
from app.services.pickup import (
    PickupError,
    assign_volunteer,
    collect_pickup,
    deliver_pickup,
)

from app.schemas.donation import PickupDeliveryCreate

from app.schemas.donation import PickupCollectionCreate

from fastapi import APIRouter, HTTPException, status

from app.database import get_connection
from app.schemas.donation import DonationCreate

from app.services.matching import find_matches

from app.schemas.donation import AcceptanceCreate
from app.services.acceptance import (
    AcceptanceError,
    accept_donation,
)

from app.schemas.donation import ReservationCreate
from app.services.reservation import (
    ReservationError,
    reserve_donation,
)

router = APIRouter(prefix="/donations", tags=["Donations"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_donation(donation: DonationCreate):
    

    with closing(get_connection()) as con, con:
        donor = con.execute(
            """
            SELECT id, user_id, organization_type, is_verified
            FROM organizations
            WHERE id = ?
            """,
            (donation.donor_id,)
        ).fetchone()

        if donor is None:
            raise HTTPException(
                status_code=404,
                detail="Donor organization not found"
            )

        if donor["organization_type"] != "donor":
            raise HTTPException(
                status_code=400,
                detail="Organization is not a donor"
            )

        if not donor["is_verified"]:
            raise HTTPException(
                status_code=403,
                detail="Donor organization is not verified"
            )

        cursor = con.execute(
            """
            INSERT INTO donations (
                donor_id,
                food_name,
                category,
                quantity_meals,
                dietary_type,
                prepared_at,
                best_before,
                pickup_deadline,
                latitude,
                longitude
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                donation.donor_id,
                donation.food_name,
                donation.category,
                donation.quantity_meals,
                donation.dietary_type,
                donation.prepared_at.isoformat(),
                donation.best_before.isoformat(),
                donation.pickup_deadline.isoformat(),
                donation.latitude,
                donation.longitude
            )
        )

        donation_id = cursor.lastrowid
        con.execute(
            """
            INSERT INTO status_events (
            donation_id,
            actor_id,
            old_status,
            new_status,
            description
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                donation_id,
                donor["user_id"],
                None,
                "available",
                "Donation created by donor organization"
            )
)

        row = con.execute(
            "SELECT * FROM donations WHERE id = ?",
            (donation_id,)
        ).fetchone()

        con.commit()

    return dict(row)
@router.get("")
def get_donations():

    expire_available_donations()

    with closing(get_connection()) as con, con:
        rows = con.execute(
            """
            SELECT *
            FROM donations
            ORDER BY id DESC
            """
        ).fetchall()

    return [dict(row) for row in rows]
@router.get("/{donation_id}/matches")
def get_donation_matches(donation_id: int):

    try:
        matches = find_matches(donation_id)

    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        )

    return {
        "donation_id": donation_id,
        "total_matches": len(matches),
        "matches": matches
    }
@router.post("/{donation_id}/reserve")
def reserve_food(
    donation_id: int,
    reservation: ReservationCreate
):
    try:
        return reserve_donation(
            donation_id=donation_id,
            ngo_id=reservation.ngo_id
        )

    except ReservationError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.message
        )
@router.post("/{donation_id}/accept")
def accept_food(
    donation_id: int,
    acceptance: AcceptanceCreate
):
    try:
        return accept_donation(
            donation_id=donation_id,
            ngo_id=acceptance.ngo_id
        )

    except AcceptanceError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.message
        )

@router.post("/{donation_id}/assign-pickup")
def assign_pickup(
    donation_id: int,
    assignment: PickupAssignmentCreate
):
    try:
        return assign_volunteer(
            donation_id=donation_id,
            ngo_id=assignment.ngo_id,
            volunteer_id=assignment.volunteer_id
        )

    except PickupError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.message
        )

@router.post("/{donation_id}/collect-pickup")
def collect_food(
    donation_id: int,
    collection: PickupCollectionCreate
):
    try:
        return collect_pickup(
            donation_id=donation_id,
            volunteer_id=collection.volunteer_id
        )

    except PickupError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.message
        )
@router.post("/{donation_id}/deliver-pickup")
def deliver_food(
    donation_id: int,
    delivery: PickupDeliveryCreate
):
    try:
        return deliver_pickup(
            donation_id=donation_id,
            volunteer_id=delivery.volunteer_id
        )

    except PickupError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.message
        )

@router.get("/{donation_id}/history")
def get_donation_history(donation_id: int):

    con = get_connection()

    try:
        donation = con.execute(
            """
            SELECT id, food_name, status
            FROM donations
            WHERE id = ?
            """,
            (donation_id,)
        ).fetchone()

        if donation is None:
            raise HTTPException(
                status_code=404,
                detail="Donation not found"
            )

        events = con.execute(
            """
            SELECT
                e.id,
                e.actor_id,
                u.name AS actor_name,
                u.role AS actor_role,
                e.old_status,
                e.new_status,
                e.description,
                e.created_at
            FROM status_events AS e
            LEFT JOIN users AS u
                ON u.id = e.actor_id
            WHERE e.donation_id = ?
            ORDER BY e.id ASC
            """,
            (donation_id,)
        ).fetchall()

        return {
            "donation_id": donation["id"],
            "food_name": donation["food_name"],
            "current_donation_status": donation["status"],
            "total_events": len(events),
            "events": [dict(event) for event in events]
        }

    finally:
        con.close()
