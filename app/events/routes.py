"""Events module — owner: Mustafa Kerem Erten (FR-09 … FR-12, NFR-05, NFR-06).

Public:     GET  /events/                      search and filter published events (FR-12, Q-10, Q-15)
            GET  /events/<id>                  event page with ticket types and seats (FR-12, Q-11, Q-14)
Organizer:  GET  /events/mine                  own events in tabs, numbered pages (FR-09, FR-10, Q-12, Q-13)
            GET/POST /events/new               create a draft (FR-09)
            GET/POST /events/<id>/edit         edit (FR-09)
            POST /events/<id>/publish|cancel|delete                  (FR-09, FR-10)
            GET/POST /events/<id>/ticket-types (+ /<tt>/edit, /<tt>/delete)  (FR-11)

Every value goes into SQL as a %s parameter (NFR-06); only fixed SQL fragments are joined.
Writes lock rows in the order used by venue management: venue, then event, then ticket types.
"""
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error, IntegrityError
from werkzeug.routing import BuildError

from ..auth.decorators import role_required
from ..db import get_db, query, transaction

bp = Blueprint("events", __name__)
PAGE_SIZE = 20
DATE_INPUT = "%Y-%m-%dT%H:%M"          # <input type="datetime-local">
MAX_PRICE = Decimal("99999999.99")    # largest value of ticket_types.price, DECIMAL(10,2)

# Everything except letters, digits and "_" is removed from the search text. Many characters
# are operators in MySQL FULLTEXT boolean mode ("+", "-", "*", "(", "@", "%"...): left in the
# input they change the search, and some make MySQL raise error 1064. Removing all of them,
# not a list of known operators, means a character nobody thought of cannot get through.
_FULLTEXT_OPERATORS = re.compile(r"[^\w]+")


def search_terms(text, max_words=10):
    """Turn the user's search text into a safe boolean-mode string for MATCH ... AGAINST.

    Everything but letters and digits is removed, words shorter than 3 letters are dropped (MySQL does not index
    them), and every word gets a trailing * so "rock" also finds "rocks".
    Returns "" when nothing searchable is left: then the search query adds no MATCH at all.
    The result is still passed as a %s parameter, never put into the SQL text.
    """
    words = _FULLTEXT_OPERATORS.sub(" ", text or "").split()
    words = [w for w in words if len(w) >= 3][:max_words]
    return " ".join(w + "*" for w in words)


class EventRuleError(Exception):
    """A business rule refused the change; the message is shown to the user."""


# ---------------------------------------------------------------------------
# CSRF protection for the forms of this blueprint (same approach as the admin module)
# ---------------------------------------------------------------------------
@bp.before_request
def protect_event_forms():
    if request.method == "POST":
        token = session.get("events_csrf", "")
        submitted = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
            abort(403)


@bp.app_context_processor
def events_template_helpers():
    def events_csrf_token():
        if "events_csrf" not in session:
            session["events_csrf"] = secrets.token_urlsafe(32)
        return session["events_csrf"]
    return {"events_csrf_token": events_csrf_token}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
@contextmanager
def _tx():
    """One transaction that sees the latest committed data.

    Every request first runs a SELECT (auth.refresh_session_user) on a connection that is not
    in autocommit mode, so an old read snapshot is already open. Committing here ends it; the
    checks inside also use locking reads (FOR UPDATE / FOR SHARE).
    """
    get_db().commit()
    with transaction() as cur:
        yield cur


def _fetch_one(cur, sql, params=()):
    cur.execute(sql, params)
    rows = cur.fetchall()
    return rows[0] if rows else None


def _check_organizer(cur):
    """NFR-02: the logged-in user must still be an active organizer with an approved profile."""
    row = _fetch_one(cur, """SELECT u.user_id FROM users u
                             JOIN organizer_profiles op ON op.user_id = u.user_id
                             WHERE u.user_id = %s AND u.is_active = TRUE AND u.deleted_at IS NULL
                               AND u.role = 'organizer' AND op.status = 'approved'
                             FOR SHARE""", (session.get("user_id"),))
    if row is None:
        abort(403)


def _lock_venues(cur, *venue_ids):
    """Lock venue rows in ascending id order (avoids deadlocks) and return them by id."""
    rows = {}
    for vid in sorted(set(v for v in venue_ids if v is not None)):
        row = _fetch_one(cur, "SELECT venue_id, name, is_active FROM venues WHERE venue_id = %s FOR UPDATE", (vid,))
        if row is not None:
            rows[vid] = row
    return rows


def _lock_own_event(cur, event_id, extra_venue=None):
    """Lock the event's venue (and an optional second venue), then the event itself."""
    first = _fetch_one(cur, "SELECT venue_id FROM events WHERE event_id = %s", (event_id,))
    if first is None:
        abort(404)
    venues = _lock_venues(cur, first["venue_id"], extra_venue)
    event = _fetch_one(cur, "SELECT * FROM events WHERE event_id = %s FOR UPDATE", (event_id,))
    if event is None:
        abort(404)
    if event["organizer_id"] != session.get("user_id"):
        abort(403)
    if event["venue_id"] != first["venue_id"]:
        raise EventRuleError("The event was changed at the same time. Please try again.")
    return event, venues


def _capacity_at(cur, venue_id, when):
    """Capacity of a venue on a date: the latest capacity period that started by then."""
    row = _fetch_one(cur, """SELECT capacity FROM venue_capacities
                             WHERE venue_id = %s AND valid_from <= %s
                             ORDER BY valid_from DESC LIMIT 1 FOR SHARE""", (venue_id, when))
    return row["capacity"] if row else None


def _quota_rows(cur, event_id):
    cur.execute("SELECT ticket_type_id, quota, sales_end FROM ticket_types WHERE event_id = %s "
                "ORDER BY ticket_type_id FOR UPDATE", (event_id,))
    return cur.fetchall()


def _has_tickets(cur, event_id=None, ticket_type_id=None):
    if ticket_type_id is not None:
        return _fetch_one(cur, "SELECT 1 AS x FROM tickets WHERE ticket_type_id = %s LIMIT 1 FOR SHARE",
                          (ticket_type_id,)) is not None
    return _fetch_one(cur, """SELECT 1 AS x FROM tickets t JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                              WHERE tt.event_id = %s LIMIT 1 FOR SHARE""", (event_id,)) is not None


