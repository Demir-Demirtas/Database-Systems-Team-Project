"""Social module — owner: Bünyamin Tokdemir (FR-17 … FR-20, NFR-09, NFR-10).

Tables: follows, favorites. The SQL here is the SQL of sql/social_crud.sql and
sql/social_queries.sql with %s parameters (NFR-06); query IDs are noted next to it.

Routes (prefix /social)
  GET  /                               → redirect to the feed
  GET  /feed                           FR-19  Q-S1 (followed organizers) + Q-S3 (recommendations)
  GET  /favorites                      FR-18  Q-S2 saved events, newest first
  POST /favorites/<event_id>           FR-18  save an event
  POST /favorites/<event_id>/remove    FR-18  remove a saved event
  GET  /following                      FR-17  organizers I follow + organizers I could follow
  POST /follow/<organizer_id>          FR-17  follow
  POST /unfollow/<organizer_id>        FR-17  unfollow
  GET  /organizers/<organizer_id>      FR-17  public organizer page (guests too)
  GET  /dashboard                      FR-20  Q-S4, Q-S5, Q-S6 for the logged-in organizer
"""
import secrets
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error, IntegrityError
from werkzeug.routing import BuildError

from ..auth.decorators import login_required, role_required
from ..db import query, transaction

bp = Blueprint("social", __name__)
PAGE_SIZE = 20             # NFR-05: lists are paginated at 20 items
RECOMMENDATION_LIMIT = 6

# ---------------------------------------------------------------------------
# SQL (same statements as sql/social_crud.sql and sql/social_queries.sql)
# ---------------------------------------------------------------------------
# C: follow — inserted only for an active user and an approved, active organizer other than the user.
FOLLOW = """INSERT INTO follows (user_id, organizer_id)
SELECT u.user_id, op.user_id
FROM users u
JOIN organizer_profiles op ON op.user_id = %s
JOIN users owner ON owner.user_id = op.user_id
WHERE u.user_id = %s AND u.is_active = TRUE
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND u.user_id <> op.user_id
  AND NOT EXISTS (SELECT 1 FROM follows f
                  WHERE f.user_id = u.user_id AND f.organizer_id = op.user_id)"""

# C: save — only an upcoming, published event of an approved, active organizer, not the user's own.
SAVE = """INSERT INTO favorites (user_id, event_id)
SELECT u.user_id, e.event_id
FROM users u
JOIN events e ON e.event_id = %s
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE u.user_id = %s AND u.is_active = TRUE
  AND e.status = 'published' AND e.start_time > NOW()
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.organizer_id <> u.user_id
  AND NOT EXISTS (SELECT 1 FROM favorites f
                  WHERE f.user_id = u.user_id AND f.event_id = e.event_id)"""

# D: always keyed by the session user, so nobody can remove someone else's rows.
UNFOLLOW = "DELETE FROM follows WHERE user_id = %s AND organizer_id = %s"
REMOVE = "DELETE FROM favorites WHERE user_id = %s AND event_id = %s"

# Q-S1 (Q-20): upcoming events of followed organizers — the feed.
Q_S1 = """SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, op.user_id AS organizer_id, op.organization_name
FROM follows f
JOIN organizer_profiles op ON op.user_id = f.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN events e ON e.organizer_id = f.organizer_id
JOIN venues v ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE f.user_id = %s AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.status = 'published' AND e.start_time > NOW()
ORDER BY e.start_time, e.event_id
LIMIT %s OFFSET %s"""

# Q-S2 (Q-21): saved events, newest first; unavailable organizers are flagged, not hidden.
Q_S2 = """SELECT e.event_id, e.title, e.start_time, e.status, f.created_at AS saved_at,
       v.name AS venue, v.city, op.user_id AS organizer_id, op.organization_name,
       (op.status = 'approved' AND owner.is_active = TRUE) AS organizer_available,
       (e.start_time <= NOW()) AS is_past
FROM favorites f
JOIN events e ON e.event_id = f.event_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN venues v ON v.venue_id = e.venue_id
WHERE f.user_id = %s AND e.status IN ('published', 'cancelled')
ORDER BY f.created_at DESC, e.event_id DESC
LIMIT %s OFFSET %s"""

