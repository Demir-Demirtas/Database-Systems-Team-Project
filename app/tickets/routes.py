"""Ticketing module — owner: Salih Yiğit Dönmez (FR-13 … FR-16, NFR-07, NFR-08).

Tables: orders, tickets. The SQL here is the SQL of sql/orders_crud.sql and
sql/orders_queries.sql with %s parameters (NFR-06).

Routes (prefix /tickets)
  GET  /                           FR-14  my orders, upcoming first (Q-T2)
  GET  /orders/<order_id>          FR-14  one order with its ticket codes
  POST /orders/<order_id>/cancel   FR-15  cancel an order
  GET  /buy/<event_id>             FR-13  ticket types of an event and the order form
  POST /buy/<event_id>             FR-13  buy tickets in one transaction (NFR-07, NFR-08)
  GET  /checkin                    FR-16  the organizer's events, to choose one, with Q-T4
                                          (sold-out types) and Q-T1 (cancellation rate)
  GET  /checkin/<event_id>         FR-16  check-in form, entry count and attendee list (Q-T3)
  POST /checkin/<event_id>         FR-16  check in a ticket code (NFR-08)

Rules (the same as in sql/orders_crud.sql):
  - Any active user can buy (attendee, organizer, admin), but not for an event they organize.
  - One order = one event, 1 to 10 tickets, 'free' only when the total is 0.
  - One person holds at most 10 tickets (in paid orders) for an event, so the quota cannot be
    bought up with many small orders.
  - A buy form can be sent only once: a double click or a resent form does not book twice.
  - The buyer pays the price shown on the page: if it changed meanwhile, nothing is booked.
  - An order is cancelled, never deleted; then its seats are free again.
  - Check-in is open from 3 hours before the start until the end of the event.

Locks are always taken in this order, like in the events and admin modules, so two
requests cannot wait for each other (deadlock):
buyer (users row, purchase only) -> event -> ticket types (by id) -> order -> tickets.
"""
import re
import secrets
from contextlib import contextmanager
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error, IntegrityError, errorcode
from werkzeug.routing import BuildError

from ..auth.decorators import login_required, role_required
from ..db import get_db, query, transaction

bp = Blueprint("tickets", __name__)

PAGE_SIZE = 20                       # NFR-05: lists are paginated at 20 items
MAX_TICKETS_PER_ORDER = 10
MAX_TICKETS_PER_EVENT = 10           # per person, over all their paid orders for the event
CHECKIN_OPENS_HOURS = 3              # check-in opens this long before the start (FR-16)
PAYMENT_METHODS = {"credit_card": "Credit card", "debit_card": "Debit card",
                   "bank_transfer": "Bank transfer"}       # 'free' is set automatically
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"         # no O, I, 0, 1 (schema CHECK)
CODE_LENGTH = 12
CODE_PATTERN = re.compile(r"[A-HJ-NP-Z2-9]{12}")
BUSY_ERRORS = (errorcode.ER_LOCK_DEADLOCK, errorcode.ER_LOCK_WAIT_TIMEOUT)

# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------
# Q-T2 (Q-17): one row per order with the event, ticket count and total (the total is not stored).
_ORDER_SUMMARY = """SELECT o.order_id, o.created_at, o.status, o.payment_method, o.cancelled_at,
       e.event_id, e.title, e.start_time, e.status AS event_status, v.name AS venue, v.city,
       COUNT(*) AS ticket_count, SUM(tt.price) AS total_amount,
       COUNT(t.checked_in_at) AS checked_in,
       (e.start_time > NOW()) AS upcoming
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
JOIN venues v        ON v.venue_id = e.venue_id
WHERE {where}
GROUP BY o.order_id, o.created_at, o.status, o.payment_method, o.cancelled_at,
         e.event_id, e.title, e.start_time, e.status, v.name, v.city"""

# Upcoming events first (soonest first), then past ones (latest first).
MY_ORDERS = _ORDER_SUMMARY.format(where="o.user_id = %s") + """
ORDER BY upcoming DESC, CASE WHEN e.start_time > NOW() THEN e.start_time END,
         e.start_time DESC, o.order_id DESC
LIMIT %s OFFSET %s"""

