"""Home page and shared pages."""
from datetime import datetime, timedelta

from flask import Blueprint, render_template, session

from app.db import query
from app.photos import photo_credits, photo_url

bp = Blueprint("main", __name__)

# Events that can be shown to the public: published, by an approved and active organizer.
PUBLIC_EVENTS = """FROM events e
                   JOIN venues v              ON v.venue_id    = e.venue_id
                   JOIN event_categories c    ON c.category_id = e.category_id
                   JOIN organizer_profiles op ON op.user_id    = e.organizer_id AND op.status = 'approved'
                   JOIN users u               ON u.user_id     = op.user_id AND u.is_active = TRUE
                   WHERE e.status = 'published' AND e.start_time >= NOW()"""

# Popular this week: events of the next 7 days with the most tickets sold, as photo cards.
POPULAR = """SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city, c.name AS category,
                    op.organization_name,
                    (SELECT MIN(CASE WHEN tt.sales_end > NOW() THEN tt.price END)
                       FROM ticket_types tt WHERE tt.event_id = e.event_id) AS min_price,
                    (SELECT COALESCE(SUM(tt.sales_start <= NOW() AND tt.sales_end > NOW()), 0)
                       FROM ticket_types tt WHERE tt.event_id = e.event_id) AS open_types,
                    (SELECT COUNT(*) FROM tickets t
                       JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                       JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
                      WHERE tt.event_id = e.event_id) AS sold
             """ + PUBLIC_EVENTS + """ AND e.start_time < NOW() + INTERVAL 7 DAY
             ORDER BY sold DESC, e.start_time, e.event_id
             LIMIT 6"""

# Starting soon: the same columns as the event cards of the events page.
STARTING_SOON = """SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city, c.name AS category,
                          op.organization_name,
                          (SELECT MIN(CASE WHEN tt.sales_end > NOW() THEN tt.price END)
                             FROM ticket_types tt WHERE tt.event_id = e.event_id) AS min_price,
                          (SELECT COALESCE(SUM(tt.sales_start <= NOW() AND tt.sales_end > NOW()), 0)
                             FROM ticket_types tt WHERE tt.event_id = e.event_id) AS open_types
                   """ + PUBLIC_EVENTS + """
                   ORDER BY e.start_time, e.event_id
                   LIMIT 6"""

CATEGORIES = """SELECT c.category_id, c.name, COUNT(x.event_id) AS upcoming
                FROM event_categories c
                LEFT JOIN (SELECT e.event_id, e.category_id """ + PUBLIC_EVENTS + """) x
                       ON x.category_id = c.category_id
                WHERE c.is_active = TRUE
                GROUP BY c.category_id, c.name
                ORDER BY upcoming DESC, c.name"""

CITIES = "SELECT DISTINCT v.city " + PUBLIC_EVENTS + " ORDER BY v.city"

TOTALS = """SELECT COUNT(*) AS events, COUNT(DISTINCT v.city) AS cities,
                   COUNT(DISTINCT e.organizer_id) AS organizers """ + PUBLIC_EVENTS

TOP_ORGANIZERS = """SELECT op.user_id, op.organization_name,
                           (SELECT COUNT(*) FROM follows f WHERE f.organizer_id = op.user_id) AS followers,
                           (SELECT COUNT(*) FROM events e WHERE e.organizer_id = op.user_id
                               AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events
                    FROM organizer_profiles op JOIN users u ON u.user_id = op.user_id
                    WHERE op.status = 'approved' AND u.is_active = TRUE
                    ORDER BY followers DESC, op.organization_name
                    LIMIT 4"""

# The logged-in user's next event with a paid ticket.
NEXT_TICKET = """SELECT o.order_id, e.title, e.start_time, v.name AS venue, v.city, COUNT(*) AS tickets
                 FROM orders o
                 JOIN tickets t       ON t.order_id = o.order_id
                 JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                 JOIN events e        ON e.event_id = tt.event_id
                 JOIN venues v        ON v.venue_id = e.venue_id
                 WHERE o.user_id = %s AND o.status = 'paid' AND e.status = 'published' AND e.end_time > NOW()
                 GROUP BY o.order_id, e.title, e.start_time, v.name, v.city
                 ORDER BY e.start_time, o.order_id
                 LIMIT 1"""


@bp.app_context_processor
def theme_helpers():
    """Photo helpers for every template (see app/photos.py)."""
    return {"photo_url": photo_url, "photo_credits": photo_credits}


def _greeting(now):
    if now.hour < 5 or now.hour >= 18:
        return "Good evening"
    return "Good morning" if now.hour < 12 else "Good afternoon"


def _quick_filters(now):
    """Shortcut links under the search box, in the same format as the events page filters."""
    fmt = "%Y-%m-%dT%H:%M"
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    saturday = (now + timedelta(days=(5 - now.weekday()) % 7)).replace(hour=0, minute=0, second=0, microsecond=0)
    monday = saturday + timedelta(days=2)
    return [("Today", {"from": now.strftime(fmt), "to": tomorrow.strftime(fmt)}),
            ("This weekend", {"from": max(now, saturday).strftime(fmt), "to": monday.strftime(fmt)}),
            ("Next 7 days", {"from": now.strftime(fmt), "to": (now + timedelta(days=7)).strftime(fmt)}),
            ("Free events", {"max_price": "0"})]


@bp.route("/")
def index():
    now = datetime.now()
    picks = query(POPULAR)
    picks_title = "Popular this week"
    if len(picks) < 3:                       # a quiet week: show what starts next instead
        picks, picks_title = query(STARTING_SOON), "Starting soon"
    next_ticket = query(NEXT_TICKET, (session["user_id"],), one=True) if session.get("user_id") else None
    return render_template("index.html",
                           picks=picks,
                           picks_title=picks_title,
                           quick=_quick_filters(now),
                           categories=query(CATEGORIES),
                           cities=[r["city"] for r in query(CITIES)],
                           totals=query(TOTALS, one=True),
                           organizers=query(TOP_ORGANIZERS),
                           next_ticket=next_ticket,
                           now_year=now.year,
                           greeting=_greeting(now))
