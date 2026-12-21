"""Administration module — FR-05 (categories); shared dashboard foundation."""
import secrets
from datetime import datetime

from flask import (Blueprint, abort, flash, redirect, render_template,
                   request, session, url_for)
from mysql.connector import Error, IntegrityError

from ..auth.decorators import role_required
from ..db import execute, query, transaction

bp = Blueprint("admin", __name__)
PAGE_SIZE = 12


@bp.before_request
def protect_admin_forms():
    """Protect mutations in this blueprint without changing other modules."""
    if request.method == "POST":
        token = session.get("admin_csrf", "")
        submitted = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
            abort(403)


@bp.app_context_processor
def admin_template_helpers():
    def admin_csrf_token():
        if "admin_csrf" not in session:
            session["admin_csrf"] = secrets.token_urlsafe(32)
        return session["admin_csrf"]
    return {"admin_csrf_token": admin_csrf_token}


@bp.route("/")
@role_required("admin")
def index():
    stats = query("""SELECT
        (SELECT COUNT(*) FROM venues) AS venues,
        (SELECT COUNT(*) FROM event_categories) AS categories,
        (SELECT COUNT(*) FROM events WHERE status = 'published') AS events,
        (SELECT COUNT(*) FROM users WHERE is_active = TRUE) AS users""", one=True)
    return render_template("admin/index.html", stats=stats)


@bp.route("/categories")
@role_required("admin")
def categories():
    search = request.args.get("q", "").strip()[:100]
    status = request.args.get("status", "all")
    if status not in ("all", "active", "inactive"):
        status = "all"
    page = max(1, request.args.get("page", 1, type=int))
    # SQL fragments are constants; user values are passed separately.
    conditions = ["1 = 1"]
    params = []
    if search:
        conditions.append("(LOCATE(%s, c.name) > 0 OR LOCATE(%s, COALESCE(c.description, '')) > 0)")
        params.extend((search, search))
    if status != "all":
        conditions.append("c.is_active = %s")
        params.append(status == "active")
    where = " AND ".join(conditions)
    total = query("SELECT COUNT(*) AS n FROM event_categories c WHERE " + where,
                  tuple(params), one=True)["n"]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    rows = query("""SELECT c.category_id, c.name, c.description, c.is_active,
                (SELECT COUNT(*) FROM events e WHERE e.category_id = c.category_id) AS event_count
                FROM event_categories c WHERE """ + where + " ORDER BY c.name, c.category_id LIMIT %s OFFSET %s",
                 tuple(params) + (PAGE_SIZE, (page - 1) * PAGE_SIZE))
    counts = query("""SELECT COUNT(*) AS total, COALESCE(SUM(is_active = TRUE), 0) AS active
                      FROM event_categories""", one=True)
    return render_template("admin/categories.html", rows=rows, search=search,
                           status=status, page=page, pages=pages, total=total, counts=counts)


def category_form(category_id=None):
    existing = None
    if category_id is not None:
        existing = query("SELECT category_id, name, description, is_active FROM event_categories WHERE category_id = %s",
                         (category_id,), one=True)
        if existing is None:
            abort(404)
    form = {"name": existing["name"] if existing else "",
            "description": (existing["description"] or "") if existing else ""}
    errors = {}
    if request.method == "POST":
        form = {"name": request.form.get("name", "").strip(),
                "description": request.form.get("description", "").strip()}
        if not form["name"] or len(form["name"]) > 100:
            errors["name"] = "Enter a category name between 1 and 100 characters."
        if len(form["description"].encode("utf-8")) > 65535:
            errors["description"] = "Description is too long."
        if not errors:
            try:
                if category_id is None:
                    execute("INSERT INTO event_categories (name, description) VALUES (%s, %s)",
                            (form["name"], form["description"] or None))
                else:
                    with transaction() as cur:
                        cur.execute("SELECT category_id FROM event_categories WHERE category_id = %s FOR UPDATE", (category_id,))
                        if cur.fetchone() is None:
                            abort(404)
                        cur.execute("UPDATE event_categories SET name = %s, description = %s WHERE category_id = %s",
                                    (form["name"], form["description"] or None, category_id))
            except IntegrityError as exc:
                if exc.errno == 1062:
                    errors["name"] = "A category with this name already exists."
                else:
                    errors["general"] = "The change violates a database constraint."
            except Error:
                errors["general"] = "Could not save the category. Please try again."
            else:
                flash("Category created." if category_id is None else "Category updated.", "success")
                return redirect(url_for("admin.categories"))
    return render_template("admin/category_form.html", form=form, errors=errors, category_id=category_id), (400 if errors else 200)


