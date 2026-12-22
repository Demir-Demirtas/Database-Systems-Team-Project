"""Accounts & authentication — owner: Demir Demirtaş (FR-01 … FR-04, FR-07, NFR-01, NFR-02)."""
import re
import secrets
from contextlib import contextmanager
from datetime import date, datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error, IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import execute, get_db, query, transaction
from .decorators import login_required, role_required

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Deleted accounts get an address under the reserved .invalid domain (RFC 2606), and a deleted
# organizer's profile gets this name. Nobody can register or apply with them, so they never clash.
RESERVED_EMAIL_SUFFIX = ".invalid"
DELETED_ORGANIZER = "Deleted organizer"
# Column sizes of sql/schema.sql; longer input is refused with a message instead of a MySQL error.
NAME_MAX, EMAIL_MAX, PHONE_MAX = 100, 255, 20
# POST routes that do not act on a logged-in account (the other modules' tests log in without a token).
CSRF_EXEMPT = {"auth.login", "auth.register"}


@bp.before_request
def protect_account_forms():
    """CSRF protection for the forms of this blueprint (same approach as the other modules)."""
    if request.method == "POST" and request.endpoint not in CSRF_EXEMPT:
        token = session.get("auth_csrf", "")
        submitted = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
            abort(403)


@bp.app_context_processor
def auth_template_helpers():
    def auth_csrf_token():
        if "auth_csrf" not in session:
            session["auth_csrf"] = secrets.token_urlsafe(32)
        return session["auth_csrf"]
    return {"auth_csrf_token": auth_csrf_token}


def safe_next(url):
    r"""Return url only if it is a path on this site, otherwise None (no open redirect).

    Browsers ignore tabs and new lines inside a URL and treat a backslash like a slash, so a
    value such as "/<TAB>/evil.example" or "/\evil.example" would lead to another site; such
    values are refused.
    """
    if not url or not url.startswith("/") or url.startswith("//"):
        return None
    if "\\" in url or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        return None
    return url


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
        elif len(form["full_name"]) > NAME_MAX:
            errors["full_name"] = f"Full name can be at most {NAME_MAX} characters."
        if len(form["email"]) > EMAIL_MAX:
            errors["email"] = f"The e-mail address can be at most {EMAIL_MAX} characters."
        elif not EMAIL_RE.match(form["email"]) or form["email"].endswith(RESERVED_EMAIL_SUFFIX):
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
            except Error:               # e.g. a CHECK constraint the checks above did not foresee
                errors["email"] = "The account could not be created. Please check the fields and try again."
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
            next_url = safe_next(request.args.get("next"))
            if next_url:
                return redirect(next_url)
            return redirect(url_for("main.index"))

    return render_template("auth/login.html", email=email, error=error)


@bp.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.index"))


# ---------------------------------------------------------------- shared SQL
# Q-04: may the row be physically deleted? (same as sql/accounts_queries.sql)
CAN_HARD_DELETE = (
    "SELECT NOT (EXISTS (SELECT 1 FROM orders o WHERE o.user_id = %s)"
    "         OR EXISTS (SELECT 1 FROM venues v WHERE v.created_by = %s)"
    "         OR EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = %s)"
    "         OR EXISTS (SELECT 1 FROM organizer_applications r WHERE r.reviewed_by = %s)) AS can_hard_delete"
)
UPCOMING_EVENTS = (
    "SELECT COUNT(*) AS n FROM events "
    "WHERE organizer_id = %s AND status = 'published' AND end_time > NOW()"
)
UPCOMING_PAID_ORDERS = (
    "SELECT COUNT(DISTINCT o.order_id) AS n FROM orders o "
    "JOIN tickets t ON t.order_id = o.order_id "
    "JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id "
    "JOIN events e ON e.event_id = tt.event_id "
    "WHERE o.user_id = %s AND o.status = 'paid' AND e.status = 'published' AND e.end_time > NOW()"
)
APPROVE_UPDATE_PROFILE = (
    "UPDATE organizer_profiles op "
    "JOIN organizer_applications a ON a.user_id = op.user_id AND a.application_no = %s "
    "SET op.organization_name = a.organization_name, op.description = a.description, "
    "    op.website = a.website, op.contact_phone = a.contact_phone, "
    "    op.status = 'approved', op.approved_at = NOW(), op.revoked_at = NULL "
    "WHERE op.user_id = %s"
)
APPROVE_INSERT_PROFILE = (
    "INSERT INTO organizer_profiles (user_id, organization_name, description, website, contact_phone) "
    "SELECT a.user_id, a.organization_name, a.description, a.website, a.contact_phone "
    "FROM organizer_applications a WHERE a.user_id = %s AND a.application_no = %s "
    "AND NOT EXISTS (SELECT 1 FROM organizer_profiles p WHERE p.user_id = %s)"
)
APPLICATION_HISTORY = (
    "SELECT a.application_no, a.organization_name, a.status, a.applied_at, a.reviewed_at, "
    "       r.full_name AS reviewer "
    "FROM organizer_applications a LEFT JOIN users r ON r.user_id = a.reviewed_by "
    "WHERE a.user_id = %s ORDER BY a.application_no DESC"
)


