from contextlib import closing

from math import radians, sin, cos, sqrt, atan2


def calculate_distance_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float
) -> float:
    """
    Calculate approximate great-circle distance
    between two geographic coordinates.
    """

    earth_radius_km = 6371.0

    lat1 = radians(lat1)
    lon1 = radians(lon1)
    lat2 = radians(lat2)
    lon2 = radians(lon2)

    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1

    a = (
        sin(delta_lat / 2) ** 2
        + cos(lat1)
        * cos(lat2)
        * sin(delta_lon / 2) ** 2
    )

    c = 2 * atan2(sqrt(a), sqrt(max(0.0, 1 - a)))

    return earth_radius_km * c
import json

from app.database import get_connection

def calculate_match_score(
    distance_km: float,
    quantity_meals: int,
    capacity_meals: int
) -> dict:
    """
    Calculate a transparent NGO matching priority score.

    Assumes capacity and dietary eligibility have
    already been checked.
    """

    if distance_km < 0:
        raise ValueError("Distance cannot be negative")

    if quantity_meals <= 0 or capacity_meals <= 0:
        raise ValueError("Meals and capacity must be positive")

    if capacity_meals < quantity_meals:
        raise ValueError("Insufficient capacity")

    distance_score = max(
        0.0,
        100.0 - distance_km * 10
    )

    utilization = (
        quantity_meals / capacity_meals
    ) * 100

    priority_score = (
        distance_score * 0.70
        + utilization * 0.30
    )

    return {
        "priority_score": round(priority_score, 2),
        "distance_score": round(distance_score, 2),
        "capacity_utilization": round(utilization, 2)
    }

def find_matches(donation_id: int) -> list:

    with closing(get_connection()) as con:
        donation = con.execute(
            """
            SELECT *
            FROM donations
            WHERE id = ?
            """,
            (donation_id,)
        ).fetchone()

        if donation is None:
            raise ValueError("Donation not found")

        if donation["status"] != "available":
            return []

        ngos = con.execute(
            """
            SELECT *
            FROM organizations
            WHERE organization_type = 'ngo'
              AND is_verified = 1
            """
        ).fetchall()

    matches = []

    for ngo in ngos:

        if (
            ngo["capacity_meals"] is None
            or ngo["capacity_meals"] < donation["quantity_meals"]
        ):
            continue

        preferences = json.loads(
            ngo["dietary_preferences"] or "[]"
        )

        if donation["dietary_type"] not in preferences:
            continue

        distance = calculate_distance_km(
            donation["latitude"],
            donation["longitude"],
            ngo["latitude"],
            ngo["longitude"]
        )

        score = calculate_match_score(
            distance,
            donation["quantity_meals"],
            ngo["capacity_meals"]
            )

        matches.append({
            "ngo_id": ngo["id"],
            "ngo_name": ngo["name"],
            "capacity_meals": ngo["capacity_meals"],
            "distance_km": round(distance, 2),
            **score
            })

    matches.sort(
    key=lambda match: (
        -match["priority_score"],
        match["distance_km"],
        match["ngo_id"]
    )
    )

    return matches