# The user_id check means nobody can open someone else's order (NFR-02).
ONE_ORDER = _ORDER_SUMMARY.format(where="o.order_id = %s AND o.user_id = %s")

ORDER_TICKETS = """SELECT t.ticket_id, t.ticket_code, t.checked_in_at, tt.name AS ticket_type, tt.price
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE o.order_id = %s AND o.user_id = %s
ORDER BY t.ticket_id"""

# The event of an order (all tickets of an order are for one event); only the user's own orders.
ORDER_EVENT = """SELECT tt.event_id
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE o.order_id = %s AND o.user_id = %s
LIMIT 1"""

# U (FR-15): logical delete. 0 rows means refused.
CANCEL = """UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = NOW()
WHERE o.order_id = %s AND o.user_id = %s AND o.status = 'paid'
  AND NOT EXISTS (SELECT 1
                  FROM tickets t
                  JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                  JOIN events e        ON e.event_id = tt.event_id
                  WHERE t.order_id = o.order_id
                    AND (e.start_time <= NOW() OR t.checked_in_at IS NOT NULL))"""

# Lock the ticket types of the order (shared) before the order itself, in id order.
LOCK_ORDER_TYPES = """SELECT tt.ticket_type_id
FROM tickets t
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE t.order_id = %s
ORDER BY tt.ticket_type_id
FOR SHARE OF tt"""

# Why a cancel was refused (locking read, so it sees the latest state).
CANCEL_REASON = """SELECT o.status, MIN(e.start_time) <= NOW() AS started,
       COUNT(t.checked_in_at) AS checked_in
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
WHERE o.order_id = %s
GROUP BY o.order_id, o.status
FOR SHARE OF o, t"""

# The event shown on the buy page.
EVENT_INFO = """SELECT e.event_id, e.title, e.start_time, e.end_time, e.status, e.organizer_id,
       v.name AS venue, v.address, v.city, op.organization_name,
       (op.status = 'approved' AND org.is_active = TRUE) AS organizer_ok,
       (e.start_time > NOW()) AS upcoming
FROM events e
JOIN venues v              ON v.venue_id = e.venue_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users org             ON org.user_id = e.organizer_id
WHERE e.event_id = %s"""

# Remaining seats per ticket type (quota minus tickets in paid orders) and whether sales are open.
EVENT_TYPES = """SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end,
       tt.quota - COUNT(o.order_id) AS remaining,
       (NOW() BETWEEN tt.sales_start AND tt.sales_end) AS on_sale,
       (NOW() < tt.sales_start) AS not_started
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = %s
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end
ORDER BY tt.price, tt.ticket_type_id"""

# C (FR-13, NFR-07): the purchase transaction, step by step.
# 1. Lock the buyer's row (exclusive). Two purchases of the same person (a double click, two
#    tabs) then run one after the other. This is the first lock and comes before any plain read,
#    so the read view of the transaction is made after the other purchase has committed, and
#    step 3 sees its order without a locking read (a locking read on orders by user would also
#    lock the index gaps next to other users' orders and could deadlock with their purchases).
BUYER = "SELECT is_active FROM users WHERE user_id = %s FOR UPDATE"

# 2. Lock the event row (shared): an event cancel or edit waits until the purchase is done.
LOCK_EVENT = """SELECT e.event_id, e.organizer_id, e.status, (e.start_time > NOW()) AS upcoming,
       (op.status = 'approved' AND org.is_active = TRUE) AS organizer_ok
FROM events e
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users org             ON org.user_id = e.organizer_id
WHERE e.event_id = %s
FOR SHARE OF e"""

# 3. The buyer's tickets for this event in paid orders, and their newest order for it (any status).
BUYER_HOLDINGS = """SELECT COUNT(CASE WHEN o.status = 'paid' THEN 1 END) AS held,
       MAX(o.order_id) AS last_order_id
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE o.user_id = %s AND tt.event_id = %s"""