# Q-S3 (Q-22): recommendations from the categories of saved events.
Q_S3 = """SELECT e.event_id, e.title, e.start_time, c.name AS category,
       v.name AS venue, v.city, op.user_id AS organizer_id, op.organization_name
FROM events e
JOIN event_categories c ON c.category_id = e.category_id
JOIN venues v ON v.venue_id = e.venue_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE e.status = 'published' AND e.start_time > NOW()
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.organizer_id <> %s
  AND EXISTS (SELECT 1 FROM favorites f
              JOIN events saved ON saved.event_id = f.event_id
              WHERE f.user_id = %s AND saved.category_id = e.category_id)
  AND NOT EXISTS (SELECT 1 FROM favorites f WHERE f.user_id = %s AND f.event_id = e.event_id)
  AND NOT EXISTS (SELECT 1 FROM follows f WHERE f.user_id = %s AND f.organizer_id = e.organizer_id)
ORDER BY e.start_time, e.event_id
LIMIT %s"""

# Q-S4 (Q-23): sales, revenue, remaining seats and check-ins per ticket type; zero-sales rows kept.
Q_S4 = """SELECT e.event_id, e.title, e.status, e.start_time, tt.ticket_type_id, tt.name AS ticket_type,
       tt.price, tt.quota, COUNT(o.order_id) AS tickets_sold,
       COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price ELSE 0 END), 0) AS retained_revenue,
       CASE WHEN tt.ticket_type_id IS NULL THEN NULL
            ELSE tt.quota - COUNT(o.order_id) END AS remaining_seats,
       SUM(CASE WHEN o.order_id IS NOT NULL AND t.checked_in_at IS NOT NULL
                THEN 1 ELSE 0 END) AS checked_in,
       ROUND(100.0 * SUM(CASE WHEN o.order_id IS NOT NULL
                                  AND t.checked_in_at IS NOT NULL THEN 1 ELSE 0 END)
             / NULLIF(COUNT(o.order_id), 0), 2) AS check_in_pct
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE e.organizer_id = %s
GROUP BY e.event_id, e.title, e.status, e.start_time, tt.ticket_type_id, tt.name, tt.price, tt.quota
ORDER BY e.start_time DESC, e.event_id, tt.ticket_type_id"""

# Q-S5 (Q-24): active-user favorites per event and active followers, in separate subqueries.
Q_S5 = """SELECT e.event_id, e.title, e.status,
       (SELECT COUNT(*) FROM favorites fav
        JOIN users u ON u.user_id = fav.user_id AND u.is_active = TRUE
        WHERE fav.event_id = e.event_id) AS active_user_favorites,
       (SELECT COUNT(*) FROM follows f
        JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
        WHERE f.organizer_id = %s) AS active_user_followers
FROM events e
WHERE e.organizer_id = %s
ORDER BY e.event_id"""

# Q-S6 (Q-25): saved but not bought — upcoming events whose active savers hold no paid ticket for them.
# The correlated EXISTS marks each favorite as converted or not; grouping then gives savers,
# savers with a ticket and the conversion rate per event. The derived table reads only the favorites
# of this organizer's events: without that filter it ran the EXISTS for every favorite in the database
# (about 1 s per dashboard on the full demo data instead of about 50 ms).
Q_S6 = """SELECT e.event_id, e.title, e.start_time,
       COUNT(*)                                        AS savers,
       SUM(s.has_ticket)                               AS savers_with_ticket,
       COUNT(*) - SUM(s.has_ticket)                    AS savers_without_ticket,
       ROUND(100.0 * SUM(s.has_ticket) / COUNT(*), 1)  AS conversion_pct
FROM events e
JOIN (SELECT f.event_id, f.user_id,
             EXISTS (SELECT 1
                     FROM tickets t
                     JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                     JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                     WHERE tt.event_id = f.event_id AND o.user_id = f.user_id) AS has_ticket
      FROM favorites f
      JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
      JOIN events fe ON fe.event_id = f.event_id
      WHERE fe.organizer_id = %s) s ON s.event_id = e.event_id
WHERE e.organizer_id = %s AND e.status = 'published' AND e.start_time > NOW()
GROUP BY e.event_id, e.title, e.start_time
HAVING savers_without_ticket > 0
ORDER BY savers_without_ticket DESC, e.start_time, e.event_id
LIMIT %s OFFSET %s"""

