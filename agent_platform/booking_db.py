# The booking database (SQLite): tables, bookings, and the rules that
# prevent double bookings. No AI here: just data and checks.
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from agent_platform import client

DATA_DIR = client.DATA_DIR             # each client has its own data folder
DB_FILE = DATA_DIR / "bookings.db"

TABLES = [(1, 2), (2, 2), (3, 4), (4, 4), (5, 6), (6, 10)]   # (table number, seats)
BOOKING_HOURS = 2                    # a booking keeps its table for 2 hours
FIRST_BOOKING, LAST_BOOKING = "12:00", "21:00"
MAX_PEOPLE = 10                      # bigger groups: talk to staff (see policies)


def connect(db):
    db.parent.mkdir(parents=True, exist_ok=True)   # also creates data/ on a fresh copy
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row    # rows behave like dictionaries: row["name"]
    return con


def init_db(db=DB_FILE):
    """Create the two tables if they don't exist, and add the restaurant's tables once."""
    with connect(db) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS tables (
                           id    INTEGER PRIMARY KEY,
                           seats INTEGER NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS bookings (
                           id       INTEGER PRIMARY KEY AUTOINCREMENT,
                           table_id INTEGER NOT NULL REFERENCES tables(id),
                           name     TEXT NOT NULL,
                           phone    TEXT NOT NULL,
                           date     TEXT NOT NULL,      -- like 2026-11-29
                           time     TEXT NOT NULL,      -- like 20:00
                           people   INTEGER NOT NULL,
                           status   TEXT NOT NULL DEFAULT 'booked')""")
        if con.execute("SELECT COUNT(*) FROM tables").fetchone()[0] == 0:
            con.executemany("INSERT INTO tables (id, seats) VALUES (?, ?)", TABLES)


def minutes(hhmm):
    hours, mins = hhmm.split(":")
    return int(hours) * 60 + int(mins)


def check_request(day, time, people):
    """Return a problem as a sentence, or None if the request is fine."""
    if datetime.fromisoformat(f"{day} {time}") < datetime.now():
        return "That time has already passed."
    if not minutes(FIRST_BOOKING) <= minutes(time) <= minutes(LAST_BOOKING):
        return f"We take bookings between {FIRST_BOOKING} and {LAST_BOOKING}."
    if people > MAX_PEOPLE:
        return f"For more than {MAX_PEOPLE} people, please talk to our staff."
    return None


def find_free_table(day, time, people, db=DB_FILE):
    """The smallest table that fits the group and has no booking within 2 hours."""
    with connect(db) as con:
        tables = con.execute("SELECT id FROM tables WHERE seats >= ? ORDER BY seats, id",
                             (people,)).fetchall()
        for table in tables:
            taken = con.execute("""SELECT time FROM bookings
                                   WHERE table_id = ? AND date = ? AND status = 'booked'""",
                                (table["id"], day)).fetchall()
            clash = any(abs(minutes(row["time"]) - minutes(time)) < BOOKING_HOURS * 60
                        for row in taken)
            if not clash:
                return table["id"]
    return None


def book(name, phone, day, time, people, db=DB_FILE):
    """Save a booking and return its number, or None if no table is free."""
    table_id = find_free_table(day, time, people, db)
    if table_id is None:
        return None
    with connect(db) as con:
        cursor = con.execute("""INSERT INTO bookings (table_id, name, phone, date, time, people)
                                VALUES (?, ?, ?, ?, ?, ?)""",
                             (table_id, name, phone, day, time, people))
        return cursor.lastrowid


def find_booking(number, phone, db=DB_FILE):
    """The active booking with this number, only if it was made with this phone number."""
    with connect(db) as con:
        row = con.execute("""SELECT id, name, date, time, people FROM bookings
                             WHERE id = ? AND phone = ? AND status = 'booked'""", (number, phone)).fetchone()
        return dict(row) if row else None


def cancel_booking(number, phone, db=DB_FILE):
    """Cancel one booking; the phone number must match. Returns True if it was cancelled."""
    with connect(db) as con:
        cursor = con.execute("""UPDATE bookings SET status = 'cancelled'
                                WHERE id = ? AND phone = ? AND status = 'booked'""", (number, phone))
        return cursor.rowcount == 1


def bookings_on(day, db=DB_FILE):
    with connect(db) as con:
        rows = con.execute("""SELECT id, table_id, name, time, people, status FROM bookings
                              WHERE date = ? ORDER BY time, id""", (day,)).fetchall()
        return [dict(row) for row in rows]


# This part only runs when you start this file directly, to try it out.
# It uses a separate practice database, deleted at every run, so results are always the same.
if __name__ == "__main__":
    practice = DATA_DIR / "practice.db"
    practice.unlink(missing_ok=True)
    init_db(practice)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    print("Checks:")
    print("  4 people tomorrow 20:00 ->", check_request(tomorrow, "20:00", 4) or "OK")
    print("  2 people tomorrow 23:30 ->", check_request(tomorrow, "23:30", 2))
    print("  12 people tomorrow 20:00 ->", check_request(tomorrow, "20:00", 12))
    print()
    print("Karam, 4 people at 20:00 -> booking", book("Karam", "70111111", tomorrow, "20:00", 4, practice))
    print("Rami,  4 people at 20:30 -> booking", book("Rami", "71222222", tomorrow, "20:30", 4, practice))
    print("Sara,  2 people at 13:00 -> booking", book("Sara", "76333333", tomorrow, "13:00", 2, practice))
    for row in bookings_on(tomorrow, practice):
        print("   ", row)
    print()
    print("Cancel booking 1 with the wrong phone ->", cancel_booking(1, "71999999", practice))
    print("Cancel booking 1 with its phone       ->", cancel_booking(1, "70111111", practice))
    print("Lina,  4 people at 20:00 -> booking", book("Lina", "03444444", tomorrow, "20:00", 4, practice))
    for row in bookings_on(tomorrow, practice):
        print("   ", row)