@bp.route("/categories/new", methods=["GET", "POST"])
@role_required("admin")
def category_create():
    return category_form()


@bp.route("/categories/<int:category_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def category_edit(category_id):
    return category_form(category_id)


@bp.route("/categories/<int:category_id>/status", methods=["POST"])
@role_required("admin")
def category_status(category_id):
    target = request.form.get("active")
    if target not in ("0", "1"):
        abort(400)
    try:
        with transaction() as cur:
            cur.execute("SELECT category_id FROM event_categories WHERE category_id = %s FOR UPDATE", (category_id,))
            if cur.fetchone() is None:
                abort(404)
            if target == "0":
                # Conservative lifecycle policy: do not retire categories with live/upcoming published events.
                cur.execute("""SELECT event_id FROM events WHERE category_id = %s
                               AND status = 'published' AND end_time > NOW() LIMIT 1 FOR UPDATE""", (category_id,))
                if cur.fetchone() is not None:
                    flash("This category has an upcoming or ongoing published event and cannot be deactivated.", "warning")
                    return redirect(url_for("admin.categories"))
            cur.execute("UPDATE event_categories SET is_active = %s WHERE category_id = %s", (int(target), category_id))
    except Error:
        flash("Could not change category status. Please try again.", "danger")
    else:
        flash("Category activated." if target == "1" else "Category deactivated.", "success")
    return redirect(url_for("admin.categories"))


@bp.route("/categories/<int:category_id>/delete", methods=["POST"])
@role_required("admin")
def category_delete(category_id):
    try:
        with transaction() as cur:
            cur.execute("SELECT category_id FROM event_categories WHERE category_id = %s FOR UPDATE", (category_id,))
            if cur.fetchone() is None:
                abort(404)
            cur.execute("SELECT event_id FROM events WHERE category_id = %s LIMIT 1 FOR UPDATE", (category_id,))
            if cur.fetchone() is not None:
                flash("This category is referenced by events and cannot be deleted.", "warning")
                return redirect(url_for("admin.categories"))
            cur.execute("DELETE FROM event_categories WHERE category_id = %s", (category_id,))
    except IntegrityError:
        flash("This category is referenced and cannot be deleted.", "warning")
    except Error:
        flash("Could not delete the category. Please try again.", "danger")
    else:
        flash("Category deleted.", "success")
    return redirect(url_for("admin.categories"))


# Next: FR-06 venues, FR-07 user administration, FR-08 reporting.

# FR-06: venue management. All mutation checks use current, locking reads.
class VenueRuleError(Exception):
    """A business rule prevented a venue change."""


def _venue_actor(cur=None):
    """Recheck the authenticated account; organizers must be approved."""
    user_id = session.get("user_id")
    sql = "SELECT user_id, role, is_active, deleted_at FROM users WHERE user_id = %s"
    if cur is None:
        actor = query(sql, (user_id,), one=True)
    else:
        cur.execute(sql + " FOR UPDATE", (user_id,))
        actor = cur.fetchone()
    if not actor or not actor["is_active"] or actor["deleted_at"] is not None or actor["role"] not in ("admin", "organizer"):
        abort(403)
    if actor["role"] == "organizer":
        sql = "SELECT status FROM organizer_profiles WHERE user_id = %s"
        if cur is None:
            profile = query(sql, (user_id,), one=True)
        else:
            cur.execute(sql + " FOR UPDATE", (user_id,))
            profile = cur.fetchone()
        if not profile or profile["status"] != "approved":
            abort(403)
    return actor


def _venue_owned(venue, actor):
    if venue is None:
        abort(404)
    if actor["role"] != "admin" and venue["created_by"] != actor["user_id"]:
        abort(403)
    return venue


def _lock_venue(cur, venue_id, actor):
    cur.execute("SELECT * FROM venues WHERE venue_id = %s FOR UPDATE", (venue_id,))
    return _venue_owned(cur.fetchone(), actor)


# All capacity writers and event/quota writers must lock the parent venue first.
CURRENT_CAPACITY = """(SELECT vc.capacity FROM venue_capacities vc
                       WHERE vc.venue_id = v.venue_id AND vc.valid_from <= NOW()
                       ORDER BY vc.valid_from DESC LIMIT 1)"""


def _validate_capacity_period(cur, venue_id, valid_from, capacity):
    """Called with the venue row locked; validate [valid_from, next period)."""
    cur.execute("SELECT valid_from FROM venue_capacities WHERE venue_id = %s AND valid_from >= %s ORDER BY valid_from LIMIT 1 FOR UPDATE",
                (venue_id, valid_from))
    next_period = cur.fetchone()
    if next_period and next_period['valid_from'] == valid_from:
        raise VenueRuleError("A capacity period already starts at this time.")
    # Do not lower physical capacity during a running published event.
    cur.execute("""SELECT event_id, title FROM events WHERE venue_id = %s
                   AND status = 'published' AND start_time < %s AND end_time > %s
                   ORDER BY event_id FOR UPDATE""", (venue_id, valid_from, valid_from))
    if cur.fetchall():
        raise VenueRuleError("A capacity period cannot begin during a published event.")
    sql = """SELECT event_id, title FROM events WHERE venue_id = %s
             AND status IN ('draft', 'published') AND start_time >= %s"""
    params = [venue_id, valid_from]
    if next_period:
        sql += " AND start_time < %s"
        params.append(next_period['valid_from'])
    cur.execute(sql + " ORDER BY event_id FOR UPDATE", tuple(params))
    for event in cur.fetchall():
        cur.execute("SELECT quota FROM ticket_types WHERE event_id = %s ORDER BY ticket_type_id FOR UPDATE",
                    (event['event_id'],))
        quota = sum(row['quota'] for row in cur.fetchall())
        if quota > capacity:
            raise VenueRuleError(f"{event['title']} has a total ticket quota of {quota:,}. Enter a capacity of at least {quota:,} for this period.")


@bp.route("/venues")
@role_required("admin", "organizer")
def venues():
    actor = _venue_actor()
    search = request.args.get("q", "").strip()[:150]
    status = request.args.get("status", "all")
    if status not in ("all", "active", "inactive"):
        status = "all"
    sort = request.args.get("sort", "name")
    sorts = {"name": "v.name, v.venue_id", "capacity_desc": "capacity DESC, v.venue_id", "capacity_asc": "capacity, v.venue_id"}
    if sort not in sorts:
        sort = "name"
    scope = "1 = 1" if actor["role"] == "admin" else "v.created_by = %s"
    base_params = () if actor["role"] == "admin" else (actor["user_id"],)
    conditions = [scope]
    params = list(base_params)
    if search:
        conditions.append("(LOCATE(%s, v.name) > 0 OR LOCATE(%s, v.city) > 0 OR LOCATE(%s, v.address) > 0)")
        params.extend((search, search, search))
    if status != "all":
        conditions.append("v.is_active = %s")
        params.append(status == "active")
    where = " AND ".join(conditions)
    total = query("SELECT COUNT(*) AS n FROM venues v WHERE " + where, tuple(params), one=True)["n"]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, request.args.get("page", 1, type=int)), pages)
    rows = query("SELECT v.*, " + CURRENT_CAPACITY + " AS capacity, " + """u.full_name AS creator,
                   (SELECT COUNT(*) FROM events e WHERE e.venue_id = v.venue_id) AS event_count,
                   (SELECT COUNT(*) FROM events e WHERE e.venue_id = v.venue_id AND e.status = 'published' AND e.end_time > NOW()) AS live_count
                   FROM venues v JOIN users u ON u.user_id = v.created_by WHERE """ + where +
                 " ORDER BY " + sorts[sort] + " LIMIT %s OFFSET %s", tuple(params) + (PAGE_SIZE, (page - 1) * PAGE_SIZE))
    counts = query("SELECT COUNT(*) AS total, COALESCE(SUM(v.is_active = TRUE), 0) AS active FROM venues v WHERE " + scope, base_params, one=True)
    return render_template("admin/venues.html", rows=rows, search=search, status=status, sort=sort,
                           page=page, pages=pages, total=total, counts=counts)


