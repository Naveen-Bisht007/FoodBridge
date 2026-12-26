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

        matches.append({
            "ngo_id": ngo["id"],
            "ngo_name": ngo["name"],
            "capacity_meals": ngo["capacity_meals"],
            "distance_km": round(distance, 2)
        })

    matches.sort(
        key=lambda match: (
            match["distance_km"],
            match["ngo_id"]
        )
    )

    return matches
