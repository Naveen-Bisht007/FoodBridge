from app.database import get_connection, initialize_database


DEMO_USERS = [
    ("Green Plate Admin", "donor@foodbridge.test", "donor"),
    ("Asha Admin", "asha@foodbridge.test", "ngo"),
    ("Doon Admin", "doon@foodbridge.test", "ngo"),
    ("Umeed Admin", "umeed@foodbridge.test", "ngo"),
    ("Demo Volunteer", "volunteer@foodbridge.test", "volunteer"),
]

DEMO_ORGANIZATIONS = [
    (
        "donor@foodbridge.test",
        "Green Plate Restaurant",
        "donor",
        "Synthetic Address, Dehradun",
        30.3165,
        78.0322,
        None,
        None,
    ),
    (
        "asha@foodbridge.test",
        "Asha Food Foundation",
        "ngo",
        "Synthetic Address, Dehradun",
        30.3200,
        78.0350,
        100,
        '["vegetarian"]',
    ),
    (
        "doon@foodbridge.test",
        "Doon Community Kitchen",
        "ngo",
        "Synthetic Address, Dehradun",
        30.3300,
        78.0450,
        60,
        '["vegetarian"]',
    ),
    (
        "umeed@foodbridge.test",
        "Umeed Relief Network",
        "ngo",
        "Synthetic Address, Dehradun",
        30.3100,
        78.0300,
        25,
        '["vegetarian"]',
    ),
]


def seed_demo_data():
    initialize_database()

    with get_connection() as con:
        for name, email, role in DEMO_USERS:
            con.execute(
                """
                INSERT INTO users (
                    name, email, password_hash, role
                )
                VALUES (?, ?, ?, ?)
                ON CONFLICT(email) DO NOTHING
                """,
                (name, email, "DEMO_NOT_FOR_LOGIN", role),
            )

        for (
            email,
            name,
            organization_type,
            address,
            latitude,
            longitude,
            capacity_meals,
            dietary_preferences,
        ) in DEMO_ORGANIZATIONS:
            user = con.execute(
                "SELECT id FROM users WHERE email = ?",
                (email,),
            ).fetchone()

            con.execute(
                """
                INSERT INTO organizations (
                    user_id, name, organization_type,
                    address, latitude, longitude,
                    capacity_meals, dietary_preferences,
                    is_verified
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(user_id) DO NOTHING
                """,
                (
                    user["id"],
                    name,
                    organization_type,
                    address,
                    latitude,
                    longitude,
                    capacity_meals,
                    dietary_preferences,
                ),
            )

    print("Synthetic demo data seeded successfully.")


if __name__ == "__main__":
    seed_demo_data()