def _db_now(cur=None):
    if cur is not None:
        return _fetch_one(cur, "SELECT NOW() AS now")["now"]
    return query("SELECT NOW() AS now", one=True)["now"]


def _parse_dt(value):
    try:
        dt = datetime.strptime(value, DATE_INPUT)
        return dt if dt.year >= 2000 else None
    except (TypeError, ValueError):
        return None


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _db_error_message(exc, default):
    if getattr(exc, "errno", None) == 3819:
        return "The values break a database rule (for example a date order or an empty name)."
    return default


# ---------------------------------------------------------------------------
# FR-12: search, filters and the event page
# ---------------------------------------------------------------------------
# Sort orders of the search. Each is a fixed ORDER BY and the matching keyset (the same columns, so
# "Next page" continues exactly after the last row shown). Events without an open ticket type sort
# last by price. Only these fixed fragments are joined into the SQL text (NFR-06).
NO_PRICE = Decimal("100000000000")
SEARCH_SORTS = {
    "date":   {"label": "Soonest first", "order": "e.start_time, e.event_id",
               "key": "(e.start_time, e.event_id) > (%s, %s)", "cursor": ("after_start", "after_id")},
    "price":  {"label": "Lowest price", "order": "COALESCE(p.min_price, 100000000000), e.start_time, e.event_id",
               "key": "(COALESCE(p.min_price, 100000000000), e.start_time, e.event_id) > (%s, %s, %s)",
               "cursor": ("after_price", "after_start", "after_id")},
    "newest": {"label": "Newly added", "order": "e.created_at DESC, e.event_id DESC",
               "key": "(e.created_at, e.event_id) < (%s, %s)", "cursor": ("after_created", "after_id")},
}
CURSOR_ARGS = ("after_start", "after_id", "after_price", "after_created", "pg")


def _parse_cursor_dt(value):
    """Cursor dates include seconds (created_at has them); accept the form format too."""
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return _parse_dt(value)


def _price_arg(value):
    """A price from the address bar, or None if empty or outside DECIMAL(10,2)."""
    try:
        price = Decimal((value or "").strip())
    except InvalidOperation:
        return None
    # Only finite values in the range of ticket_types.price; "inf", "nan" or "1e999" would
    # otherwise reach MySQL and fail. Anything else means "no price filter".
    return price if price.is_finite() and 0 <= price <= MAX_PRICE else None