def _clean(value, limit):
    value = (value or "").strip()
    return value[:limit] if value else None


# ---------------------------------------------------------------- FR-03 account page
@bp.route("/account")
@login_required
def account():
    uid = session["user_id"]
    user = query("SELECT user_id, email, full_name, role, created_at FROM users WHERE user_id = %s",
                 (uid,), one=True)
    profile = query("SELECT organization_name, status, approved_at, revoked_at "
                    "FROM organizer_profiles WHERE user_id = %s", (uid,), one=True)
    history = query(APPLICATION_HISTORY, (uid,))
    return render_template("auth/account.html", user=user, profile=profile, history=history)


@bp.route("/account/name", methods=["POST"])
@login_required
def change_name():
    name = request.form.get("full_name", "").strip()
    if not name or len(name) > 100:
        flash("Full name must be between 1 and 100 characters.", "danger")
    else:
        execute("UPDATE users SET full_name = %s WHERE user_id = %s AND deleted_at IS NULL",
                (name, session["user_id"]))
        session["full_name"] = name
        flash("Your name has been updated.", "success")
    return redirect(url_for("auth.account"))


@bp.route("/account/password", methods=["POST"])
@login_required
def change_password():
    current = request.form.get("current", "")
    new = request.form.get("password", "")
    confirm = request.form.get("confirm", "")
    row = query("SELECT password_hash FROM users WHERE user_id = %s", (session["user_id"],), one=True)
    if not check_password_hash(row["password_hash"], current):
        flash("Your current password is not correct.", "danger")
    elif len(new) < 8:
        flash("The new password must be at least 8 characters.", "danger")
    elif new != confirm:
        flash("The new passwords do not match.", "danger")
    else:
        execute("UPDATE users SET password_hash = %s WHERE user_id = %s",
                (generate_password_hash(new), session["user_id"]))
        flash("Your password has been changed.", "success")
    return redirect(url_for("auth.account"))


class LeaveRefused(Exception):
    """The account may not be deactivated or deleted now; args[0] is the message for the user."""


@contextmanager
def _fresh_transaction():
    """A transaction that sees the latest committed rows. The SELECT of refresh_session_user left a
    read snapshot open on this connection; committing first ends it."""
    get_db().commit()
    with transaction() as cur:
        yield cur


def _lock_for_leaving(cur, uid):
    """Lock the user row, then check that the account may close (FR-03).

    The checks run inside the same transaction as the update, after the lock: a ticket purchase
    (tickets module) and a new or published event (events module) lock the same user row first,
    so none of them can slip in between this check and the deactivation or deletion."""
    cur.execute("SELECT user_id FROM users WHERE user_id = %s FOR UPDATE", (uid,))
    cur.fetchall()
    if session.get("role") == "admin":
        raise LeaveRefused("Administrator accounts cannot be closed from this page.")
    cur.execute(UPCOMING_EVENTS, (uid,))
    if cur.fetchone()["n"] > 0:
        raise LeaveRefused("You still have upcoming or ongoing published events. Cancel them or wait until they end.")
    cur.execute(UPCOMING_PAID_ORDERS, (uid,))
    if cur.fetchone()["n"] > 0:
        # the seats would stay taken by an account that can no longer show its ticket codes
        raise LeaveRefused("You have paid orders for upcoming events. Cancel them under My tickets first.")


