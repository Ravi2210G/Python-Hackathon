"""Database layer: all SQL lives here so app.py stays focused on routing."""
import os
import sqlite3
from contextlib import contextmanager

from werkzeug.security import generate_password_hash

DATABASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "leave_manager.db")
INITIAL_LEAVE_BALANCE = 12

# Demo accounts created on first run: (username, password, full name, role)
SEED_USERS = [
    ("manager", "manager123", "Meera Manager", "manager"),
    ("alice", "alice123", "Alice Sharma", "employee"),
    ("bob", "bob123", "Bob Verma", "employee"),
    ("carol", "carol123", "Carol Singh", "employee"),
]


@contextmanager
def db_connection():
    """Open a connection, commit on success, roll back on error, always close."""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """Create tables and insert demo users if the database is empty."""
    with db_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('employee', 'manager')),
                leave_balance INTEGER NOT NULL DEFAULT 12
            );
            CREATE TABLE IF NOT EXISTS leave_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                from_date TEXT NOT NULL,
                to_date TEXT NOT NULL,
                days INTEGER NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK (status IN ('Pending', 'Approved', 'Rejected')),
                applied_on TEXT NOT NULL DEFAULT (date('now'))
            );
            CREATE TABLE IF NOT EXISTS login_attempts (
                username TEXT PRIMARY KEY,
                failed_count INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            for username, password, full_name, role in SEED_USERS:
                conn.execute(
                    "INSERT INTO users (username, password_hash, full_name, role, leave_balance) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (username, generate_password_hash(password), full_name, role,
                     INITIAL_LEAVE_BALANCE),
                )


# ---------- Users and login attempts ----------

def get_user_by_username(username):
    with db_connection() as conn:
        return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def get_user_by_id(user_id):
    with db_connection() as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def get_failed_attempts(username):
    with db_connection() as conn:
        row = conn.execute(
            "SELECT failed_count FROM login_attempts WHERE username = ?", (username,)
        ).fetchone()
        return row["failed_count"] if row else 0


def record_failed_attempt(username):
    """Add one failed attempt for this username and return the new total."""
    with db_connection() as conn:
        conn.execute(
            "INSERT INTO login_attempts (username, failed_count) VALUES (?, 1) "
            "ON CONFLICT(username) DO UPDATE SET failed_count = failed_count + 1",
            (username,),
        )
        return conn.execute(
            "SELECT failed_count FROM login_attempts WHERE username = ?", (username,)
        ).fetchone()["failed_count"]


def clear_failed_attempts(username):
    with db_connection() as conn:
        conn.execute("DELETE FROM login_attempts WHERE username = ?", (username,))


# ---------- Leave requests ----------

def get_leave_requests_for_user(user_id):
    with db_connection() as conn:
        return conn.execute(
            "SELECT * FROM leave_requests WHERE user_id = ? ORDER BY from_date DESC, id DESC",
            (user_id,),
        ).fetchall()


def get_active_leaves_for_user(user_id):
    """Pending and Approved leaves, used for the overlap check."""
    with db_connection() as conn:
        return conn.execute(
            "SELECT from_date, to_date FROM leave_requests "
            "WHERE user_id = ? AND status IN ('Pending', 'Approved')",
            (user_id,),
        ).fetchall()


def get_requests_by_status(pending):
    """Return pending requests (pending=True) or already-decided ones, with employee names."""
    comparison = "=" if pending else "!="
    with db_connection() as conn:
        return conn.execute(
            f"SELECT lr.*, u.full_name, u.leave_balance FROM leave_requests lr "
            f"JOIN users u ON u.id = lr.user_id "
            f"WHERE lr.status {comparison} 'Pending' ORDER BY lr.from_date, lr.id"
        ).fetchall()


def create_leave_request(user_id, from_date, to_date, days, reason):
    with db_connection() as conn:
        conn.execute(
            "INSERT INTO leave_requests (user_id, from_date, to_date, days, reason) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, from_date, to_date, days, reason),
        )


def approve_request(request_id):
    """Approve a pending request and deduct the balance. Returns (success, message)."""
    with db_connection() as conn:
        row = conn.execute(
            "SELECT lr.*, u.full_name, u.leave_balance FROM leave_requests lr "
            "JOIN users u ON u.id = lr.user_id WHERE lr.id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            return False, "Leave request not found."
        if row["status"] != "Pending":
            return False, "This request has already been processed."
        if row["days"] > row["leave_balance"]:
            return False, (f"Cannot approve: {row['full_name']} requested {row['days']} day(s) "
                           f"but only has {row['leave_balance']} day(s) left.")
        conn.execute("UPDATE users SET leave_balance = leave_balance - ? WHERE id = ?",
                     (row["days"], row["user_id"]))
        conn.execute("UPDATE leave_requests SET status = 'Approved' WHERE id = ?", (request_id,))
        return True, f"Leave approved for {row['full_name']}. Balance reduced by {row['days']} day(s)."


def reject_request(request_id):
    """Reject a pending request. Balance is untouched. Returns (success, message)."""
    with db_connection() as conn:
        row = conn.execute(
            "SELECT lr.status, u.full_name FROM leave_requests lr "
            "JOIN users u ON u.id = lr.user_id WHERE lr.id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            return False, "Leave request not found."
        if row["status"] != "Pending":
            return False, "This request has already been processed."
        conn.execute("UPDATE leave_requests SET status = 'Rejected' WHERE id = ?", (request_id,))
        return True, f"Leave rejected for {row['full_name']}."