# The buy page: the buyer's tickets for the event, and their newest order id. The form sends the
# id back; an order for this event with a higher id means the form was already used.
BUYER_PAGE = """SELECT (SELECT COALESCE(MAX(order_id), 0) FROM orders WHERE user_id = %s) AS last_order_id,
       (SELECT COUNT(*) FROM orders o
        JOIN tickets t       ON t.order_id = o.order_id
        JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
        WHERE o.user_id = %s AND o.status = 'paid' AND tt.event_id = %s) AS held"""

# 4. Lock the requested ticket types in id order. {marks} is only "%s, %s, …"; the ids are parameters.
LOCK_TYPES = """SELECT ticket_type_id, event_id, name, price, quota,
       (NOW() BETWEEN sales_start AND sales_end) AS on_sale
FROM ticket_types
WHERE ticket_type_id IN ({marks})
ORDER BY ticket_type_id
FOR UPDATE"""

# 5. Count the sold seats with a locking read (FOR SHARE). A locking read always sees the
#    latest committed rows; a plain SELECT could use the older snapshot of this transaction
#    and miss tickets another buyer committed while we waited for the lock (overselling).
SOLD_COUNTS = """SELECT t.ticket_type_id, COUNT(*) AS sold
FROM tickets t
JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE t.ticket_type_id IN ({marks})
GROUP BY t.ticket_type_id
FOR SHARE"""

# 6. Check the times again. NOW() is the time a statement started, so steps 2 and 4 may have waited
#    for a lock while the event started or the sale ended. No other purchase can hold these rows now.
STILL_OPEN = """SELECT MIN(e.start_time > NOW()) AS upcoming,
       MIN(NOW() BETWEEN tt.sales_start AND tt.sales_end) AS on_sale
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE tt.ticket_type_id IN ({marks})
FOR SHARE"""

# 7. Insert the order and one row per ticket.
INSERT_ORDER = "INSERT INTO orders (user_id, payment_method) VALUES (%s, %s)"
INSERT_TICKET = "INSERT INTO tickets (order_id, ticket_type_id, ticket_code) VALUES (%s, %s, %s)"

# FR-16: the organizer's own event; also whether check-in is open now.
OWN_EVENT = f"""SELECT e.event_id, e.title, e.start_time, e.end_time, e.status,
       v.name AS venue, v.city,
       e.start_time - INTERVAL {CHECKIN_OPENS_HOURS} HOUR AS checkin_opens,
       CASE WHEN NOW() < e.start_time - INTERVAL {CHECKIN_OPENS_HOURS} HOUR THEN 'not_open'
            WHEN NOW() > e.end_time THEN 'closed'
            ELSE 'open' END AS checkin_state
FROM events e
JOIN venues v ON v.venue_id = e.venue_id
WHERE e.event_id = %s AND e.organizer_id = %s"""

# The check-in list: open for check-in now, then upcoming (nearest first), then ended (latest first).
ORGANIZER_EVENTS = f"""SELECT e.event_id, e.title, e.start_time, e.end_time, v.name AS venue, v.city,
       CASE WHEN NOW() < e.start_time - INTERVAL {CHECKIN_OPENS_HOURS} HOUR THEN 'not_open'
            WHEN NOW() > e.end_time THEN 'closed'
            ELSE 'open' END AS checkin_state,
       (SELECT COUNT(*) FROM tickets t
        JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
        JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
        WHERE tt.event_id = e.event_id) AS sold,
       (SELECT COUNT(t.checked_in_at) FROM tickets t
        JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
        JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
        WHERE tt.event_id = e.event_id) AS checked_in
FROM events e
JOIN venues v ON v.venue_id = e.venue_id
WHERE e.organizer_id = %s AND e.status = 'published'
ORDER BY FIELD(checkin_state, 'open', 'not_open', 'closed'),
         CASE WHEN checkin_state <> 'closed' THEN e.start_time END,
         e.end_time DESC, e.event_id
LIMIT %s OFFSET %s"""

# Q-T3 (Q-18): attendee list of the organizer's own event; only tickets of paid orders.
ATTENDEES = """SELECT u.full_name, u.email, tt.name AS ticket_type,
       t.ticket_id, t.ticket_code, t.checked_in_at
FROM tickets t
JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
JOIN users u         ON u.user_id = o.user_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
WHERE tt.event_id = %s AND e.organizer_id = %s
ORDER BY u.full_name, t.ticket_id
LIMIT %s OFFSET %s"""