def quick_ranges(now):
    """Date shortcuts of the search page as (label, from, to) in the form's format."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    saturday = day + timedelta(days=(5 - day.weekday()) % 7)
    if day.weekday() == 6:                      # on Sunday, "this weekend" is today
        saturday = day - timedelta(days=1)
    ranges = [("Today", now, day + timedelta(days=1)),
              ("Tomorrow", day + timedelta(days=1), day + timedelta(days=2)),
              ("This weekend", max(saturday, now), saturday + timedelta(days=2)),
              ("Next 7 days", now, now + timedelta(days=7)),
              ("Next 30 days", now, now + timedelta(days=30))]
    return [(label, a.strftime(DATE_INPUT), b.strftime(DATE_INPUT)) for label, a, b in ranges]


@bp.route("/")
def index():
    """Q-10: search published, upcoming events of approved, active organizers; keyset paging."""
    args = request.args
    keyword = args.get("q", "").strip()[:100]
    category = _to_int(args.get("category"))
    city = args.get("city", "").strip()[:100]
    date_from = _parse_dt(args.get("from", ""))
    date_to = _parse_dt(args.get("to", ""))
    max_price = _price_arg(args.get("max_price")) if args.get("max_price", "").strip() else None
    on_sale = args.get("on_sale") == "1"
    sort = args.get("sort", "date")
    if sort not in SEARCH_SORTS:
        sort = "date"
    spec = SEARCH_SORTS[sort]

    conditions = ["e.status = 'published'", "e.start_time >= %s"]
    now = _db_now()
    params = [max(date_from, now) if date_from else now]       # a past "from" date shows no past events
    if date_to:
        conditions.append("e.start_time < %s")
        params.append(date_to)
    if category:
        conditions.append("e.category_id = %s")
        params.append(category)
    if city:
        conditions.append("v.city = %s")
        params.append(city)
    if max_price is not None:
        conditions.append("p.min_price <= %s")
        params.append(max_price)
    if on_sale:
        conditions.append("p.open_types > 0")
    terms = search_terms(keyword)
    if terms:
        conditions.append("MATCH(e.title, e.description) AGAINST (%s IN BOOLEAN MODE)")
        params.append(terms)

    # Keyset cursor of the chosen sort: every part must be present and valid, otherwise page 1.
    cursor = []
    for name in spec["cursor"]:
        raw = args.get(name, "")
        value = {"after_start": _parse_cursor_dt, "after_created": _parse_cursor_dt,
                 "after_id": _to_int, "after_price": _price_arg}[name](raw)
        if name == "after_price" and value is None and raw == "none":
            value = NO_PRICE
        cursor.append(value)
    later_page = all(v is not None for v in cursor)
    page_no = max(_to_int(args.get("pg")) or 1, 1) if later_page else 1

    source = """FROM events e
                JOIN venues v              ON v.venue_id    = e.venue_id
                JOIN event_categories c    ON c.category_id = e.category_id
                JOIN organizer_profiles op ON op.user_id    = e.organizer_id AND op.status = 'approved'
                JOIN users u               ON u.user_id     = op.user_id AND u.is_active = TRUE
                LEFT JOIN (SELECT event_id,
                                  MIN(CASE WHEN sales_end > NOW() THEN price END)       AS min_price,
                                  SUM(sales_start <= NOW() AND sales_end > NOW())       AS open_types,
                                  MIN(CASE WHEN sales_start > NOW() THEN sales_start END) AS next_sales
                           FROM ticket_types GROUP BY event_id) p
                       ON p.event_id = e.event_id
                WHERE """ + " AND ".join(conditions)
    total = query("SELECT COUNT(*) AS n " + source, tuple(params), one=True)["n"]
    page_params = list(params)
    keyset = ""
    if later_page:
        keyset = " AND " + spec["key"]
        page_params.extend(cursor)
    rows = query("""SELECT e.event_id, e.title, e.start_time, e.end_time, e.created_at, v.name AS venue, v.city,
                           c.category_id, c.name AS category, e.organizer_id, op.organization_name,
                           p.min_price, COALESCE(p.open_types, 0) AS open_types, p.next_sales
                    """ + source + keyset + """
                    ORDER BY """ + spec["order"] + """
                    LIMIT %s""", tuple(page_params) + (PAGE_SIZE + 1,))
    has_next = len(rows) > PAGE_SIZE
    rows = rows[:PAGE_SIZE]
    next_args = None
    if has_next:
        last = rows[-1]
        values = {"after_start": last["start_time"].strftime("%Y-%m-%dT%H:%M:%S"),
                  "after_created": last["created_at"].strftime("%Y-%m-%dT%H:%M:%S"),
                  "after_id": last["event_id"],
                  "after_price": "none" if last["min_price"] is None else f"{last['min_price']:.2f}"}
        next_args = {k: v for k, v in args.items() if k not in CURSOR_ARGS}
        next_args.update({name: values[name] for name in spec["cursor"]}, pg=page_no + 1)

    categories = query("SELECT category_id, name FROM event_categories WHERE is_active = TRUE ORDER BY name")
    cities = query("SELECT DISTINCT city FROM venues ORDER BY city")
    # Q-15: city and category pairs with the most upcoming published events.
    popular = query("""SELECT v.city, c.category_id, c.name AS category, COUNT(*) AS upcoming_events
                       FROM events e
                       JOIN venues v           ON v.venue_id = e.venue_id
                       JOIN event_categories c ON c.category_id = e.category_id
                       WHERE e.status = 'published' AND e.start_time > NOW()
                       GROUP BY v.city, c.category_id, c.name
                       HAVING COUNT(*) >= %s
                       ORDER BY upcoming_events DESC, v.city LIMIT 6""", (2,))
    filters = {"q": keyword, "category": category, "city": city, "from": args.get("from", ""),
               "to": args.get("to", ""), "max_price": args.get("max_price", "") if max_price is not None else "",
               "on_sale": "1" if on_sale else "", "sort": sort if sort != "date" else ""}
    filters = {k: v for k, v in filters.items() if v not in ("", None)}
    category_names = {c["category_id"]: c["name"] for c in categories}

    def without(*keys):
        """The current filters minus some keys: the links that remove one filter chip."""
        return {k: v for k, v in filters.items() if k not in keys}
    return render_template("events/index.html", rows=rows, filters=filters, categories=categories,
                           category_names=category_names, cities=cities, popular=popular,
                           next_args=next_args, is_later_page=later_page, page_no=page_no, total=total,
                           pages=max(1, -(-total // PAGE_SIZE)), sorts=SEARCH_SORTS, sort=sort,
                           quick=quick_ranges(now), now=now, without=without,
                           keyword_ignored=bool(keyword and not terms))


@bp.route("/<int:event_id>")
def detail(event_id):
    """FR-12 event page: Q-11 (remaining seats and sales state) and Q-14 (above category average)."""
    event = query("""SELECT e.*, v.name AS venue, v.address, v.city, v.is_active AS venue_active,
                            c.name AS category, op.organization_name,
                            (op.status = 'approved' AND u.is_active = TRUE) AS organizer_ok,
                            (e.start_time > NOW()) AS upcoming
                     FROM events e
                     JOIN venues v              ON v.venue_id    = e.venue_id
                     JOIN event_categories c    ON c.category_id = e.category_id
                     JOIN organizer_profiles op ON op.user_id    = e.organizer_id
                     JOIN users u               ON u.user_id     = op.user_id
                     WHERE e.event_id = %s""", (event_id,), one=True)
    if event is None:
        abort(404)
    is_owner = session.get("user_id") == event["organizer_id"]
    is_admin = session.get("role") == "admin"
    public = event["status"] in ("published", "cancelled") and event["organizer_ok"]
    if not (public or is_owner or is_admin):
        abort(404)

    types = query("""SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end,
                            tt.quota - COUNT(o.order_id) AS remaining,
                            CASE WHEN e.status = 'cancelled' THEN 'cancelled'
                                 WHEN e.status = 'draft'     THEN 'not_published'
                                 WHEN op.status <> 'approved' OR u.is_active = FALSE THEN 'unavailable'
                                 WHEN NOW() < tt.sales_start THEN 'not_started'
                                 WHEN NOW() > tt.sales_end   THEN 'closed'
                                 WHEN tt.quota - COUNT(o.order_id) <= 0 THEN 'sold_out'
                                 ELSE 'on_sale' END AS sale_state,
                            (tt.price > (SELECT AVG(tt2.price) FROM ticket_types tt2
                                         JOIN events e2 ON e2.event_id = tt2.event_id
                                         WHERE e2.category_id = e.category_id AND e2.status = 'published')) AS premium
                     FROM ticket_types tt
                     JOIN events e              ON e.event_id = tt.event_id
                     JOIN organizer_profiles op ON op.user_id = e.organizer_id
                     JOIN users u               ON u.user_id  = op.user_id
                     LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                     LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
                     WHERE tt.event_id = %s
                     GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end,
                              e.status, e.category_id, op.status, u.is_active
                     ORDER BY tt.price, tt.ticket_type_id""", (event_id,))
    capacity = query("""SELECT capacity FROM venue_capacities WHERE venue_id = %s AND valid_from <= %s
                        ORDER BY valid_from DESC LIMIT 1""", (event["venue_id"], event["start_time"]), one=True)
    # Every ticket row blocks deleting (FR-10), also those of cancelled orders: the buyers' order history
    # keeps pointing at the event. Split by order status so the page can say why Delete is unavailable.
    ticket_rows = query("""SELECT COUNT(*) AS total, COALESCE(SUM(o.status = 'paid'), 0) AS paid
                           FROM tickets t
                           JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                           JOIN orders o        ON o.order_id = t.order_id
                           WHERE tt.event_id = %s""", (event_id,), one=True)
    # Link to the purchase page of the ticketing module (FR-13) once that module provides it.
    buy_url = None
    if any(t["sale_state"] == "on_sale" for t in types):
        try:
            buy_url = url_for("tickets.buy", event_id=event_id)
        except BuildError:
            buy_url = None
    # "You may also like": upcoming events of the same category (same city first), and more events of
    # the same organizer. Only published events of approved, active organizers, as in the search.
    listed = """FROM events e2
                JOIN venues v2              ON v2.venue_id = e2.venue_id
                JOIN organizer_profiles op2 ON op2.user_id = e2.organizer_id AND op2.status = 'approved'
                JOIN users u2               ON u2.user_id  = op2.user_id AND u2.is_active = TRUE
                WHERE e2.status = 'published' AND e2.start_time > NOW() AND e2.event_id <> %s"""
    similar = query("SELECT e2.event_id, e2.title, e2.start_time, v2.city " + listed + """
                       AND e2.category_id = %s
                     ORDER BY (v2.city = %s) DESC, e2.start_time, e2.event_id LIMIT 4""",
                    (event_id, event["category_id"], event["city"]))
    from_organizer = query("SELECT e2.event_id, e2.title, e2.start_time, v2.city " + listed + """
                              AND e2.organizer_id = %s
                            ORDER BY e2.start_time, e2.event_id LIMIT 4""", (event_id, event["organizer_id"]))
    stats = None
    if is_owner or is_admin:
        stats = {"sold": sum(t["quota"] - t["remaining"] for t in types), "seats": sum(t["quota"] for t in types),
                 "revenue": sum((t["quota"] - t["remaining"]) * t["price"] for t in types)}
    return render_template("events/detail.html", event=event, types=types, is_owner=is_owner,
                           capacity=capacity["capacity"] if capacity else None, has_tickets=ticket_rows["total"] > 0,
                           ticket_rows=ticket_rows,
                           buy_url=buy_url, similar=similar, from_organizer=from_organizer, stats=stats,
                           now=_db_now())


def _ics_text(value):
    """Escape text for an iCalendar property (RFC 5545): backslash, comma, semicolon, new lines."""
    value = (value or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return value.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "")


@bp.route("/<int:event_id>/calendar.ics")
def calendar(event_id):
    """Download a published event as an .ics file, so visitors can add it to their calendar."""
    event = query("""SELECT e.event_id, e.title, e.description, e.start_time, e.end_time, e.status,
                            v.name AS venue, v.address, v.city
                     FROM events e
                     JOIN venues v              ON v.venue_id = e.venue_id
                     JOIN organizer_profiles op ON op.user_id = e.organizer_id AND op.status = 'approved'
                     JOIN users u               ON u.user_id  = op.user_id AND u.is_active = TRUE
                     WHERE e.event_id = %s AND e.status = 'published'""", (event_id,), one=True)
    if event is None:
        abort(404)
    stamp = "%Y%m%dT%H%M%S"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Data Menders//Local Events//EN", "BEGIN:VEVENT",
             f"UID:event-{event['event_id']}@data-menders.local",
             f"DTSTAMP:{_db_now().strftime(stamp)}",
             f"DTSTART:{event['start_time'].strftime(stamp)}",
             f"DTEND:{event['end_time'].strftime(stamp)}",
             "SUMMARY:" + _ics_text(event["title"]),
             "LOCATION:" + _ics_text(f"{event['venue']}, {event['address']}, {event['city']}"),
             "DESCRIPTION:" + _ics_text((event["description"] or "")[:1000]),
             "URL:" + url_for("events.detail", event_id=event_id, _external=True),
             "END:VEVENT", "END:VCALENDAR"]
    return Response("\r\n".join(lines) + "\r\n", mimetype="text/calendar",
                    headers={"Content-Disposition": f"attachment; filename=event-{event_id}.ics"})


# ---------------------------------------------------------------------------
# FR-09 / FR-10: the organizer's events
# ---------------------------------------------------------------------------
# Tabs of "My events": a fixed WHERE fragment and ORDER BY for each (never built from user input).
# Upcoming events and drafts are listed soonest first; past and cancelled ones most recent first.
MY_EVENT_TABS = {
    "upcoming":  ("e.status = 'published' AND e.start_time > NOW()",  "e.start_time, e.event_id"),
    "past":      ("e.status = 'published' AND e.start_time <= NOW()", "e.start_time DESC, e.event_id DESC"),
    "drafts":    ("e.status = 'draft'",                               "e.start_time, e.event_id"),
    "cancelled": ("e.status = 'cancelled'",                           "e.start_time DESC, e.event_id DESC"),
    "all":       ("TRUE",                                             "e.start_time DESC, e.event_id DESC"),
}


def page_links(page, pages, around=2):
    """Page numbers to show: first, last and `around` on each side of the current page; None = gap."""
    shown = sorted({1, pages} | set(range(max(1, page - around), min(pages, page + around) + 1)))
    links, previous = [], 0
    for number in shown:
        if number - previous > 1:
            links.append(None)
        links.append(number)
        previous = number
    return links


@bp.route("/mine")
@role_required("organizer")
def mine():
    """Q-12: own events with ticket types, tickets sold, revenue and 'can be deleted', in tabs with
    numbered pages and a title search; totals of the organizer; Q-13 warning."""
    uid = session["user_id"]
    tab = request.args.get("tab", "upcoming")
    if tab not in MY_EVENT_TABS:
        tab = "upcoming"
    condition, order = MY_EVENT_TABS[tab]
    title = request.args.get("q", "").strip()[:100]
    search, search_params = "", ()
    if title:
        # LIKE with the wildcards of the user's text escaped, so "50%" means the characters 5, 0, %.
        escaped = title.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        search, search_params = " AND e.title LIKE %s", ("%" + escaped + "%",)
    counts = query("""SELECT COALESCE(SUM(status = 'published' AND start_time > NOW()), 0)  AS upcoming,
                             COALESCE(SUM(status = 'published' AND start_time <= NOW()), 0) AS past,
                             COALESCE(SUM(status = 'draft'), 0)                             AS drafts,
                             COALESCE(SUM(status = 'cancelled'), 0)                         AS cancelled,
                             COUNT(*)                                                       AS `all`
                      FROM events e WHERE organizer_id = %s""" + search, (uid,) + search_params, one=True)
    pages = max(1, -(-int(counts[tab]) // PAGE_SIZE))              # ceiling division
    page = min(max(_to_int(request.args.get("page")) or 1, 1), pages)
    # The list of one organizer is small (hundreds to a few thousand rows), so numbered pages with
    # OFFSET are cheap here; the public search keeps keyset paging (Q-10).
    rows = query("""SELECT e.event_id, e.title, e.start_time, e.status,
                           COUNT(DISTINCT tt.ticket_type_id) AS type_count,
                           COUNT(o.order_id) AS tickets_sold,
                           COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price END), 0) AS revenue,
                           (COUNT(t.ticket_id) = 0) AS deletable,
                           (SELECT COALESCE(SUM(q.quota), 0) FROM ticket_types q WHERE q.event_id = e.event_id) AS seats,
                           (e.start_time > NOW()) AS upcoming
                    FROM events e
                    LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
                    LEFT JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
                    LEFT JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
                    WHERE e.organizer_id = %s AND """ + condition + search + """
                    GROUP BY e.event_id, e.title, e.start_time, e.status
                    ORDER BY """ + order + """
                    LIMIT %s OFFSET %s""", (uid,) + search_params + (PAGE_SIZE, (page - 1) * PAGE_SIZE))
    # Totals over all own events: paid tickets and revenue.
    totals = query("""SELECT COUNT(o.order_id) AS sold,
                             COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price END), 0) AS revenue
                      FROM events e
                      JOIN ticket_types tt ON tt.event_id = e.event_id
                      JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
                      LEFT JOIN orders o   ON o.order_id = t.order_id AND o.status = 'paid'
                      WHERE e.organizer_id = %s""", (uid,), one=True)
    # Q-13: own published events in the next 7 days without a paid ticket.
    no_sales = query("""SELECT e.event_id, e.title, e.start_time
                        FROM events e
                        WHERE e.organizer_id = %s AND e.status = 'published'
                          AND e.start_time BETWEEN NOW() AND NOW() + INTERVAL 7 DAY
                          AND NOT EXISTS (SELECT 1 FROM ticket_types tt
                                          JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                                          JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
                                          WHERE tt.event_id = e.event_id)
                        ORDER BY e.start_time""", (uid,))
    return render_template("events/mine.html", rows=rows, no_sales=no_sales, tab=tab, counts=counts,
                           page=page, pages=pages, page_links=page_links(page, pages), title=title,
                           totals=totals)


def _form_choices(event=None):
    """Active categories and venues for the form. When editing, the event's own category and venue
    are listed too even if an admin deactivated them since, so the event can still be saved."""
    keep_category = event["category_id"] if event else None
    keep_venue = event["venue_id"] if event else None
    categories = query("""SELECT category_id, name, is_active FROM event_categories
                          WHERE is_active = TRUE OR category_id = %s ORDER BY name""", (keep_category,))
    venues = query("""SELECT v.venue_id, v.name, v.city, v.is_active,
                             (SELECT vc.capacity FROM venue_capacities vc
                              WHERE vc.venue_id = v.venue_id AND vc.valid_from <= NOW()
                              ORDER BY vc.valid_from DESC LIMIT 1) AS capacity
                      FROM venues v WHERE v.is_active = TRUE OR v.venue_id = %s
                      ORDER BY v.city, v.name""", (keep_venue,))
    return categories, venues


def _read_event_form():
    form = {k: request.form.get(k, "").strip() for k in
            ("title", "description", "category_id", "venue_id", "start_time", "end_time")}
    errors = {}
    if not form["title"] or len(form["title"]) > 150:
        errors["title"] = "Enter a title between 1 and 150 characters."
    if len(form["description"]) > 5000:
        errors["description"] = "The description can be at most 5,000 characters."
    values = {"category_id": _to_int(form["category_id"]), "venue_id": _to_int(form["venue_id"]),
              "start_time": _parse_dt(form["start_time"]), "end_time": _parse_dt(form["end_time"])}
    if values["category_id"] is None:
        errors["category_id"] = "Choose a category."
    if values["venue_id"] is None:
        errors["venue_id"] = "Choose a venue."
    if values["start_time"] is None:
        errors["start_time"] = "Choose a valid start date and time."
    if values["end_time"] is None:
        errors["end_time"] = "Choose a valid end date and time."
    elif values["start_time"] and values["end_time"] <= values["start_time"]:
        errors["end_time"] = "The end must be after the start."
    return form, values, errors


def _check_place_and_time(cur, values, now, venues, current=None, keep_inactive_category=False):
    """Shared checks for a new schedule: future start, active venue and category, no other event at
    the venue at the same time, defined capacity. `current` is the event itself (None for a new one):
    it is left out of the overlap check. Only an edit passes keep_inactive_category=True, so an event
    may keep its own category after an admin deactivated it; publishing still needs an active one."""
    if values["start_time"] <= now:
        raise EventRuleError("The event must start in the future.")
    venue = venues.get(values["venue_id"])
    if venue is None or not venue["is_active"]:
        raise EventRuleError("Choose an active venue.")
    category = _fetch_one(cur, "SELECT is_active FROM event_categories WHERE category_id = %s FOR SHARE",
                          (values["category_id"],))
    keeps_category = (keep_inactive_category and current is not None
                      and current["category_id"] == values["category_id"])
    if category is None or not (category["is_active"] or keeps_category):
        raise EventRuleError("Choose an active category.")
    # One venue, one event at a time. The caller holds the venue row FOR UPDATE, so two requests
    # cannot book the same slot at once; FOR SHARE reads the latest committed events, not the
    # snapshot an edit may have opened before it waited for the venue lock. Cancelled events free their slot.
    clash = _fetch_one(cur, """SELECT start_time, end_time FROM events
                               WHERE venue_id = %s AND status <> 'cancelled' AND event_id <> %s
                                 AND start_time < %s AND end_time > %s
                               ORDER BY start_time LIMIT 1 FOR SHARE""",
                       (values["venue_id"], current["event_id"] if current else 0,
                        values["end_time"], values["start_time"]))
    if clash is not None:
        raise EventRuleError(f"{venue['name']} already has another event from "
                             f"{clash['start_time']:%d %b %Y %H:%M} to {clash['end_time']:%d %b %Y %H:%M}. "
                             "Choose another time or venue.")
    capacity = _capacity_at(cur, values["venue_id"], values["start_time"])
    if capacity is None:
        raise EventRuleError("This venue has no capacity defined for that date.")
    return capacity


@bp.route("/new", methods=["GET", "POST"])
@role_required("organizer")
def create():
    """FR-09: create an event as a draft."""
    categories, venues = _form_choices()
    form = {"title": "", "description": "", "category_id": "", "venue_id": "", "start_time": "", "end_time": ""}
    copied = None
    if request.method == "GET" and _to_int(request.args.get("copy")):
        # "Duplicate": start a new draft with the text, category and venue of an own event (not its dates).
        copied = query("SELECT * FROM events WHERE event_id = %s AND organizer_id = %s",
                       (_to_int(request.args.get("copy")), session["user_id"]), one=True)
        if copied:
            form.update(title=copied["title"], description=copied["description"] or "",
                        category_id=str(copied["category_id"]), venue_id=str(copied["venue_id"]))
    errors = {}
    if request.method == "POST":
        form, values, errors = _read_event_form()
        if not errors:
            try:
                with _tx() as cur:
                    _check_organizer(cur)
                    locked = _lock_venues(cur, values["venue_id"])
                    _check_place_and_time(cur, values, _db_now(cur), locked)
                    cur.execute("""INSERT INTO events (organizer_id, venue_id, category_id, title, description,
                                                       start_time, end_time)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                                (session["user_id"], values["venue_id"], values["category_id"], form["title"],
                                 form["description"] or None, values["start_time"], values["end_time"]))
                    new_id = cur.lastrowid
            except EventRuleError as exc:
                errors["general"] = str(exc)
            except Error as exc:
                errors["general"] = _db_error_message(exc, "Could not save the event. Please try again.")
            else:
                flash("Draft created. Add at least one ticket type, then publish it.", "success")
                return redirect(url_for("events.ticket_types", event_id=new_id))
    return render_template("events/form.html", form=form, errors=errors, event=None, locked_schedule=False,
                           categories=categories, venues=venues, copied=copied), (400 if errors else 200)