def _password_ok(uid):
    row = query("SELECT password_hash FROM users WHERE user_id = %s", (uid,), one=True)
    return row is not None and check_password_hash(row["password_hash"], request.form.get("password", ""))


@bp.route("/account/deactivate", methods=["POST"])
@login_required
def deactivate():
    uid = session["user_id"]
    if not _password_ok(uid):
        flash("Password is not correct.", "danger")
        return redirect(url_for("auth.account"))
    try:
        with _fresh_transaction() as cur:
            _lock_for_leaving(cur, uid)
            cur.execute("UPDATE users SET is_active = FALSE WHERE user_id = %s", (uid,))
    except LeaveRefused as e:
        flash(str(e), "danger")
        return redirect(url_for("auth.account"))
    except Error:
        flash("The account could not be deactivated. Please try again.", "danger")
        return redirect(url_for("auth.account"))
    session.clear()
    flash("Your account has been deactivated. Contact an administrator to re-activate it.", "info")
    return redirect(url_for("main.index"))


@bp.route("/account/delete", methods=["POST"])
@login_required
def delete_account():
    """FR-03: delete the row if nothing refers to it (Q-04), otherwise anonymize it.

    Orders, tickets and past events must stay for the organizers' sales reports,
    so an account that has them keeps its row with the personal data removed: name, e-mail,
    password, and the organizer's contact details in the profile and in every application.
    """
    uid = session["user_id"]
    if not _password_ok(uid):
        flash("Password is not correct.", "danger")
        return redirect(url_for("auth.account"))
    try:
        with _fresh_transaction() as cur:
            _lock_for_leaving(cur, uid)
            cur.execute(CAN_HARD_DELETE, (uid, uid, uid, uid))
            if cur.fetchone()["can_hard_delete"]:
                # applications, profile, follows and favorites go with ON DELETE CASCADE
                cur.execute("DELETE FROM users WHERE user_id = %s", (uid,))
            else:
                cur.execute("DELETE FROM follows WHERE user_id = %s OR organizer_id = %s", (uid, uid))
                cur.execute("DELETE FROM favorites WHERE user_id = %s", (uid,))
                cur.execute("DELETE FROM organizer_applications WHERE user_id = %s AND status = 'pending'", (uid,))
                cur.execute("UPDATE organizer_profiles SET status = 'revoked', revoked_at = NOW() "
                            "WHERE user_id = %s AND status = 'approved'", (uid,))
                # the organization name is freed for others; past events show "Deleted organizer #id"
                for table in ("organizer_profiles", "organizer_applications"):
                    cur.execute(f"UPDATE {table} SET organization_name = CONCAT(%s, ' #', user_id), "
                                "description = NULL, website = NULL, contact_phone = NULL WHERE user_id = %s",
                                (DELETED_ORGANIZER, uid))
                cur.execute(
                    "UPDATE users SET email = CONCAT('deleted-', user_id, '@deleted.invalid'), "
                    "full_name = 'Deleted user', password_hash = %s, role = 'attendee', "
                    "is_active = FALSE, deleted_at = NOW() WHERE user_id = %s",
                    (generate_password_hash(secrets.token_urlsafe(32)), uid))
    except LeaveRefused as e:
        flash(str(e), "danger")
        return redirect(url_for("auth.account"))
    except Error:
        flash("The account could not be deleted. Please try again.", "danger")
        return redirect(url_for("auth.account"))
    session.clear()
    flash("Your account has been deleted.", "info")
    return redirect(url_for("main.index"))


