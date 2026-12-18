"""Draw the conceptual ER diagram of the events module (Chen notation) and save it as PNG.

Run from the project root:  python docs/milestone2/make_events_chen.py
Needs matplotlib. Output: docs/milestone2/events_chen_er.png
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, Polygon, Rectangle

OUT = Path(__file__).with_name("events_chen_er.png")
OTHER = "#e6e6e6"           # entities of other modules
FONT = 10

fig, ax = plt.subplots(figsize=(20, 12.5))
ax.set_xlim(0, 20)
ax.set_ylim(-0.6, 12)
ax.set_aspect("equal")
ax.axis("off")
renderer = fig.canvas.get_renderer()


def line(a, b, double=False):
    """Connector between two shape centres; drawn below the shapes, which hide the ends."""
    if not double:
        ax.plot([a[0], b[0]], [a[1], b[1]], color="black", lw=1.2, zorder=1)
        return
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = (dx * dx + dy * dy) ** 0.5
    ox, oy = -dy / length * 0.06, dx / length * 0.06
    for s in (1, -1):
        ax.plot([a[0] + s * ox, b[0] + s * ox], [a[1] + s * oy, b[1] + s * oy], color="black", lw=1.2, zorder=1)


def label(x, y, text, size=FONT, weight="normal", underline=False, dashed_under=False):
    t = ax.text(x, y, text, ha="center", va="center", fontsize=size, fontweight=weight, zorder=4)
    if underline:
        box = t.get_window_extent(renderer).transformed(ax.transData.inverted())
        ax.plot([box.x0, box.x1], [box.y0 - 0.02, box.y0 - 0.02], color="black", lw=1, zorder=4,
                linestyle="--" if dashed_under else "-")


def entity(x, y, name, other=False, w=2.6, h=0.9):
    ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, facecolor=OTHER if other else "white",
                           edgecolor="black", lw=1.6, zorder=2))
    label(x, y, name, size=FONT + 1, weight="bold")
    return (x, y)


def relation(x, y, name, w=2.3, h=1.1):
    ax.add_patch(Polygon([(x - w / 2, y), (x, y + h / 2), (x + w / 2, y), (x, y - h / 2)],
                         facecolor="white", edgecolor="black", lw=1.4, zorder=2))
    label(x, y, name, size=FONT, weight="bold")
    return (x, y)


def attribute(x, y, name, key=False, derived=False, w=None, h=0.62):
    w = w or max(1.5, 0.13 * len(name) + 0.6)
    ax.add_patch(Ellipse((x, y), w, h, facecolor="white", edgecolor="black", lw=1.1, zorder=2,
                         linestyle="--" if derived else "-"))
    label(x, y, name, underline=key)
    return (x, y)


def card(a, b, text, t=0.22):
    """Cardinality label on the connector a-b, at fraction t from a."""
    x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
    ax.text(x + 0.14, y + 0.14, text, fontsize=FONT + 2, fontweight="bold", zorder=5)


def attach(owner, *attrs):
    for a in attrs:
        line(owner, a)


# --- entities -----------------------------------------------------------------------
event = entity(7.0, 6.0, "EVENT")
ttype = entity(14.0, 6.0, "TICKET TYPE")
organizer = entity(7.0, 10.9, "ORGANIZER PROFILE", other=True, w=3.4)
venue = entity(1.6, 6.0, "VENUE", other=True, w=2.2)
category = entity(7.0, 1.0, "EVENT CATEGORY", other=True, w=3.0)
ticket = entity(14.0, 0.9, "TICKET", other=True, w=2.2)

# --- relationships (participation: double line = total) -----------------------------
organizes = relation(7.0, 8.6, "ORGANIZES")
hosts = relation(4.0, 6.0, "HOSTS", w=1.9)
classifies = relation(7.0, 3.35, "CLASSIFIES")
offers = relation(10.5, 6.0, "OFFERS", w=1.9)
issued = relation(14.0, 3.3, "ISSUED AS", w=2.1)

line(organizer, organizes); line(organizes, event, double=True)
line(venue, hosts); line(hosts, event, double=True)
line(category, classifies); line(classifies, event, double=True)
line(event, offers); line(offers, ttype, double=True)
line(ttype, issued); line(issued, ticket, double=True)

card(organizes, organizer, "1", 0.45); card(organizes, event, "N", 0.45)
card(hosts, venue, "1", 0.45); card(hosts, event, "N", 0.45)
card(classifies, category, "1", 0.5); card(classifies, event, "N", 0.45)
card(offers, event, "1", 0.5); card(offers, ttype, "N", 0.45)
card(issued, ttype, "1", 0.5); card(issued, ticket, "N", 0.45)

# --- key attributes of the other modules' entities ----------------------------------
attach(organizer, attribute(10.6, 11.2, "user_id", key=True))
attach(venue, attribute(1.6, 8.1, "venue_id", key=True))
attach(category, attribute(3.7, 0.9, "category_id", key=True))
attach(ticket, attribute(16.9, 0.7, "ticket_id", key=True))

# --- EVENT attributes ---------------------------------------------------------------
attach(event,
       attribute(4.3, 8.4, "event_id", key=True),
       attribute(2.9, 7.45, "title"),
       attribute(9.5, 8.4, "status"),
       attribute(10.7, 7.35, "created_at"),
       attribute(3.0, 4.6, "description"),
       attribute(4.3, 3.6, "cancelled_at"))
schedule = attribute(9.6, 4.25, "schedule")
line(event, schedule)
attach(schedule, attribute(8.7, 2.35, "start_time"), attribute(10.9, 2.75, "end_time"))

# --- TICKET TYPE attributes ---------------------------------------------------------
attach(ttype,
       attribute(12.2, 8.4, "ticket_type_id", key=True),
       attribute(14.6, 8.9, "name"),
       attribute(16.6, 8.4, "price"),
       attribute(17.9, 7.1, "quota"),
       attribute(11.9, 4.35, "remaining_seats", derived=True))
sales = attribute(17.4, 4.6, "sales_period")
line(ttype, sales)
attach(sales, attribute(18.7, 3.25, "sales_start"), attribute(16.5, 3.0, "sales_end"))

# --- legend -------------------------------------------------------------------------
ax.text(0.2, -0.35,
        "Chen notation. Rectangle = entity (grey: owned by another module, only its key shown); "
        "diamond = relationship; ellipse = attribute; underlined = key; dashed ellipse = derived attribute "
        "(remaining_seats = quota - tickets in paid orders);\nan ellipse with its own ellipses = composite attribute; "
        "double line = total participation, single line = partial; 1 / N = cardinality. "
        "Ticket type names are unique within an event (UNIQUE event_id, name).",
        fontsize=FONT - 0.5, va="center", ha="left")

fig.savefig(OUT, dpi=170, bbox_inches="tight", facecolor="white")
print(f"saved {OUT}")
