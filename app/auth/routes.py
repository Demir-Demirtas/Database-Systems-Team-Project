"""Accounts & authentication — owner: Demir Demirtaş (FR-01 … FR-04, NFR-01, NFR-02)."""
import re

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from mysql.connector import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import execute, query

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@bp.before_app_request
def refresh_session_user():
    """DR-02, NFR-02: read role and is_active from the database on every request.

    The session only remembers who is logged in. If an admin suspends a user,
    deletes the account or changes the role, the next request already sees it.
    """
    user_id = session.get("user_id")
    if user_id is None or request.endpoint == "static":
        return None
    user = query(
        "SELECT full_name, role, is_active FROM users WHERE user_id = %s",
        (user_id,),
        one=True,
    )
    if user is None or not user["is_active"]:
        session.clear()
        flash("Your session has ended because this account is no longer active.", "warning")
        return redirect(url_for("auth.login"))
    session["full_name"] = user["full_name"]
    session["role"] = user["role"]
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    """FR-01: a guest registers as an attendee."""
    form = {"full_name": "", "email": ""}
    errors = {}
    if request.method == "POST":
        form["full_name"] = request.form.get("full_name", "").strip()
        form["email"] = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if not form["full_name"]:
            errors["full_name"] = "Full name is required."
        if not EMAIL_RE.match(form["email"]):
            errors["email"] = "Enter a valid e-mail address."
        if len(password) < 8:
            errors["password"] = "Password must be at least 8 characters."
        elif password != confirm:
            errors["confirm"] = "Passwords do not match."

        if not errors:
            try:
                execute(
                    "INSERT INTO users (email, password_hash, full_name, role) "
                    "VALUES (%s, %s, %s, 'attendee')",
                    (form["email"], generate_password_hash(password), form["full_name"]),
                )
            except IntegrityError:
                errors["email"] = "This e-mail address is already registered."
            else:
                flash("Registration successful. You can now log in.", "success")
                return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form, errors=errors)


@bp.route("/login", methods=["GET", "POST"])
def login():
    """FR-02: log in with e-mail and password."""
    email = ""
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = query(
            "SELECT user_id, full_name, password_hash, role, is_active "
            "FROM users WHERE email = %s",
            (email,),
            one=True,
        )
        if user is None or not check_password_hash(user["password_hash"], password):
            error = "Incorrect e-mail or password."
        elif not user["is_active"]:
            error = "This account has been suspended."
        else:
            session.clear()
            session.permanent = True
            session["user_id"] = user["user_id"]
            session["full_name"] = user["full_name"]
            session["role"] = user["role"]
            flash(f"Welcome, {user['full_name']}!", "success")
            next_url = request.args.get("next")
            if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("main.index"))

    return render_template("auth/login.html", email=email, error=error)


@bp.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.index"))


# TODO (Demir):
#   FR-03  /auth/account          — update name/password, deactivate or delete account
#   FR-04  /auth/organizer-apply  — create organizer_profiles row with status 'pending'
#          /admin approval of applications can live here or in the admin blueprint