# ---------------------------------------------------------------- FR-04 organizer application
@bp.route("/organizer-apply", methods=["GET", "POST"])
@login_required
def organizer_apply():
    uid = session["user_id"]
    history = query(APPLICATION_HISTORY, (uid,))
    pending = next((a for a in history if a["status"] == "pending"), None)
    last = query("SELECT organization_name, description, website, contact_phone FROM organizer_applications "
                 "WHERE user_id = %s ORDER BY application_no DESC LIMIT 1", (uid,), one=True)
    form = dict(last or {"organization_name": "", "description": "", "website": "", "contact_phone": ""})
    errors = {}
    can_apply = session.get("role") == "attendee" and pending is None

    if request.method == "POST":
        if not can_apply:
            abort(403)
        form = {k: request.form.get(k, "").strip() for k in
                ("organization_name", "description", "website", "contact_phone")}
        if not form["organization_name"] or len(form["organization_name"]) > 100:
            errors["organization_name"] = "Organization name is required (at most 100 characters)."
        elif form["organization_name"].lower().startswith(DELETED_ORGANIZER.lower()):
            errors["organization_name"] = "Choose another organization name."
        elif query("SELECT 1 FROM organizer_profiles WHERE organization_name = %s AND user_id <> %s",
                   (form["organization_name"], uid), one=True):
            errors["organization_name"] = "Another organizer already uses this name."
        if len(form["description"]) > 2000:
            errors["description"] = "The description can be at most 2,000 characters."
        if len(form["website"]) > 255:
            errors["website"] = "The website address can be at most 255 characters."
        elif form["website"] and not re.match(r"^https?://\S+$", form["website"]):
            errors["website"] = "Website must start with http:// or https://."
        if form["contact_phone"] and (len(form["contact_phone"]) > PHONE_MAX
                                      or not re.match(r"^\+?[0-9 ()-]{7,20}$", form["contact_phone"])):
            errors["contact_phone"] = "Enter a valid phone number."
        if not errors:
            try:
                with _fresh_transaction() as cur:
                    # lock the user row so two submissions cannot get the same application_no
                    cur.execute("SELECT user_id FROM users WHERE user_id = %s AND is_active = TRUE FOR UPDATE",
                                (uid,))
                    cur.fetchall()
                    cur.execute("SELECT COALESCE(MAX(application_no), 0) + 1 AS n "
                                "FROM organizer_applications WHERE user_id = %s", (uid,))
                    n = cur.fetchone()["n"]
                    cur.execute(
                        "INSERT INTO organizer_applications "
                        "(user_id, application_no, organization_name, description, website, contact_phone) "
                        "VALUES (%s, %s, %s, %s, %s, %s)",
                        (uid, n, form["organization_name"], _clean(form["description"], 65000),
                         _clean(form["website"], 255), _clean(form["contact_phone"], 20)))
            except IntegrityError:      # uq_one_pending_application: a second tab was faster
                flash("You already have a pending application.", "warning")
            except Error:
                flash("The application could not be sent. Please check the fields and try again.", "danger")
            else:
                flash("Your application has been sent. An administrator will review it.", "success")
            return redirect(url_for("auth.organizer_apply"))

    return render_template("auth/organizer_apply.html", history=history, pending=pending,
                           can_apply=can_apply, form=form, errors=errors)


# ---------------------------------------------------------------- FR-04, FR-07 admin review
@bp.route("/applications")
@role_required("admin")
def applications():
    pending = query(  # Q-01
        "SELECT a.user_id, u.full_name, u.email, a.application_no, a.organization_name, a.description, "
        "       a.website, a.contact_phone, a.applied_at, "
        "       TIMESTAMPDIFF(DAY, a.applied_at, NOW()) AS days_waiting, "
        "       (SELECT COUNT(*) FROM organizer_applications p "
        "        WHERE p.user_id = a.user_id AND p.status = 'rejected') AS earlier_rejections, "
        "       (SELECT COUNT(*) FROM orders o WHERE o.user_id = a.user_id AND o.status = 'paid') AS paid_orders "
        "FROM organizer_applications a JOIN users u ON u.user_id = a.user_id "
        "WHERE a.status = 'pending' AND u.is_active = TRUE "
        "ORDER BY a.applied_at, a.user_id")
    organizers = query(
        "SELECT op.user_id, op.organization_name, op.approved_at, u.full_name, u.email, "
        "       (SELECT COUNT(*) FROM events e WHERE e.organizer_id = op.user_id "
        "        AND e.status = 'published' AND e.end_time > NOW()) AS upcoming_events "
        "FROM organizer_profiles op JOIN users u ON u.user_id = op.user_id "
        "WHERE op.status = 'approved' ORDER BY op.organization_name")
    reviewed = query(
        "SELECT a.user_id, u.full_name, a.application_no, a.organization_name, a.status, a.reviewed_at, "
        "       r.full_name AS reviewer "
        "FROM organizer_applications a JOIN users u ON u.user_id = a.user_id "
        "JOIN users r ON r.user_id = a.reviewed_by "
        "WHERE a.status <> 'pending' ORDER BY a.reviewed_at DESC LIMIT 20")
    return render_template("auth/applications.html", pending=pending, organizers=organizers, reviewed=reviewed)