def _venue_form(venue_id=None):
    actor = _venue_actor()
    existing = None
    if venue_id is not None:
        existing = _venue_owned(query("SELECT * FROM venues WHERE venue_id = %s", (venue_id,), one=True), actor)
    limits = {"name": 150, "address": 255, "city": 100}
    keys = tuple(limits) + (("capacity",) if venue_id is None else ())
    form = {key: existing[key] if existing else "" for key in keys}
    errors = {}
    if request.method == "POST":
        form = {key: request.form.get(key, "").strip() for key in keys}
        for key, limit in limits.items():
            if not form[key] or len(form[key]) > limit:
                errors[key] = f"Enter {key} between 1 and {limit} characters."
        if venue_id is None:
            try:
                capacity = int(form["capacity"])
                if not 1 <= capacity <= 2147483647:
                    raise ValueError
            except ValueError:
                errors["capacity"] = "Enter a whole number between 1 and 2,147,483,647."
        if not errors:
            try:
                with transaction() as cur:
                    actor = _venue_actor(cur)
                    if venue_id is None:
                        cur.execute("INSERT INTO venues (name, address, city, created_by) VALUES (%s, %s, %s, %s)",
                                    (form["name"], form["address"], form["city"], actor["user_id"]))
                        new_id = cur.lastrowid
                        cur.execute("INSERT INTO venue_capacities (venue_id, valid_from, capacity) VALUES (%s, NOW(), %s)",
                                    (new_id, capacity))
                    else:
                        locked = _lock_venue(cur, venue_id, actor)
                        location_changed = any(
                            form[key] != locked[key]
                            for key in ("address", "city")
                        )
                        if location_changed:
                            cur.execute("""SELECT event_id FROM events
                                           WHERE venue_id = %s
                                           AND status = 'published'
                                           AND end_time > NOW()
                                           LIMIT 1 FOR UPDATE""", (venue_id,))
                            if cur.fetchone() is not None:
                                raise VenueRuleError(
                                    "This venue hosts an upcoming or ongoing published event. "
                                    "Its address and city cannot be changed."
                                )
                        cur.execute("UPDATE venues SET name = %s, address = %s, city = %s WHERE venue_id = %s",
                                    (form["name"], form["address"], form["city"], venue_id))
            except VenueRuleError as exc:
                errors["general"] = str(exc)
            except Error:
                errors["general"] = "Could not save this venue. Please try again."
            else:
                flash("Venue created." if venue_id is None else "Venue updated.", "success")
                return redirect(url_for("admin.venues"))
    return render_template("admin/venue_form.html", form=form, errors=errors, venue_id=venue_id), (400 if errors else 200)


