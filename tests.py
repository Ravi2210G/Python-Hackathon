"""Automated tests covering every rule in the problem statement. Run: python tests.py"""
import os
import tempfile
import unittest
from datetime import date, timedelta

import db
import app as app_module
from leave_rules import count_leave_days


def next_weekday(weekday, start=None, min_days_ahead=7):
    """Return the next date (>= today + min_days_ahead) falling on the given weekday (Mon=0)."""
    d = (start or date.today()) + timedelta(days=min_days_ahead)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


class LeaveManagerTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        db.DATABASE = self.path
        db.init_db()
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def tearDown(self):
        os.remove(self.path)

    def login(self, username, password, client=None):
        return (client or self.client).post("/login", data={"username": username, "password": password},
                                            follow_redirects=True)

    def apply(self, frm, to, reason="Family event"):
        return self.client.post("/apply", data={"from_date": str(frm), "to_date": str(to), "reason": reason},
                                follow_redirects=True)

    # ---- 1. Login and session ----
    def test_wrong_password_shows_error(self):
        self.assertIn(b"Wrong username or password", self.login("alice", "bad").data)

    def test_blocked_after_three_failures_even_with_correct_password(self):
        for _ in range(3):
            self.login("alice", "bad")
        resp = self.login("alice", "alice123")
        self.assertIn(b"Login blocked", resp.data)
        self.assertEqual(self.client.get("/employee").status_code, 302)

    def test_pages_need_login(self):
        for url in ["/employee", "/apply", "/manager"]:
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_logout_ends_session(self):
        self.login("alice", "alice123")
        self.client.get("/logout")
        self.assertEqual(self.client.get("/employee").status_code, 302)

    # ---- 2. Balance ----
    def test_starts_with_12_days(self):
        resp = self.login("alice", "alice123")
        self.assertIn(b"12", resp.data)
        self.assertEqual(db.get_user_by_username("alice")["leave_balance"], 12)

    # ---- 3. Applying ----
    def test_past_from_date_rejected(self):
        self.login("alice", "alice123")
        y = date.today() - timedelta(days=1)
        self.assertIn(b"cannot be in the past", self.apply(y, date.today()).data)

    def test_to_before_from_rejected(self):
        self.login("alice", "alice123")
        d = next_weekday(0)
        self.assertIn(b"cannot be before", self.apply(d, d - timedelta(days=1)).data)

    def test_overlap_rejected(self):
        self.login("alice", "alice123")
        d = next_weekday(0)
        self.apply(d, d + timedelta(days=2))
        self.assertIn(b"overlap", self.apply(d + timedelta(days=1), d + timedelta(days=4)).data)

    def test_overlap_allowed_after_rejection(self):
        self.login("alice", "alice123")
        d = next_weekday(0)
        self.apply(d, d + timedelta(days=1))
        mgr = app_module.app.test_client()
        self.login("manager", "manager123", mgr)
        mgr.post("/leave/1/reject")
        self.assertIn(b"Waiting for approval", self.apply(d, d + timedelta(days=1)).data)

    # ---- 4. Approval and balance ----
    def test_sundays_not_counted(self):
        mon = next_weekday(0)
        self.assertEqual(count_leave_days(mon, mon + timedelta(days=6)), 6)  # Mon..Sun -> 6
        self.assertEqual(count_leave_days(mon + timedelta(days=6), mon + timedelta(days=6)), 0)

    def test_sunday_only_request_rejected(self):
        self.login("alice", "alice123")
        sun = next_weekday(6)
        self.assertIn(b"only contain Sundays", self.apply(sun, sun).data)

    def test_approve_reduces_balance(self):
        self.login("alice", "alice123")
        mon = next_weekday(0)
        self.apply(mon, mon + timedelta(days=6))  # 6 days
        mgr = app_module.app.test_client()
        self.login("manager", "manager123", mgr)
        resp = mgr.post("/leave/1/approve", follow_redirects=True)
        self.assertIn(b"Leave approved", resp.data)
        self.assertEqual(db.get_user_by_username("alice")["leave_balance"], 6)

    def test_approval_blocked_when_exceeds_balance(self):
        self.login("alice", "alice123")
        mon = next_weekday(0)
        self.apply(mon, mon + timedelta(days=13))  # 12 working days
        self.apply(mon + timedelta(days=21), mon + timedelta(days=22))  # 2 days
        mgr = app_module.app.test_client()
        self.login("manager", "manager123", mgr)
        mgr.post("/leave/1/approve")
        self.assertEqual(db.get_user_by_username("alice")["leave_balance"], 0)
        resp = mgr.post("/leave/2/approve", follow_redirects=True)
        self.assertIn(b"Cannot approve", resp.data)
        self.assertEqual(db.get_user_by_username("alice")["leave_balance"], 0)

    def test_cannot_approve_twice(self):
        self.login("alice", "alice123")
        mon = next_weekday(0)
        self.apply(mon, mon)
        mgr = app_module.app.test_client()
        self.login("manager", "manager123", mgr)
        mgr.post("/leave/1/approve")
        mgr.post("/leave/1/approve")
        self.assertEqual(db.get_user_by_username("alice")["leave_balance"], 11)

    # ---- 5. Dashboards ----
    def test_manager_sees_pending_with_name_and_days(self):
        self.login("alice", "alice123")
        mon = next_weekday(0)
        self.apply(mon, mon + timedelta(days=2))
        mgr = app_module.app.test_client()
        resp = self.login("manager", "manager123", mgr)
        self.assertIn(b"Alice Sharma", resp.data)
        self.assertIn(b"Pending Requests (1)", resp.data)

    def test_manager_cannot_apply(self):
        self.login("manager", "manager123")
        self.assertEqual(self.client.get("/apply").status_code, 302)
        d = next_weekday(0)
        self.apply(d, d)
        self.assertEqual(len(db.get_requests_by_status(pending=True)), 0)

    def test_employee_cannot_open_manager_page_or_approve(self):
        self.login("alice", "alice123")
        self.assertEqual(self.client.get("/manager").status_code, 302)
        self.assertEqual(self.client.post("/leave/1/approve").status_code, 302)


if __name__ == "__main__":
    unittest.main(verbosity=2)