# R: organizers the user follows, with current availability and upcoming event count.
FOLLOWING = """SELECT op.user_id AS organizer_id, op.organization_name, f.created_at AS followed_at,
       (op.status = 'approved' AND owner.is_active = TRUE) AS organizer_available,
       (SELECT COUNT(*) FROM events e WHERE e.organizer_id = op.user_id
        AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events
FROM follows f
JOIN organizer_profiles op ON op.user_id = f.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE f.user_id = %s
ORDER BY f.created_at DESC, op.user_id
LIMIT %s OFFSET %s"""

# Organizers the user does not follow yet, most-followed first (discovery on /following).
SUGGESTED_ORGANIZERS = """SELECT op.user_id AS organizer_id, op.organization_name,
       (SELECT COUNT(*) FROM follows f JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
        WHERE f.organizer_id = op.user_id) AS followers,
       (SELECT COUNT(*) FROM events e WHERE e.organizer_id = op.user_id
        AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events
FROM organizer_profiles op
JOIN users owner ON owner.user_id = op.user_id
WHERE op.status = 'approved' AND owner.is_active = TRUE AND op.user_id <> %s
  AND NOT EXISTS (SELECT 1 FROM follows f WHERE f.user_id = %s AND f.organizer_id = op.user_id)
ORDER BY followers DESC, op.organization_name
LIMIT 10"""

# Organizer page (FR-17): profile with active follower count.
ORGANIZER = """SELECT op.user_id AS organizer_id, op.organization_name, op.description, op.website,
       op.approved_at,
       (SELECT COUNT(*) FROM follows f JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
        WHERE f.organizer_id = op.user_id) AS followers
FROM organizer_profiles op
JOIN users owner ON owner.user_id = op.user_id
WHERE op.user_id = %s AND op.status = 'approved' AND owner.is_active = TRUE"""

ORGANIZER_EVENTS = """SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city, c.name AS category
FROM events e
JOIN venues v ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE e.organizer_id = %s AND e.status = 'published' AND e.start_time > NOW()
ORDER BY e.start_time, e.event_id
LIMIT %s OFFSET %s"""


# ---------------------------------------------------------------------------
# CSRF protection and template helpers (same approach as the admin and events modules)
# ---------------------------------------------------------------------------
@bp.before_request
def protect_social_forms():
    if request.method == "POST":
        token = session.get("social_csrf", "")
        submitted = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
            abort(403)


@bp.app_context_processor
def social_template_helpers():
    """Helpers that any page can use, e.g. the events page with the macros in social/_macros.html."""
    def social_csrf_token():
        if "social_csrf" not in session:
            session["social_csrf"] = secrets.token_urlsafe(32)
        return session["social_csrf"]

    def social_event_url(event_id):
        """Link to the event page once the events module provides it; None otherwise."""
        try:
            return url_for("events.detail", event_id=event_id)
        except BuildError:
            return None

    def social_is_saved(event_id):
        if "user_id" not in session:
            return False
        return query("SELECT 1 AS x FROM favorites WHERE user_id = %s AND event_id = %s",
                     (session["user_id"], event_id), one=True) is not None

    def social_is_following(organizer_id):
        if "user_id" not in session:
            return False
        return query("SELECT 1 AS x FROM follows WHERE user_id = %s AND organizer_id = %s",
                     (session["user_id"], organizer_id), one=True) is not None

    return {"social_csrf_token": social_csrf_token, "social_event_url": social_event_url,
            "social_is_saved": social_is_saved, "social_is_following": social_is_following}


@bp.app_template_filter("social_dt")
def format_datetime(value, fmt="%d %b %Y, %H:%M"):
    return value.strftime(fmt) if value else ""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _page():
    try:
        return max(1, min(int(request.args.get("page", 1)), 10000))
    except ValueError:
        return 1


def _paged(sql, params, page):
    """Run a LIMIT/OFFSET query and tell whether a next page exists (one extra row is fetched)."""
    rows = query(sql, tuple(params) + (PAGE_SIZE + 1, (page - 1) * PAGE_SIZE))
    return rows[:PAGE_SIZE], len(rows) > PAGE_SIZE