@bp.route("/venues/<int:venue_id>/capacities", methods=["GET", "POST"])
@role_required("admin", "organizer")
def venue_capacities(venue_id):
    actor = _venue_actor()
    venue = _venue_owned(query("SELECT * FROM venues WHERE venue_id = %s", (venue_id,), one=True), actor)
    form = {"valid_from": "", "capacity": ""}
    errors = {}
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in form}
        try:
            valid_from = datetime.strptime(form['valid_from'], '%Y-%m-%dT%H:%M')
            if valid_from.year < 1000:
                raise ValueError
        except ValueError:
            errors['valid_from'] = "Choose a valid date and time."
        try:
            capacity = int(form['capacity'])
            if not 1 <= capacity <= 2147483647:
                raise ValueError
        except ValueError:
            errors['capacity'] = "Enter a whole number between 1 and 2,147,483,647."
        if not errors:
            try:
                with transaction() as cur:
                    actor = _venue_actor(cur)
                    _lock_venue(cur, venue_id, actor)
                    cur.execute("SELECT NOW() AS now")
                    if valid_from <= cur.fetchone()['now']:
                        raise VenueRuleError("Choose a future effective time; past capacity periods are immutable.")
                    _validate_capacity_period(cur, venue_id, valid_from, capacity)
                    cur.execute("SELECT NOW() AS now")
                    if valid_from <= cur.fetchone()['now']:
                        raise VenueRuleError("The effective time has passed. Choose a later time.")
                    cur.execute("INSERT INTO venue_capacities (venue_id, valid_from, capacity) VALUES (%s, %s, %s)",
                                (venue_id, valid_from, capacity))
            except VenueRuleError as exc:
                errors['general'] = str(exc)
            except IntegrityError:
                errors['general'] = "This capacity period conflicts with an existing record."
            except Error:
                errors['general'] = "Could not schedule capacity. Please try again."
            else:
                flash("Capacity period scheduled.", "success")
                return redirect(url_for("admin.venue_capacities", venue_id=venue_id))
    periods = query("""SELECT valid_from, capacity, LEAD(valid_from) OVER (ORDER BY valid_from) AS valid_until,
                       (valid_from <= NOW()) AS effective_started
                       FROM venue_capacities WHERE venue_id = %s ORDER BY valid_from DESC""", (venue_id,))
    return render_template("admin/venue_capacities.html", venue=venue, periods=periods,
                           form=form, errors=errors), (400 if errors else 200)