@bp.route("/<int:event_id>/edit", methods=["GET", "POST"])
@role_required("organizer")
def edit(event_id):
    """FR-09: edit an own event. Date, venue and category change only while no ticket is sold."""
    event = query("SELECT * FROM events WHERE event_id = %s", (event_id,), one=True)
    if event is None:
        abort(404)
    if event["organizer_id"] != session.get("user_id"):
        abort(403)
    if event["status"] == "cancelled":
        flash("Cancelled events cannot be edited.", "warning")
        return redirect(url_for("events.detail", event_id=event_id))
    locked_schedule = query("""SELECT 1 AS x FROM tickets t JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                               WHERE tt.event_id = %s LIMIT 1""", (event_id,), one=True) is not None
    categories, venues = _form_choices(event)
    form = {"title": event["title"], "description": event["description"] or "",
            "category_id": str(event["category_id"]), "venue_id": str(event["venue_id"]),
            "start_time": event["start_time"].strftime(DATE_INPUT), "end_time": event["end_time"].strftime(DATE_INPUT)}
    errors = {}
    if request.method == "POST":
        form, values, errors = _read_event_form()
        if not errors:
            try:
                with _tx() as cur:
                    _check_organizer(cur)
                    current, locked = _lock_own_event(cur, event_id, extra_venue=values["venue_id"])
                    if current["status"] == "cancelled":
                        raise EventRuleError("Cancelled events cannot be edited.")
                    schedule_changed = (values["venue_id"] != current["venue_id"]
                                        or values["category_id"] != current["category_id"]
                                        or values["start_time"] != current["start_time"]
                                        or values["end_time"] != current["end_time"])
                    if schedule_changed:
                        if _has_tickets(cur, event_id=event_id):
                            raise EventRuleError("Tickets have been sold: only the title and description can change. "
                                                 "Cancel the event if it cannot take place as planned.")
                        capacity = _check_place_and_time(cur, values, _db_now(cur), locked, current,
                                                         keep_inactive_category=True)
                        types = _quota_rows(cur, event_id)
                        total = sum(t["quota"] for t in types)
                        if total > capacity:
                            raise EventRuleError(f"The ticket types have {total:,} seats in total; the venue holds "
                                                 f"{capacity:,} on that date.")
                        if any(t["sales_end"] > values["start_time"] for t in types):
                            raise EventRuleError("Some ticket sales would end after the new start. "
                                                 "Edit those ticket types first.")
                    cur.execute("""UPDATE events SET title = %s, description = %s, category_id = %s, venue_id = %s,
                                                     start_time = %s, end_time = %s
                                   WHERE event_id = %s AND organizer_id = %s AND status IN ('draft', 'published')""",
                                (form["title"], form["description"] or None, values["category_id"], values["venue_id"],
                                 values["start_time"], values["end_time"], event_id, session["user_id"]))
            except EventRuleError as exc:
                errors["general"] = str(exc)
            except Error as exc:
                errors["general"] = _db_error_message(exc, "Could not save the event. Please try again.")
            else:
                flash("Event updated.", "success")
                return redirect(url_for("events.detail", event_id=event_id))
    return render_template("events/form.html", form=form, errors=errors, event=event, locked_schedule=locked_schedule,
                           categories=categories, venues=venues), (400 if errors else 200)