def _back(default_endpoint, **values):
    """Return to the page the form was on (only local paths), else to a default page."""
    target = request.form.get("next", "")
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return redirect(target)
    return redirect(url_for(default_endpoint, **values))


def _write(sql, params):
    """Run one INSERT/DELETE in its own transaction and return the number of changed rows."""
    with transaction() as cur:
        cur.execute(sql, params)
        return cur.rowcount


def _saved_ids(uid):
    return {r["event_id"] for r in query("SELECT event_id FROM favorites WHERE user_id = %s", (uid,))}


# ---------------------------------------------------------------------------
# FR-19: feed
# ---------------------------------------------------------------------------
@bp.route("/")
@login_required
def index():
    return redirect(url_for("social.feed"))


@bp.route("/feed")
@login_required
def feed():
    uid = session["user_id"]
    page = _page()
    events, has_next = _paged(Q_S1, (uid,), page)
    recommendations = query(Q_S3, (uid, uid, uid, uid, RECOMMENDATION_LIMIT)) if page == 1 else []
    counts = query("""SELECT (SELECT COUNT(*) FROM follows WHERE user_id = %s) AS following,
                             (SELECT COUNT(*) FROM favorites WHERE user_id = %s) AS saved""", (uid, uid), one=True)
    return render_template("social/feed.html", events=events, recommendations=recommendations, page=page,
                           has_next=has_next, counts=counts, saved=_saved_ids(uid))


# ---------------------------------------------------------------------------
# FR-18: favorites
# ---------------------------------------------------------------------------
@bp.route("/favorites")
@login_required
def favorites():
    page = _page()
    rows, has_next = _paged(Q_S2, (session["user_id"],), page)
    return render_template("social/favorites.html", rows=rows, page=page, has_next=has_next)


@bp.route("/favorites/<int:event_id>", methods=["POST"])
@login_required
def save_event(event_id):
    uid = session["user_id"]
    try:
        changed = _write(SAVE, (event_id, uid))
    except IntegrityError:          # the same pair was saved at the same moment in another tab
        changed = 0
    except Error:
        flash("The event could not be saved. Please try again.", "danger")
        return _back("social.favorites")
    if changed:
        flash("Event saved to your favorites.", "success")
    elif query("SELECT 1 AS x FROM favorites WHERE user_id = %s AND event_id = %s", (uid, event_id), one=True):
        flash("This event is already in your favorites.", "info")
    elif query("SELECT 1 AS x FROM events WHERE event_id = %s", (event_id,), one=True) is None:
        abort(404)
    else:
        flash("Only upcoming, published events of other active organizers can be saved.", "warning")
    return _back("social.favorites")


@bp.route("/favorites/<int:event_id>/remove", methods=["POST"])
@login_required
def remove_event(event_id):
    try:
        changed = _write(REMOVE, (session["user_id"], event_id))
    except Error:
        flash("The event could not be removed. Please try again.", "danger")
        return _back("social.favorites")
    flash("Event removed from your favorites." if changed else "This event was not in your favorites.",
          "success" if changed else "info")
    return _back("social.favorites")


# ---------------------------------------------------------------------------
# FR-17: following, organizer pages
# ---------------------------------------------------------------------------
@bp.route("/following")
@login_required
def following():
    uid = session["user_id"]
    page = _page()
    rows, has_next = _paged(FOLLOWING, (uid,), page)
    suggestions = query(SUGGESTED_ORGANIZERS, (uid, uid)) if page == 1 else []
    return render_template("social/following.html", rows=rows, page=page, has_next=has_next,
                           suggestions=suggestions)


@bp.route("/follow/<int:organizer_id>", methods=["POST"])
@login_required
def follow(organizer_id):
    uid = session["user_id"]
    try:
        changed = _write(FOLLOW, (organizer_id, uid))
    except IntegrityError:          # same pair inserted at the same moment in another tab
        changed = 0
    except Error:
        flash("Could not follow this organizer. Please try again.", "danger")
        return _back("social.following")
    if changed:
        flash("You are now following this organizer.", "success")
    elif organizer_id == uid:
        flash("You cannot follow yourself.", "warning")
    elif query("SELECT 1 AS x FROM follows WHERE user_id = %s AND organizer_id = %s", (uid, organizer_id), one=True):
        flash("You already follow this organizer.", "info")
    else:
        abort(404)                  # no approved, active organizer with this id
    return _back("social.organizer", organizer_id=organizer_id)