@bp.route("/venues/new", methods=["GET", "POST"])
@role_required("admin", "organizer")
def venue_create():
    return _venue_form()


@bp.route("/venues/<int:venue_id>/edit", methods=["GET", "POST"])
@role_required("admin", "organizer")
def venue_edit(venue_id):
    return _venue_form(venue_id)


@bp.route("/venues/<int:venue_id>/status", methods=["POST"])
@role_required("admin", "organizer")
def venue_status(venue_id):
    target = request.form.get("active")
    if target not in ("0", "1"):
        abort(400)
    try:
        with transaction() as cur:
            actor = _venue_actor(cur)
            _lock_venue(cur, venue_id, actor)
            if target == "0":
                cur.execute("""SELECT event_id FROM events WHERE venue_id = %s AND status = 'published'
                               AND end_time > NOW() LIMIT 1 FOR UPDATE""", (venue_id,))
                if cur.fetchone() is not None:
                    raise VenueRuleError("This venue hosts an upcoming or ongoing published event and cannot be deactivated.")
            cur.execute("UPDATE venues SET is_active = %s WHERE venue_id = %s", (int(target), venue_id))
    except VenueRuleError as exc:
        flash(str(exc), "warning")
    except Error:
        flash("Could not change venue status. Please try again.", "danger")
    else:
        flash("Venue activated." if target == "1" else "Venue deactivated.", "success")
    return redirect(url_for("admin.venues"))


@bp.route("/venues/<int:venue_id>/delete", methods=["POST"])
@role_required("admin", "organizer")
def venue_delete(venue_id):
    try:
        with transaction() as cur:
            actor = _venue_actor(cur)
            _lock_venue(cur, venue_id, actor)
            cur.execute("SELECT event_id FROM events WHERE venue_id = %s LIMIT 1 FOR UPDATE", (venue_id,))
            if cur.fetchone() is not None:
                raise VenueRuleError("This venue is referenced by events and cannot be deleted.")
            cur.execute("DELETE FROM venues WHERE venue_id = %s", (venue_id,))
    except VenueRuleError as exc:
        flash(str(exc), "warning")
    except IntegrityError:
        flash("This venue is referenced and cannot be deleted.", "warning")
    except Error:
        flash("Could not delete this venue. Please try again.", "danger")
    else:
        flash("Venue deleted.", "success")
    return redirect(url_for("admin.venues"))