# How many valid tickets there are and how many are already in (for the door staff).
# The rate per ticket type is Q-23 on the organizer dashboard (social module).
ENTRY_COUNTS = """SELECT COUNT(*) AS sold, COUNT(t.checked_in_at) AS checked_in
FROM tickets t
JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE tt.event_id = %s"""

# Q-T1 (Q-16): cancellation rate and refunded amount per event of the organizer (FR-15, FR-20).
# Same as in sql/orders_queries.sql; the page leaves out events that have no orders (HAVING).
CANCELLATIONS = """SELECT e.event_id, e.title, e.start_time, e.status,
       COUNT(DISTINCT o.order_id) AS orders,
       COUNT(DISTINCT CASE WHEN o.status = 'cancelled' THEN o.order_id END) AS cancelled_orders,
       ROUND(100 * COUNT(DISTINCT CASE WHEN o.status = 'cancelled' THEN o.order_id END)
                 / NULLIF(COUNT(DISTINCT o.order_id), 0), 1) AS cancel_rate_pct,
       COALESCE(SUM(CASE WHEN o.status = 'cancelled' THEN tt.price END), 0) AS refunded_amount
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o        ON o.order_id = t.order_id
WHERE e.organizer_id = %s AND e.status IN ('published', 'cancelled')
GROUP BY e.event_id, e.title, e.start_time, e.status
HAVING COUNT(DISTINCT o.order_id) > 0
ORDER BY cancel_rate_pct DESC, e.start_time"""

# Q-T4 (Q-19): sold-out ticket types of the organizer's upcoming events (FR-12, FR-13).
# Same as in sql/orders_queries.sql.
SOLD_OUT_TYPES = """SELECT e.event_id, e.title, e.start_time, tt.name AS ticket_type, tt.quota
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE e.organizer_id = %s
  AND e.status = 'published'
  AND e.start_time > NOW()
  AND tt.quota <= (SELECT COUNT(*)
                   FROM tickets t
                   JOIN orders o ON o.order_id = t.order_id
                   WHERE t.ticket_type_id = tt.ticket_type_id
                     AND o.status = 'paid')
ORDER BY e.start_time, e.event_id, tt.ticket_type_id"""

LOCK_OWN_EVENT = "SELECT event_id FROM events WHERE event_id = %s AND organizer_id = %s FOR SHARE"

# Find the ticket and lock its ticket type (shared); the order is locked next.
FIND_TICKET = """SELECT t.ticket_id, t.order_id
FROM tickets t
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE t.ticket_code = %s AND tt.event_id = %s
FOR SHARE OF tt"""

LOCK_ORDER = "SELECT order_id FROM orders WHERE order_id = %s FOR UPDATE"

# U (FR-16, NFR-08): one conditional UPDATE. 1 row = admitted, 0 rows = rejected.
CHECK_IN = f"""UPDATE tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
SET t.checked_in_at = NOW()
WHERE t.ticket_code = %s AND tt.event_id = %s AND e.organizer_id = %s
  AND o.status = 'paid' AND t.checked_in_at IS NULL
  AND NOW() BETWEEN e.start_time - INTERVAL {CHECKIN_OPENS_HOURS} HOUR AND e.end_time"""

# Why a scan failed. It only finds tickets of the organizer's own event, so another
# organizer cannot learn anything about them.
SCAN_RESULT = f"""SELECT CASE WHEN o.status = 'cancelled'     THEN 'cancelled'
            WHEN t.checked_in_at IS NOT NULL THEN 'used'
            WHEN NOW() NOT BETWEEN e.start_time - INTERVAL {CHECKIN_OPENS_HOURS} HOUR AND e.end_time THEN 'not_open'
            ELSE 'valid' END AS result,
       t.checked_in_at, u.full_name, tt.name AS ticket_type
FROM tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN users u         ON u.user_id = o.user_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
WHERE t.ticket_code = %s AND tt.event_id = %s AND e.organizer_id = %s
FOR SHARE OF t, o"""