# Q-02: monthly registrations and organizer-application funnel (FR-01, FR-04, FR-08).
# A user can have several applications, so users are counted with DISTINCT.
MONTHLY_FUNNEL = (
    "SELECT YEAR(u.created_at) AS reg_year, MONTH(u.created_at) AS reg_month, "
    "       COUNT(DISTINCT u.user_id) AS new_users, "
    "       COUNT(DISTINCT a.user_id) AS users_who_applied, "
    "       COUNT(a.user_id) AS applications, "
    "       COALESCE(SUM(a.status = 'approved'), 0) AS approved, "
    "       COALESCE(SUM(a.status = 'rejected'), 0) AS rejected, "
    "       ROUND(100 * SUM(a.status = 'approved') / NULLIF(SUM(a.status <> 'pending'), 0), 1) "
    "         AS approval_rate_pct "
    "FROM users u LEFT JOIN organizer_applications a ON a.user_id = u.user_id "
    "WHERE u.created_at >= %s AND u.created_at < %s "
    "GROUP BY YEAR(u.created_at), MONTH(u.created_at) "
    "ORDER BY reg_year, reg_month")

# Q-03: organizer directory, most-followed first (FR-04, FR-09, FR-17).
# Two correlated subqueries instead of joining two 1:N tables, so the counts are not multiplied.
ORGANIZER_DIRECTORY = (
    "SELECT op.user_id, op.organization_name, op.website, "
    "       (SELECT COUNT(*) FROM events e WHERE e.organizer_id = op.user_id "
    "        AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events, "
    "       (SELECT COUNT(*) FROM follows f JOIN users fu ON fu.user_id = f.user_id AND fu.is_active = TRUE "
    "        WHERE f.organizer_id = op.user_id) AS followers "
    "FROM organizer_profiles op JOIN users u ON u.user_id = op.user_id "
    "WHERE op.status = 'approved' AND u.is_active = TRUE "
    "ORDER BY followers DESC, op.organization_name "
    "LIMIT %s")