@bp.route("/venues/<int:venue_id>")
def venue_detail(venue_id):
    venue = query("SELECT v.venue_id, v.name, v.address, v.city, v.is_active, " + CURRENT_CAPACITY + " AS capacity FROM venues v WHERE v.venue_id = %s", (venue_id,), one=True)
    if venue is None:
        abort(404)
    upcoming = query("""SELECT e.title, e.start_time, e.end_time, c.name AS category
                      FROM events e JOIN event_categories c ON c.category_id = e.category_id
                      WHERE e.venue_id = %s AND e.status = 'published' AND e.start_time >= NOW()
                      ORDER BY e.start_time, e.event_id""", (venue_id,))
    return render_template("admin/venue_detail.html", venue=venue, upcoming=upcoming)


# FR-08: reporting dashboard. No mutations; use the shared parameterized SQL helper.
@bp.route("/reports")
@role_required("admin")
def reports():
    from datetime import date
    from .report_queries import Q06, Q07, Q08, Q09

    date_from = request.args.get("date_from", "2026-09-01")
    date_to = request.args.get("date_to", "2027-07-01")
    context = {"date_from": date_from, "date_to": date_to, "error": None,
               "categories": [], "organizers": [], "occupancy": [], "monthly": [],
               "total_orders": 0, "total_tickets": 0, "total_revenue": 0,
               "max_revenue": 0}
    try:
        start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
        if (start.isoformat() != date_from or end.isoformat() != date_to
                or start.year < 1000 or end.year < 1000 or start >= end):
            raise ValueError
    except ValueError:
        context["error"] = "Enter valid dates with the end date after the start date."
        return render_template("admin/reports.html", **context), 400
    params = (start, end)
    try:
        results = {"categories": query(Q06, params), "organizers": query(Q07, params),
                   "occupancy": query(Q08, params), "monthly": query(Q09, params)}
    except Error:
        context["error"] = "Reports are temporarily unavailable. Please try again."
        return render_template("admin/reports.html", **context), 503
    context.update(results)
    monthly = results["monthly"]
    context.update(total_orders=sum(r["paid_orders"] for r in monthly),
                   total_tickets=sum(r["tickets_sold"] for r in monthly),
                   total_revenue=sum(r["total_revenue"] for r in monthly),
                   max_revenue=max((r["total_revenue"] for r in monthly), default=0))
    return render_template("admin/reports.html", **context)


# FR-07: user directory and account availability management.
@bp.route("/users")
@role_required("admin")
def users():
    search = request.args.get("q", "").strip()[:255]
    role = request.args.get("role", "all")
    status = request.args.get("status", "all")
    if role not in ("all", "admin", "organizer", "attendee"):
        role = "all"
    if status not in ("all", "active", "inactive", "deleted"):
        status = "all"
    page = max(1, request.args.get("page", 1, type=int))
    conditions = ["1 = 1"]
    params = []
    if search:
        conditions.append("(LOCATE(%s, u.full_name) > 0 OR LOCATE(%s, u.email) > 0)")
        params.extend((search, search))
    if role != "all":
        conditions.append("u.role = %s")
        params.append(role)
    if status == "active":
        conditions.append("u.is_active = TRUE AND u.deleted_at IS NULL")
    elif status == "inactive":
        conditions.append("u.is_active = FALSE AND u.deleted_at IS NULL")
    elif status == "deleted":
        conditions.append("u.deleted_at IS NOT NULL")
    where = " AND ".join(conditions)
    total = query("SELECT COUNT(*) AS n FROM users u WHERE " + where,
                  tuple(params), one=True)["n"]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    rows = query("""SELECT u.user_id, u.full_name, u.email, u.role, u.is_active,
                      u.created_at, u.deleted_at,
                      EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = u.user_id
                              AND e.status = 'published' AND e.end_time > NOW()) AS has_live_events,
                      EXISTS (SELECT 1 FROM orders o
                              JOIN tickets t ON t.order_id = o.order_id
                              JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                              JOIN events e ON e.event_id = tt.event_id
                              WHERE o.user_id = u.user_id AND o.status = 'paid'
                                AND e.status = 'published' AND e.end_time > NOW()) AS has_live_tickets
                      FROM users u WHERE """ + where +
                 " ORDER BY u.full_name, u.user_id LIMIT %s OFFSET %s",
                 tuple(params) + (PAGE_SIZE, (page - 1) * PAGE_SIZE))
    counts = query("""SELECT COUNT(*) AS total,
                      COALESCE(SUM(is_active = TRUE AND deleted_at IS NULL), 0) AS active,
                      COALESCE(SUM(is_active = FALSE AND deleted_at IS NULL), 0) AS inactive,
                      COALESCE(SUM(deleted_at IS NOT NULL), 0) AS deleted
                      FROM users""", one=True)
    return render_template("admin/users.html", rows=rows, counts=counts, search=search,
                           role=role, status=status, page=page, pages=pages, total=total)