# ---------------------------------------------------------------------------
# CSRF protection and template helpers (same approach as the other modules)
# ---------------------------------------------------------------------------
@bp.before_request
def protect_ticket_forms():
    if request.method == "POST":
        token = session.get("tickets_csrf", "")
        submitted = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
            abort(403)


@bp.app_context_processor
def tickets_template_helpers():
    def tickets_csrf_token():
        if "tickets_csrf" not in session:
            session["tickets_csrf"] = secrets.token_urlsafe(32)
        return session["tickets_csrf"]

    def tickets_event_url(event_id):
        """Link to the event page once the events module provides it; None otherwise."""
        try:
            return url_for("events.detail", event_id=event_id)
        except BuildError:
            return None

    return {"tickets_csrf_token": tickets_csrf_token, "tickets_event_url": tickets_event_url,
            "payment_labels": PAYMENT_METHODS}


@bp.app_template_filter("tickets_dt")
def format_datetime(value, fmt="%d %b %Y, %H:%M"):
    return value.strftime(fmt) if value else ""


@bp.app_template_filter("tickets_money")
def format_money(value):
    return "Free" if not value else "₺{:,.2f}".format(value)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
class PurchaseError(Exception):
    """A purchase rule failed; the message is shown to the buyer."""


class AlreadyOrdered(Exception):
    """The buy form was already sent once; args[0] is the order it created."""


@contextmanager
def _fresh_transaction():
    """A transaction that sees the latest committed data (NFR-07).

    Before every request auth.refresh_session_user runs a SELECT on a connection that is
    not in autocommit mode, which leaves an old read snapshot open. Counting sold seats from
    that snapshot could sell the last seat twice, so it is ended first with a commit.
    """
    get_db().commit()
    with transaction() as cur:
        yield cur


def _one(cur, sql, params):
    cur.execute(sql, params)
    rows = cur.fetchall()
    return rows[0] if rows else None


def _db_message(exc, default):
    if getattr(exc, "errno", None) in BUSY_ERRORS:
        return "Many people are doing this at the same moment. Please try again."
    return default


def _page():
    try:
        return max(1, min(int(request.args.get("page", 1)), 10000))
    except ValueError:
        return 1


def _paged(sql, params, page):
    """Run a LIMIT/OFFSET query and tell whether a next page exists (one extra row is fetched)."""
    rows = query(sql, tuple(params) + (PAGE_SIZE + 1, (page - 1) * PAGE_SIZE))
    return rows[:PAGE_SIZE], len(rows) > PAGE_SIZE