@bp.route("/<int:event_id>/publish", methods=["POST"])
@role_required("organizer")
def publish(event_id):
    """FR-09: publish a future draft with at least one ticket type that fits the venue."""
    try:
        with _tx() as cur:
            _check_organizer(cur)
            event, venues = _lock_own_event(cur, event_id)
            if event["status"] != "draft":
                raise EventRuleError("Only drafts can be published.")
            values = {"venue_id": event["venue_id"], "category_id": event["category_id"],
                      "start_time": event["start_time"], "end_time": event["end_time"]}
            capacity = _check_place_and_time(cur, values, _db_now(cur), venues, event)
            types = _quota_rows(cur, event_id)
            if not types:
                raise EventRuleError("Add at least one ticket type before publishing.")
            total = sum(t["quota"] for t in types)
            if total > capacity:
                raise EventRuleError(f"The ticket types have {total:,} seats; the venue holds {capacity:,} on that date.")
            cur.execute("UPDATE events SET status = 'published' WHERE event_id = %s AND status = 'draft'", (event_id,))
    except EventRuleError as exc:
        flash(str(exc), "warning")
    except Error:
        flash("Could not publish the event. Please try again.", "danger")
    else:
        flash("Event published.", "success")
    return redirect(url_for("events.detail", event_id=event_id))


