"""Leave Manager - a small Flask web app for applying for and approving employee leave.

Run with:  python app.py   then open http://127.0.0.1:5000
"""
from functools import wraps

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

import db
import leave_rules

app = Flask(__name__)
app.secret_key = "change-this-secret-key-in-production"

MAX_FAILED_ATTEMPTS = 3


# ---------- Access control helpers ----------

def current_user():
    """Return the logged-in user row, or None."""
    user_id = session.get("user_id")
    return db.get_user_by_id(user_id) if user_id else None


def login_required(view):
    """Only allow logged-in users; others are sent to the login page."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            session.clear()
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def role_required(role):
    """Only allow users with the given role ('employee' or 'manager')."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if session.get("role") != role:
                flash(f"Only a {role} can open that page.", "error")
                return redirect(url_for("home"))
            return view(*args, **kwargs)
        return wrapper
    return decorator


# ---------- Login / logout ----------

@app.route("/")
def home():
    """Send each user to the dashboard that matches their role."""
    user = current_user()
    if user is None:
        return redirect(url_for("login"))
    if user["role"] == "manager":
        return redirect(url_for("manager_dashboard"))
    return redirect(url_for("employee_dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(url_for("home"))

    locked = False
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        error, locked = attempt_login(username, password)
        if error is None:
            return redirect(url_for("home"))
        flash(error, "error")
    return render_template("login.html", locked=locked)


def attempt_login(username, password):
    """Try to log in. Returns (error_message, is_locked); error_message is None on success."""
    if db.get_failed_attempts(username) >= MAX_FAILED_ATTEMPTS:
        return "Login blocked after 3 failed attempts. Please contact the administrator.", True

    user = db.get_user_by_username(username)
    if user is not None and check_password_hash(user["password_hash"], password):
        db.clear_failed_attempts(username)
        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        session["name"] = user["full_name"]
        return None, False

    failed = db.record_failed_attempt(username)
    if failed >= MAX_FAILED_ATTEMPTS:
        return "Login blocked after 3 failed attempts. Please contact the administrator.", True
    remaining = MAX_FAILED_ATTEMPTS - failed
    return f"Wrong username or password. {remaining} attempt(s) left.", False


@app.route("/logout")
def logout():
    """End the session completely."""
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# ---------- Employee pages ----------

@app.route("/employee")
@role_required("employee")
def employee_dashboard():
    user = current_user()
    requests_list = db.get_leave_requests_for_user(user["id"])
    return render_template("employee_dashboard.html", user=user, leave_requests=requests_list)


@app.route("/apply", methods=["GET", "POST"])
@role_required("employee")
def apply_leave():
    user = current_user()
    if request.method == "POST":
        from_text = request.form.get("from_date", "")
        to_text = request.form.get("to_date", "")
        reason = request.form.get("reason", "")

        existing = db.get_active_leaves_for_user(user["id"])
        error, from_date, to_date, days = leave_rules.validate_leave_request(
            from_text, to_text, reason, existing
        )
        if error:
            flash(error, "error")
            return render_template("apply_leave.html", user=user, form=request.form)

        db.create_leave_request(user["id"], from_date.isoformat(), to_date.isoformat(),
                                days, reason.strip())
        flash(f"Leave request submitted for {days} day(s). Waiting for approval.", "success")
        return redirect(url_for("employee_dashboard"))
    return render_template("apply_leave.html", user=user, form={})


# ---------- Manager pages ----------

@app.route("/manager")
@role_required("manager")
def manager_dashboard():
    return render_template(
        "manager_dashboard.html",
        pending=db.get_requests_by_status(pending=True),
        processed=db.get_requests_by_status(pending=False),
    )


@app.route("/leave/<int:request_id>/<action>", methods=["POST"])
@role_required("manager")
def decide_leave(request_id, action):
    """Approve or reject one pending request."""
    if action == "approve":
        success, message = db.approve_request(request_id)
    elif action == "reject":
        success, message = db.reject_request(request_id)
    else:
        flash("Unknown action.", "error")
        return redirect(url_for("manager_dashboard"))
    flash(message, "success" if success else "error")
    return redirect(url_for("manager_dashboard"))


if __name__ == "__main__":
    db.init_db()
    app.run(debug=True)