def _new_code():
    """12 random characters from the 32-letter alphabet: 32^12 = 2^60 codes, not guessable (NFR-08)."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def _can_cancel(order):
    return order["status"] == "paid" and order["upcoming"] and not order["checked_in"]


# ---------------------------------------------------------------------------
# FR-14: my orders and one order
# ---------------------------------------------------------------------------
@bp.route("/")
@login_required
def index():
    page = _page()
    orders, has_next = _paged(MY_ORDERS, (session["user_id"],), page)
    return render_template("tickets/index.html", orders=orders, page=page, has_next=has_next)


@bp.route("/orders/<int:order_id>")
@login_required
def order(order_id):
    uid = session["user_id"]
    summary = query(ONE_ORDER, (order_id, uid), one=True)
    if summary is None:
        abort(404)                  # also for other users' orders: their existence is not shown
    tickets = query(ORDER_TICKETS, (order_id, uid))
    return render_template("tickets/order.html", order=summary, tickets=tickets,
                           can_cancel=_can_cancel(summary))


# ---------------------------------------------------------------------------
# FR-15: cancel an order
# ---------------------------------------------------------------------------
@bp.route("/orders/<int:order_id>/cancel", methods=["POST"])
@login_required
def cancel(order_id):
    uid = session["user_id"]
    try:
        with _fresh_transaction() as cur:
            row = _one(cur, ORDER_EVENT, (order_id, uid))
            if row is None:
                abort(404)
            _one(cur, "SELECT event_id FROM events WHERE event_id = %s FOR SHARE", (row["event_id"],))
            cur.execute(LOCK_ORDER_TYPES, (order_id,))
            cur.fetchall()
            _one(cur, LOCK_ORDER, (order_id,))
            cur.execute(CANCEL, (order_id, uid))
            changed = cur.rowcount
            reason = None if changed else _one(cur, CANCEL_REASON, (order_id,))
    except Error as exc:
        flash(_db_message(exc, "The order could not be cancelled. Please try again."), "danger")
        return redirect(url_for("tickets.order", order_id=order_id))

    if changed:
        flash("Your order was cancelled and its seats were released.", "success")
    elif reason["status"] == "cancelled":
        flash("This order is already cancelled.", "info")
    elif reason["checked_in"]:
        flash("A ticket of this order was already used, so the order cannot be cancelled.", "warning")
    else:
        flash("The event has already started, so the order can no longer be cancelled.", "warning")
    return redirect(url_for("tickets.order", order_id=order_id))


# ---------------------------------------------------------------------------
# FR-13: buy tickets
# ---------------------------------------------------------------------------
def _read_quantities(form):
    """{ticket_type_id: quantity} from the qty_<id> fields; 0 or empty means none of that type."""
    items = {}
    for key, value in form.items():
        if not key.startswith("qty_"):
            continue
        type_id, value = key[4:], value.strip() or "0"
        if not re.fullmatch(r"[0-9]{1,9}", type_id) or not re.fullmatch(r"[0-9]{1,3}", value):
            raise PurchaseError("Choose a whole number of tickets for each type.")
        if int(value):
            items[int(type_id)] = int(value)
    total = sum(items.values())
    if total == 0:
        raise PurchaseError("Choose at least one ticket.")
    if total > MAX_TICKETS_PER_ORDER:
        raise PurchaseError(f"An order can have at most {MAX_TICKETS_PER_ORDER} tickets.")
    return items


def _insert_ticket(cur, order_id, type_id):
    """Insert one ticket; a code that is already used (UNIQUE) is generated again."""
    for _ in range(5):
        try:
            cur.execute(INSERT_TICKET, (order_id, type_id, _new_code()))
            return
        except IntegrityError as exc:
            if exc.errno != errorcode.ER_DUP_ENTRY:
                raise
    raise PurchaseError("The ticket codes could not be created. Please try again.")


def _read_form_marker(form):
    """The buyer's newest order id when the buy page was opened (hidden field after_order)."""
    value = form.get("after_order", "")
    if not re.fullmatch(r"[0-9]{1,10}", value):
        raise PurchaseError("This page is out of date. Please choose your tickets again.")
    return int(value)


def _read_seen_prices(form):
    """{ticket_type_id: price} the buyer saw on the page (hidden price_<id> fields); bad values are left out."""
    seen = {}
    for key, value in form.items():
        if key.startswith("price_") and re.fullmatch(r"[0-9]{1,9}", key[6:]) \
                and re.fullmatch(r"[0-9]{1,8}(\.[0-9]{1,2})?", value.strip()):
            seen[int(key[6:])] = Decimal(value.strip())
    return seen