@bp.route("/<int:event_id>/cancel", methods=["POST"])
@role_required("organizer")
def cancel(event_id):
    """FR-10: cancel an own, published, upcoming event and its paid orders in one transaction.

    Refused once any ticket has been checked in (check-in opens 3 hours before the start): a used
    ticket must keep a paid order, the same rule the ticketing module applies to single orders.
    """
    try:
        with _tx() as cur:
            _check_organizer(cur)
            event, _ = _lock_own_event(cur, event_id)
            if event["status"] != "published":
                raise EventRuleError("Only published events can be cancelled.")
            if event["start_time"] <= _db_now(cur):
                raise EventRuleError("An event that has already started cannot be cancelled.")
            # Locking read: a check-in running at the same moment either commits first and is seen
            # here, or waits for this transaction and then finds the order cancelled.
            if _fetch_one(cur, """SELECT 1 AS x FROM tickets t
                                  JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                                  WHERE tt.event_id = %s AND t.checked_in_at IS NOT NULL
                                  LIMIT 1 FOR SHARE""", (event_id,)) is not None:
                raise EventRuleError("Guests have already been checked in, so this event can no longer be cancelled.")
            cur.execute("""UPDATE events SET status = 'cancelled', cancelled_at = NOW()
                           WHERE event_id = %s AND status = 'published' AND start_time > NOW()""", (event_id,))
            # NOW() is read again by this statement: if the start passed since the check above, no row
            # changed. Stop here, so the orders below are not cancelled for an event that stays published
            # (the exception rolls the whole transaction back).
            if cur.rowcount != 1:
                raise EventRuleError("An event that has already started cannot be cancelled.")
            cur.execute("""UPDATE orders o
                           SET o.status = 'cancelled', o.cancelled_at = GREATEST(NOW(), o.created_at)
                           WHERE o.status = 'paid'
                             AND EXISTS (SELECT 1 FROM tickets t
                                         JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                                         WHERE t.order_id = o.order_id AND tt.event_id = %s)""", (event_id,))
            orders = cur.rowcount
    except EventRuleError as exc:
        flash(str(exc), "warning")
    except Error:
        flash("Could not cancel the event. Please try again.", "danger")
    else:
        flash(f"Event cancelled. {orders} paid order(s) were cancelled and their seats released.", "success")
    return redirect(url_for("events.detail", event_id=event_id))


