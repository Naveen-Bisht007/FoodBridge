from contextlib import closing

import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "foodbridge.db"


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with closing(get_connection()) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (
                    role IN ('donor', 'ngo', 'volunteer', 'admin')
                ),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS organizations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                name TEXT NOT NULL,
                organization_type TEXT NOT NULL CHECK (
                    organization_type IN ('donor', 'ngo')
                ),
                address TEXT NOT NULL,
                latitude REAL NOT NULL CHECK (
                    latitude BETWEEN -90 AND 90
                ),
                longitude REAL NOT NULL CHECK (
                    longitude BETWEEN -180 AND 180
                ),
                capacity_meals INTEGER CHECK (
                    capacity_meals >= 0
                ),
                dietary_preferences TEXT,
                is_verified INTEGER NOT NULL DEFAULT 0 CHECK (
                    is_verified IN (0, 1)
                ),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS donations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                donor_id INTEGER NOT NULL,
                food_name TEXT NOT NULL,
                category TEXT NOT NULL,
                quantity_meals INTEGER NOT NULL CHECK (
                    quantity_meals > 0
                ),
                dietary_type TEXT NOT NULL,
                prepared_at TEXT NOT NULL,
                best_before TEXT NOT NULL,
                pickup_deadline TEXT NOT NULL,
                latitude REAL NOT NULL CHECK (
                    latitude BETWEEN -90 AND 90
                ),
                longitude REAL NOT NULL CHECK (
                    longitude BETWEEN -180 AND 180
                ),
                status TEXT NOT NULL DEFAULT 'available' CHECK (
                    status IN (
                        'available',
                        'reserved',
                        'accepted',
                        'pickup_assigned',
                        'collected',
                        'delivered',
                        'expired',
                        'cancelled'
                    )
                ),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (donor_id) REFERENCES organizations(id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                donation_id INTEGER NOT NULL,
                ngo_id INTEGER NOT NULL,
                match_score REAL NOT NULL CHECK (
                    match_score BETWEEN 0 AND 100
                ),
                distance_km REAL NOT NULL CHECK (
                    distance_km >= 0
                ),
                explanation TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (
                    status IN (
                        'pending',
                        'accepted',
                        'rejected',
                        'superseded'
                    )
                ),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (donation_id, ngo_id),
                FOREIGN KEY (donation_id) REFERENCES donations(id),
                FOREIGN KEY (ngo_id) REFERENCES organizations(id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS pickups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                donation_id INTEGER NOT NULL UNIQUE,
                ngo_id INTEGER NOT NULL,
                volunteer_id INTEGER NOT NULL,
                pickup_status TEXT NOT NULL DEFAULT 'assigned' CHECK (
                    pickup_status IN (
                        'assigned',
                        'collected',
                        'delivered',
                        'cancelled'
                    )
                ),
                assigned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                collected_at TEXT,
                delivered_at TEXT,
                FOREIGN KEY (donation_id) REFERENCES donations(id),
                FOREIGN KEY (ngo_id) REFERENCES organizations(id),
                FOREIGN KEY (volunteer_id) REFERENCES users(id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS status_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                donation_id INTEGER NOT NULL,
                actor_id INTEGER NOT NULL,
                old_status TEXT,
                new_status TEXT NOT NULL,
                description TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (donation_id) REFERENCES donations(id),
                FOREIGN KEY (actor_id) REFERENCES users(id)
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_donations_status
            ON donations(status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_donations_deadline
            ON donations(pickup_deadline)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_donations_donor
            ON donations(donor_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_matches_ngo
            ON matches(ngo_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_pickups_volunteer
            ON pickups(volunteer_id)
        """)