@bp.route("/unfollow/<int:organizer_id>", methods=["POST"])
@login_required
def unfollow(organizer_id):
    try:
        changed = _write(UNFOLLOW, (session["user_id"], organizer_id))
    except Error:
        flash("Could not unfollow this organizer. Please try again.", "danger")
        return _back("social.following")
    flash("You no longer follow this organizer." if changed else "You did not follow this organizer.",
          "success" if changed else "info")
    return _back("social.following")


@bp.route("/organizers/<int:organizer_id>")
def organizer(organizer_id):
    """FR-17: public page of an organizer — upcoming events and follower count (guests too)."""
    profile = query(ORGANIZER, (organizer_id,), one=True)
    if profile is None:
        abort(404)
    page = _page()
    events, has_next = _paged(ORGANIZER_EVENTS, (organizer_id,), page)
    uid = session.get("user_id")
    return render_template("social/organizer.html", profile=profile, events=events, page=page,
                           has_next=has_next, is_self=(uid == organizer_id),
                           is_following=bool(uid) and query(
                               "SELECT 1 AS x FROM follows WHERE user_id = %s AND organizer_id = %s",
                               (uid, organizer_id), one=True) is not None,
                           saved=_saved_ids(uid) if uid else set())


# ---------------------------------------------------------------------------
# FR-20: organizer dashboard
# ---------------------------------------------------------------------------
def _build_dashboard(rows, interest):
    """Group the Q-S4 rows by event and add per-event totals; Q-S5 counts are merged by event_id."""
    favorites = {r["event_id"]: r["active_user_favorites"] for r in interest}
    events, order = {}, []
    for r in rows:
        ev = events.get(r["event_id"])
        if ev is None:
            ev = events[r["event_id"]] = {"event_id": r["event_id"], "title": r["title"], "status": r["status"],
                                          "start_time": r["start_time"], "types": [], "sold": 0,
                                          "revenue": Decimal("0"), "checked_in": 0, "quota": 0,
                                          "favorites": favorites.get(r["event_id"], 0)}
            order.append(ev)
        if r["ticket_type_id"] is not None:
            ev["types"].append(r)
            ev["sold"] += r["tickets_sold"]
            ev["revenue"] += r["retained_revenue"]
            ev["checked_in"] += int(r["checked_in"] or 0)
            ev["quota"] += r["quota"]
    for ev in order:
        ev["check_in_pct"] = round(100 * ev["checked_in"] / ev["sold"], 2) if ev["sold"] else None
    totals = {"sold": sum(e["sold"] for e in order), "revenue": sum((e["revenue"] for e in order), Decimal("0")),
              "checked_in": sum(e["checked_in"] for e in order),
              "favorites": sum(e["favorites"] for e in order), "events": len(order)}
    totals["check_in_pct"] = round(100 * totals["checked_in"] / totals["sold"], 2) if totals["sold"] else None
    return order, totals


@bp.route("/dashboard")
@role_required("organizer")
def dashboard():
    uid = session["user_id"]
    profile = query("SELECT organization_name, status FROM organizer_profiles WHERE user_id = %s", (uid,), one=True)
    if profile is None or profile["status"] != "approved":
        abort(403)                  # NFR-02: only approved organizers see sales data
    interest = query(Q_S5, (uid, uid))
    events, totals = _build_dashboard(query(Q_S4, (uid,)), interest)
    followers = interest[0]["active_user_followers"] if interest else query(
        "SELECT COUNT(*) AS n FROM follows f JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE "
        "WHERE f.organizer_id = %s", (uid,), one=True)["n"]
    saved_not_bought = query(Q_S6, (uid, uid, PAGE_SIZE, 0))
    return render_template("social/dashboard.html", profile=profile, events=events, totals=totals,
                           followers=followers, saved_not_bought=saved_not_bought)