@bp.route("/<int:event_id>/delete", methods=["POST"])
@role_required("organizer")
def delete(event_id):
    """FR-10: delete an own event only if no ticket was ever sold (ticket types go by CASCADE)."""
    try:
        with _tx() as cur:
            _check_organizer(cur)
            _lock_own_event(cur, event_id)
            if _has_tickets(cur, event_id=event_id):
                raise EventRuleError("Tickets have been sold for this event: cancel it instead of deleting it.")
            cur.execute("DELETE FROM events WHERE event_id = %s AND organizer_id = %s", (event_id, session["user_id"]))
    except EventRuleError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("events.detail", event_id=event_id))
    except IntegrityError:
        flash("Tickets have been sold for this event: cancel it instead of deleting it.", "warning")
        return redirect(url_for("events.detail", event_id=event_id))
    except Error:
        flash("Could not delete the event. Please try again.", "danger")
        return redirect(url_for("events.detail", event_id=event_id))
    flash("Event deleted.", "success")
    return redirect(url_for("events.mine"))


# ---------------------------------------------------------------------------
# FR-11: ticket types
# ---------------------------------------------------------------------------
def _read_type_form():
    form = {k: request.form.get(k, "").strip() for k in ("name", "price", "quota", "sales_start", "sales_end")}
    errors = {}
    if not form["name"] or len(form["name"]) > 50:
        errors["name"] = "Enter a name between 1 and 50 characters."
    price = None
    try:
        price = Decimal(form["price"])
        if not price.is_finite() or price < 0 or price > MAX_PRICE or price != price.quantize(Decimal("0.01")):
            raise InvalidOperation
    except InvalidOperation:
        errors["price"] = "Enter a price of 0 or more with at most two decimals."
    quota = _to_int(form["quota"])
    if quota is None or not 1 <= quota <= 2147483647:
        errors["quota"] = "Enter a whole number of seats, at least 1."
    sales_start, sales_end = _parse_dt(form["sales_start"]), _parse_dt(form["sales_end"])
    if sales_start is None:
        errors["sales_start"] = "Choose a valid date and time."
    if sales_end is None:
        errors["sales_end"] = "Choose a valid date and time."
    elif sales_start and sales_end <= sales_start:
        errors["sales_end"] = "Sales must end after they start."
    return form, {"price": price, "quota": quota, "sales_start": sales_start, "sales_end": sales_end}, errors


def _check_type_against_event(cur, event, values, other_quota, now):
    if event["status"] not in ("draft", "published"):
        raise EventRuleError("Ticket types of a cancelled event cannot change.")
    if event["start_time"] <= now:
        raise EventRuleError("The event has already started.")
    if values["sales_end"] > event["start_time"]:
        raise EventRuleError("Ticket sales must end by the start of the event.")
    capacity = _capacity_at(cur, event["venue_id"], event["start_time"])
    if capacity is None:
        raise EventRuleError("The venue has no capacity defined for the event date.")
    if other_quota + values["quota"] > capacity:
        raise EventRuleError(f"The venue holds {capacity:,} on the event date; the other ticket types already use "
                             f"{other_quota:,} seats, so at most {max(capacity - other_quota, 0):,} are left.")