def _place_order(uid, event_id, items, method, after_order, seen_prices):
    """FR-13 in one transaction; any failed rule rolls everything back (NFR-07)."""
    with _fresh_transaction() as cur:
        buyer = _one(cur, BUYER, (uid,))
        if buyer is None or not buyer["is_active"]:
            abort(403)
        event = _one(cur, LOCK_EVENT, (event_id,))
        if event is None or event["status"] == "draft":
            abort(404)
        if event["organizer_id"] == uid:
            raise PurchaseError("You organize this event, so you cannot buy tickets for it.")
        if event["status"] != "published":
            raise PurchaseError("This event was cancelled.")
        if not event["upcoming"]:
            raise PurchaseError("This event has already started.")
        if not event["organizer_ok"]:
            raise PurchaseError("Tickets are not on sale because the organizer is not active.")

        mine = _one(cur, BUYER_HOLDINGS, (uid, event_id))
        if mine["last_order_id"] is not None and mine["last_order_id"] > after_order:
            raise AlreadyOrdered(mine["last_order_id"])       # this form was already sent

        ids = sorted(items)
        marks = ", ".join(["%s"] * len(ids))
        cur.execute(LOCK_TYPES.format(marks=marks), ids)
        types = {r["ticket_type_id"]: r for r in cur.fetchall()}
        if set(types) != set(ids) or any(t["event_id"] != event_id for t in types.values()):
            raise PurchaseError("All tickets of an order must be for this event. Please choose again.")

        cur.execute(SOLD_COUNTS.format(marks=marks), ids)
        sold = {r["ticket_type_id"]: r["sold"] for r in cur.fetchall()}
        for type_id in ids:
            t = types[type_id]
            if not t["on_sale"]:
                raise PurchaseError(f"{t['name']}: tickets are not on sale at the moment.")
            left = t["quota"] - sold.get(type_id, 0)
            if items[type_id] > left:
                raise PurchaseError(f"{t['name']}: only {max(left, 0)} seat(s) left.")
        if mine["held"] + sum(items.values()) > MAX_TICKETS_PER_EVENT:
            raise PurchaseError(
                f"One person can have at most {MAX_TICKETS_PER_EVENT} tickets for an event. You already "
                f"have {mine['held']}, so you can buy {max(MAX_TICKETS_PER_EVENT - mine['held'], 0)} more.")
        # The organizer may change the price of a type that has no sales yet while the page is open:
        # the buyer pays only the price they saw (the locked row above is the current price).
        for type_id in ids:
            t, seen = types[type_id], seen_prices.get(type_id)
            if seen is None:
                raise PurchaseError("This page is out of date. Please choose your tickets again.")
            if seen != t["price"]:
                raise PurchaseError(f"{t['name']}: the price changed from {format_money(seen)} to "
                                    f"{format_money(t['price'])}. Check the new total and buy again.")

        total = sum(types[type_id]["price"] * n for type_id, n in items.items())
        if total == 0:
            method = "free"
        elif method not in PAYMENT_METHODS:
            raise PurchaseError("Choose a payment method.")

        now = _one(cur, STILL_OPEN.format(marks=marks), ids)
        if not now["upcoming"]:
            raise PurchaseError("This event has already started.")
        if not now["on_sale"]:
            raise PurchaseError("The tickets are not on sale at the moment.")

        cur.execute(INSERT_ORDER, (uid, method))
        order_id = cur.lastrowid
        for type_id in ids:
            for _ in range(items[type_id]):
                _insert_ticket(cur, order_id, type_id)
        return order_id


@bp.route("/buy/<int:event_id>", methods=["GET", "POST"])
@login_required
def buy(event_id):
    uid = session["user_id"]
    if request.method == "POST":
        try:
            items = _read_quantities(request.form)
            after_order = _read_form_marker(request.form)
            order_id = _place_order(uid, event_id, items, request.form.get("payment_method", ""), after_order,
                                    _read_seen_prices(request.form))
        except AlreadyOrdered as exc:
            flash("This order was already placed, so it was not booked again. "
                  "To buy more tickets, open the ticket page of the event again.", "info")
            return redirect(url_for("tickets.order", order_id=exc.args[0]))
        except PurchaseError as exc:
            flash(str(exc), "warning")
        except Error as exc:
            flash(_db_message(exc, "The purchase could not be completed. Please try again."), "danger")
        else:
            flash("Your tickets are booked. Show the codes below at the entrance.", "success")
            return redirect(url_for("tickets.order", order_id=order_id))

    event = query(EVENT_INFO, (event_id,), one=True)
    if event is None or event["status"] == "draft":
        abort(404)
    types = query(EVENT_TYPES, (event_id,))
    mine = query(BUYER_PAGE, (uid, uid, event_id), one=True)
    can_add = max(MAX_TICKETS_PER_EVENT - mine["held"], 0)
    if event["organizer_id"] == uid:
        blocked = "You organize this event, so you cannot buy tickets for it."
    elif event["status"] == "cancelled":
        blocked = "This event was cancelled."
    elif not event["upcoming"]:
        blocked = "This event has already started."
    elif not event["organizer_ok"]:
        blocked = "Tickets are not on sale because the organizer is not active."
    elif not any(t["on_sale"] and t["remaining"] > 0 for t in types):
        blocked = "No tickets are on sale for this event at the moment."
    elif can_add == 0:
        blocked = (f"You already have {mine['held']} tickets for this event, "
                   f"the most one person can have.")
    else:
        blocked = None
    return render_template("tickets/buy.html", event=event, types=types, blocked=blocked,
                           form=request.form, held=mine["held"], after_order=mine["last_order_id"],
                           max_tickets=min(MAX_TICKETS_PER_ORDER, can_add),
                           per_event=MAX_TICKETS_PER_EVENT)