DIRECTORY_SIZE = 10
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _month_start(d, add=0):
    """First day of the month of d, moved by `add` months."""
    m = d.year * 12 + d.month - 1 + add
    return date(m // 12, m % 12 + 1, 1)


@bp.route("/statistics")
@role_required("admin")
def statistics():
    """Admin page: registrations and the application funnel per month (Q-02) for a date range."""
    today = date.today()
    defaults = {"from": _month_start(today, -11).isoformat(), "to": _month_start(today, 1).isoformat()}
    form = {k: request.args.get(k, defaults[k]).strip() for k in defaults}
    errors = {}
    parsed = {}
    for key, label in (("from", "Start date"), ("to", "End date")):
        try:
            parsed[key] = datetime.strptime(form[key], "%Y-%m-%d").date()
        except ValueError:
            errors[key] = f"{label} must be a date such as 2026-09-01."
    if not errors and parsed["from"] >= parsed["to"]:
        errors["to"] = "The end date must be after the start date."
    if not errors and (parsed["to"] - parsed["from"]).days > 5 * 366:
        errors["to"] = "Choose a range of at most five years."
    rows = []
    if not errors:
        rows = query(MONTHLY_FUNNEL, (parsed["from"], parsed["to"]))
    totals = {k: sum(r[k] for r in rows) for k in ("new_users", "users_who_applied", "applications",
                                                    "approved", "rejected")}
    decided = totals["approved"] + totals["rejected"]
    totals["approval_rate_pct"] = round(100 * totals["approved"] / decided, 1) if decided else None
    return render_template("auth/statistics.html", form=form, errors=errors, rows=rows, totals=totals,
                           month_names=MONTH_NAMES)


@bp.route("/organizers")
def organizers():
    """Public page: the most-followed approved organizers with their upcoming events (Q-03)."""
    rows = query(ORGANIZER_DIRECTORY, (DIRECTORY_SIZE,))
    return render_template("auth/organizers.html", rows=rows, size=DIRECTORY_SIZE)


@bp.route("/applications/<int:user_id>/<int:application_no>/<decision>", methods=["POST"])
@role_required("admin")
def review_application(user_id, application_no, decision):
    if decision not in ("approve", "reject"):
        abort(404)
    admin_id = session["user_id"]
    try:
        with transaction() as cur:
            # NFR-07: lock the application so two admins cannot review it at the same time
            cur.execute("SELECT a.status, u.role, u.is_active FROM organizer_applications a "
                        "JOIN users u ON u.user_id = a.user_id "
                        "WHERE a.user_id = %s AND a.application_no = %s FOR UPDATE",
                        (user_id, application_no))
            app_row = cur.fetchone()
            if app_row is None or app_row["status"] != "pending":
                flash("This application has already been reviewed.", "warning")
                return redirect(url_for("auth.applications"))
            if user_id == admin_id:
                abort(403)
            cur.execute("UPDATE organizer_applications SET status = %s, reviewed_at = NOW(), reviewed_by = %s "
                        "WHERE user_id = %s AND application_no = %s AND status = 'pending'",
                        ("approved" if decision == "approve" else "rejected", admin_id, user_id, application_no))
            if decision == "approve":
                if not app_row["is_active"] or app_row["role"] != "attendee":
                    raise ValueError("Only an active attendee can be made an organizer.")
                # approval after a revocation re-activates the profile, the first approval creates it;
                # a clash on UNIQUE organization_name raises IntegrityError and rolls everything back
                cur.execute(APPROVE_UPDATE_PROFILE, (application_no, user_id))
                cur.execute(APPROVE_INSERT_PROFILE, (user_id, application_no, user_id))
                cur.execute("UPDATE users SET role = 'organizer' WHERE user_id = %s AND role = 'attendee'",
                            (user_id,))
    except IntegrityError:
        flash("Another organizer already uses this organization name. Reject the application instead.", "danger")
    except ValueError as e:
        flash(str(e), "danger")
    except Error:
        flash("The decision could not be saved. Please try again.", "danger")
    else:
        flash("Application approved." if decision == "approve" else "Application rejected.", "success")
    return redirect(url_for("auth.applications"))


@bp.route("/organizers/<int:user_id>/revoke", methods=["POST"])
@role_required("admin")
def revoke_organizer(user_id):
    """FR-07: take the organizer role back; the profile is kept as 'revoked' (history)."""
    try:
        with transaction() as cur:
            cur.execute("SELECT status FROM organizer_profiles WHERE user_id = %s FOR UPDATE", (user_id,))
            cur.fetchall()
            cur.execute(
                "UPDATE organizer_profiles SET status = 'revoked', revoked_at = NOW() "
                "WHERE user_id = %s AND status = 'approved' "
                "AND NOT EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = %s "
                "                AND e.status = 'published' AND e.end_time > NOW())",
                (user_id, user_id))
            changed = cur.rowcount
            if changed:
                cur.execute("UPDATE users SET role = 'attendee' WHERE user_id = %s AND role = 'organizer'", (user_id,))
    except Error:                     # lock wait timeout or deadlock: nothing was changed
        flash("The organizer role could not be revoked right now. Please try again.", "danger")
        return redirect(url_for("auth.applications"))
    if changed:
        flash("The organizer role has been revoked.", "success")
    else:
        flash("Not revoked: the organizer has upcoming or ongoing published events, or is not an approved organizer.", "danger")
    return redirect(url_for("auth.applications"))