class AccountRuleError(Exception):
    """A requested account transition would violate a business rule."""


@bp.route("/users/<int:user_id>/status", methods=["POST"])
@role_required("admin")
def user_status(user_id):
    target = request.form.get("active")
    if target not in ("0", "1"):
        abort(400)
    try:
        with transaction() as cur:
            # Recheck the acting administrator inside the transaction.
            actor = _venue_actor(cur)
            if actor["role"] != "admin":
                abort(403)
            cur.execute("SELECT user_id, role, is_active, deleted_at FROM users WHERE user_id = %s FOR UPDATE", (user_id,))
            account = cur.fetchone()
            if account is None:
                abort(404)
            if account["deleted_at"] is not None:
                raise AccountRuleError("Deleted accounts cannot be reactivated or suspended.")
            # Protect every administrator (including the acting admin) from suspension.
            if account["role"] == "admin":
                raise AccountRuleError("Administrator accounts are protected from status changes.")
            if target == "0" and account["role"] == "organizer":
                cur.execute("""SELECT event_id FROM events
                    WHERE organizer_id = %s AND status = 'published' AND end_time > NOW()
                    LIMIT 1 FOR UPDATE""", (user_id,))
                if cur.fetchone() is not None:
                    raise AccountRuleError("This organizer has an upcoming or ongoing published event. Resolve it before suspending the account.")
            if target == "0":
                # Use a locking read, not an earlier REPEATABLE READ snapshot.
                # Ticket purchase must also lock/recheck the buyer in its transaction.
                cur.execute("""SELECT t.ticket_id FROM orders o
                    JOIN tickets t ON t.order_id = o.order_id
                    JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                    JOIN events e ON e.event_id = tt.event_id
                    WHERE o.user_id = %s AND o.status = 'paid'
                      AND e.status = 'published' AND e.end_time > NOW()
                    LIMIT 1 FOR UPDATE""", (user_id,))
                if cur.fetchone() is not None:
                    raise AccountRuleError("This account has paid tickets for an upcoming or ongoing published event. Resolve them before suspending the account.")
            cur.execute("UPDATE users SET is_active = %s WHERE user_id = %s", (int(target), user_id))
    except AccountRuleError as exc:
        flash(str(exc), "warning")
    except Error:
        flash("Could not change account status. Please try again.", "danger")
    else:
        flash("Account reactivated." if target == "1" else "Account suspended.", "success")
    return redirect(url_for("admin.users"))


# Same three checks as Q-05 in sql/accounts_queries.sql (Demir's revised schema).
Q05 = """SELECT u.user_id, u.role, op.status AS profile_status, 'organizer without approved profile' AS problem
FROM users u
LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.role = 'organizer' AND (op.user_id IS NULL OR op.status <> 'approved')
UNION ALL
SELECT u.user_id, u.role, op.status, 'approved profile but user is not organizer'
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'approved' AND u.role <> 'organizer'
UNION ALL
SELECT op.user_id, u.role, op.status, 'profile without an approved application'
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE NOT EXISTS (SELECT 1 FROM organizer_applications a
                  WHERE a.user_id = op.user_id AND a.status = 'approved')"""


@bp.route("/users/audit")
@role_required("admin")
def user_audit():
    try:
        issues = query(Q05)
    except Error:
        return render_template("admin/user_audit.html", issues=[], error=True), 503
    return render_template("admin/user_audit.html", issues=issues, error=False)