# ---------------------------------------------------------------------------
# FR-16: check-in (organizer)
# ---------------------------------------------------------------------------
def _approved_organizer(uid):
    """NFR-02: only an organizer whose profile is still approved can check tickets in."""
    profile = query("SELECT status FROM organizer_profiles WHERE user_id = %s", (uid,), one=True)
    if profile is None or profile["status"] != "approved":
        abort(403)


def _scan(uid, event_id, raw_code):
    """Check in one code; returns (flash category, message)."""
    code = re.sub(r"[\s-]", "", (raw_code or "")[:64]).upper()
    if not CODE_PATTERN.fullmatch(code):
        return "danger", "That is not a ticket code: 12 characters, letters and the digits 2–9."
    try:
        with _fresh_transaction() as cur:
            if _one(cur, LOCK_OWN_EVENT, (event_id, uid)) is None:
                abort(403)
            ticket = _one(cur, FIND_TICKET, (code, event_id))
            if ticket is not None:
                _one(cur, LOCK_ORDER, (ticket["order_id"],))
            cur.execute(CHECK_IN, (code, event_id, uid))
            admitted = cur.rowcount == 1
            info = _one(cur, SCAN_RESULT, (code, event_id, uid))
    except Error as exc:
        return "danger", _db_message(exc, "The scan could not be saved. Please scan again.")

    if admitted:
        return "success", f"{code}: checked in. {info['full_name']}, {info['ticket_type']}."
    if info is None:
        return "danger", f"{code}: unknown code for this event."
    if info["result"] == "cancelled":
        return "danger", f"{code}: this order was cancelled, the ticket is not valid."
    if info["result"] == "used":
        return "danger", f"{code}: already used at {format_datetime(info['checked_in_at'])}."
    if info["result"] == "not_open":
        return "warning", (f"{code}: check-in is open from {CHECKIN_OPENS_HOURS} hours before the start "
                           "until the end.")
    return "danger", f"{code}: the ticket could not be checked in. Please scan again."


@bp.route("/checkin")
@role_required("organizer")
def checkin_events():
    uid = session["user_id"]
    _approved_organizer(uid)
    page = _page()
    events, has_next = _paged(ORGANIZER_EVENTS, (uid,), page)
    sold_out = query(SOLD_OUT_TYPES, (uid,)) if page == 1 else []
    cancellations = query(CANCELLATIONS, (uid,)) if page == 1 else []
    return render_template("tickets/checkin_events.html", events=events, page=page, has_next=has_next,
                           sold_out=sold_out, cancellations=cancellations,
                           opens_hours=CHECKIN_OPENS_HOURS)


@bp.route("/checkin/<int:event_id>", methods=["GET", "POST"])
@role_required("organizer")
def checkin(event_id):
    uid = session["user_id"]
    _approved_organizer(uid)
    event = query(OWN_EVENT, (event_id, uid), one=True)
    if event is None:
        exists = query("SELECT 1 AS x FROM events WHERE event_id = %s", (event_id,), one=True)
        abort(403 if exists else 404)

    if request.method == "POST":
        category, message = _scan(uid, event_id, request.form.get("code", ""))
        flash(message, category)
        return redirect(url_for("tickets.checkin", event_id=event_id))

    page = _page()
    attendees, has_next = _paged(ATTENDEES, (event_id, uid), page)
    counts = query(ENTRY_COUNTS, (event_id,), one=True)
    return render_template("tickets/checkin.html", event=event, attendees=attendees, counts=counts,
                           page=page, has_next=has_next)
