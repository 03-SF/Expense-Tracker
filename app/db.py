"""Database helpers: connection handling, schema setup and demo data."""
import os
import time
from datetime import date, timedelta

import pymysql
from pymysql.cursors import DictCursor
from flask import g

CATEGORIES = [
    ("Food", "food", "#FF6B35"),
    ("Transport", "transport", "#2D7FF9"),
    ("Bills", "bills", "#8A4DFF"),
    ("Shopping", "shopping", "#FF3D8B"),
    ("Health", "health", "#12B886"),
    ("Leisure", "leisure", "#FFC400"),
    ("Other", "other", "#7C8AA5"),
]

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS categories (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(40) NOT NULL UNIQUE,
        slug VARCHAR(40) NOT NULL UNIQUE,
        color CHAR(7) NOT NULL
    ) ENGINE=InnoDB
    """,
    """
    CREATE TABLE IF NOT EXISTS expenses (
        id INT AUTO_INCREMENT PRIMARY KEY,
        title VARCHAR(120) NOT NULL,
        amount DECIMAL(10, 2) NOT NULL,
        category_id INT NOT NULL,
        spent_on DATE NOT NULL,
        note VARCHAR(255) NULL,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CONSTRAINT fk_expense_category FOREIGN KEY (category_id) REFERENCES categories (id),
        INDEX idx_spent_on (spent_on)
    ) ENGINE=InnoDB
    """,
]

DEMO_ROWS = [
    ("Groceries at the weekly market", "5400.00", "food", 1, "Vegetables, fruit and eggs"),
    ("Lunch with the team", "1850.00", "food", 3, None),
    ("Ride to the office", "620.00", "transport", 2, "Two rides this week"),
    ("Fuel", "4500.00", "transport", 6, None),
    ("Electricity bill", "9800.00", "bills", 8, None),
    ("Internet package", "3200.00", "bills", 9, "Monthly renewal"),
    ("New backpack", "7250.00", "shopping", 11, None),
    ("Pharmacy", "1340.00", "health", 12, "Vitamins"),
    ("Cinema tickets", "2400.00", "leisure", 14, None),
    ("Birthday gift", "3000.00", "other", 16, None),
]


def _settings():
    return {
        "host": os.environ.get("DB_HOST", "localhost"),
        "port": int(os.environ.get("DB_PORT", "3306")),
        "user": os.environ.get("DB_USER", "tally"),
        "password": os.environ.get("DB_PASSWORD", "tally_pass"),
        "database": os.environ.get("DB_NAME", "expense_db"),
    }


def connect():
    return pymysql.connect(
        cursorclass=DictCursor,
        autocommit=True,
        charset="utf8mb4",
        **_settings(),
    )


def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def wait_for_database(retries=30, delay=2):
    """The database container can take a while to accept connections after it starts."""
    last_error = None
    for _ in range(retries):
        try:
            conn = connect()
            conn.close()
            return
        except pymysql.MySQLError as error:
            last_error = error
            time.sleep(delay)
    raise RuntimeError(f"Database did not become reachable: {last_error}")


def init_schema():
    conn = connect()
    try:
        with conn.cursor() as cur:
            for statement in SCHEMA:
                cur.execute(statement)
            cur.executemany(
                "INSERT IGNORE INTO categories (name, slug, color) VALUES (%s, %s, %s)",
                CATEGORIES,
            )
    finally:
        conn.close()


def seed_demo_data():
    """Fill an empty database with sample expenses dated in the current month."""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM expenses")
            if cur.fetchone()["n"] > 0:
                return
            cur.execute("SELECT id, slug FROM categories")
            ids = {row["slug"]: row["id"] for row in cur.fetchall()}
            today = date.today()
            for title, amount, slug, days_ago, note in DEMO_ROWS:
                spent_on = today - timedelta(days=min(days_ago, today.day - 1))
                cur.execute(
                    "INSERT INTO expenses (title, amount, category_id, spent_on, note) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (title, amount, ids[slug], spent_on, note),
                )
    finally:
        conn.close()