def _type_page(event_id, form=None, errors=None):
    event = query("SELECT * FROM events WHERE event_id = %s", (event_id,), one=True)
    if event is None:
        abort(404)
    if event["organizer_id"] != session.get("user_id"):
        abort(403)
    types = query("""SELECT tt.*, COUNT(t.ticket_id) AS tickets_any,
                            COUNT(o.order_id) AS tickets_paid
                     FROM ticket_types tt
                     LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                     LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
                     WHERE tt.event_id = %s
                     GROUP BY tt.ticket_type_id ORDER BY tt.price, tt.ticket_type_id""", (event_id,))
    capacity = query("""SELECT capacity FROM venue_capacities WHERE venue_id = %s AND valid_from <= %s
                        ORDER BY valid_from DESC LIMIT 1""", (event["venue_id"], event["start_time"]), one=True)
    blank = {"name": "", "price": "", "quota": "", "sales_start": "",
             "sales_end": event["start_time"].strftime(DATE_INPUT)}
    errors = errors or {}
    return render_template("events/ticket_types.html", event=event, types=types,
                           capacity=capacity["capacity"] if capacity else None,
                           total_quota=sum(t["quota"] for t in types), form=form or blank,
                           errors=errors), (400 if errors else 200)


@bp.route("/<int:event_id>/ticket-types", methods=["GET", "POST"])
@role_required("organizer")
def ticket_types(event_id):
    """FR-11: list ticket types and add a new one (capacity on the event date, venue locked first)."""
    if request.method == "GET":
        return _type_page(event_id)
    form, values, errors = _read_type_form()
    if not errors:
        try:
            with _tx() as cur:
                _check_organizer(cur)
                event, _ = _lock_own_event(cur, event_id)
                other = sum(t["quota"] for t in _quota_rows(cur, event_id))
                _check_type_against_event(cur, event, values, other, _db_now(cur))
                cur.execute("""INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
                               VALUES (%s, %s, %s, %s, %s, %s)""",
                            (event_id, form["name"], values["price"], values["quota"],
                             values["sales_start"], values["sales_end"]))
        except EventRuleError as exc:
            errors["general"] = str(exc)
        except IntegrityError as exc:
            errors["name" if exc.errno == 1062 else "general"] = (
                "This event already has a ticket type with that name." if exc.errno == 1062
                else _db_error_message(exc, "The ticket type breaks a database rule."))
        except Error as exc:
            errors["general"] = _db_error_message(exc, "Could not add the ticket type. Please try again.")
        else:
            flash("Ticket type added.", "success")
            return redirect(url_for("events.ticket_types", event_id=event_id))
    return _type_page(event_id, form, errors)


@bp.route("/<int:event_id>/ticket-types/<int:type_id>/edit", methods=["GET", "POST"])
@role_required("organizer")
def ticket_type_edit(event_id, type_id):
    """FR-11: edit a ticket type only while none of its tickets exists; capacity is checked again."""
    event = query("SELECT * FROM events WHERE event_id = %s", (event_id,), one=True)
    current = query("SELECT * FROM ticket_types WHERE ticket_type_id = %s AND event_id = %s",
                    (type_id, event_id), one=True)
    if event is None or current is None:
        abort(404)
    if event["organizer_id"] != session.get("user_id"):
        abort(403)
    form = {"name": current["name"], "price": f"{current['price']:.2f}", "quota": str(current["quota"]),
            "sales_start": current["sales_start"].strftime(DATE_INPUT),
            "sales_end": current["sales_end"].strftime(DATE_INPUT)}
    errors = {}
    if request.method == "POST":
        form, values, errors = _read_type_form()
        if not errors:
            try:
                with _tx() as cur:
                    _check_organizer(cur)
                    locked_event, _ = _lock_own_event(cur, event_id)
                    types = _quota_rows(cur, event_id)
                    if not any(t["ticket_type_id"] == type_id for t in types):
                        abort(404)
                    if _has_tickets(cur, ticket_type_id=type_id):
                        raise EventRuleError("Tickets of this type exist, so it can no longer be changed.")
                    other = sum(t["quota"] for t in types if t["ticket_type_id"] != type_id)
                    _check_type_against_event(cur, locked_event, values, other, _db_now(cur))
                    cur.execute("""UPDATE ticket_types SET name = %s, price = %s, quota = %s,
                                                           sales_start = %s, sales_end = %s
                                   WHERE ticket_type_id = %s AND event_id = %s""",
                                (form["name"], values["price"], values["quota"], values["sales_start"],
                                 values["sales_end"], type_id, event_id))
            except EventRuleError as exc:
                errors["general"] = str(exc)
            except IntegrityError as exc:
                errors["name" if exc.errno == 1062 else "general"] = (
                    "This event already has a ticket type with that name." if exc.errno == 1062
                    else _db_error_message(exc, "The ticket type breaks a database rule."))
            except Error as exc:
                errors["general"] = _db_error_message(exc, "Could not save the ticket type. Please try again.")
            else:
                flash("Ticket type updated.", "success")
                return redirect(url_for("events.ticket_types", event_id=event_id))
    return render_template("events/ticket_type_form.html", event=event, ticket_type=current, form=form,
                           errors=errors), (400 if errors else 200)


@bp.route("/<int:event_id>/ticket-types/<int:type_id>/delete", methods=["POST"])
@role_required("organizer")
def ticket_type_delete(event_id, type_id):
    """FR-11: remove a ticket type without tickets; a published event keeps at least one type."""
    try:
        with _tx() as cur:
            _check_organizer(cur)
            event, _ = _lock_own_event(cur, event_id)
            types = _quota_rows(cur, event_id)
            if not any(t["ticket_type_id"] == type_id for t in types):
                abort(404)
            if event["status"] == "cancelled":
                raise EventRuleError("Ticket types of a cancelled event cannot change.")
            if _has_tickets(cur, ticket_type_id=type_id):
                raise EventRuleError("Tickets of this type exist, so it cannot be removed.")
            if event["status"] == "published" and len(types) <= 1:
                raise EventRuleError("A published event needs at least one ticket type.")
            cur.execute("DELETE FROM ticket_types WHERE ticket_type_id = %s AND event_id = %s", (type_id, event_id))
    except EventRuleError as exc:
        flash(str(exc), "warning")
    except Error:
        flash("Could not remove the ticket type. Please try again.", "danger")
    else:
        flash("Ticket type removed.", "success")
    return redirect(url_for("events.ticket_types", event_id=event_id))
