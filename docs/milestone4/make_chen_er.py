"""Draw the conceptual ER diagram of the whole system (Chen / EER notation) and save it as PNG.

Run from the project root:  python docs/milestone4/make_chen_er.py
Needs matplotlib. Output: docs/milestone4/chen_er_diagram.png

The style follows docs/milestone2/make_events_chen.py. Follow and Favorite are drawn as weak
entities with two identifying 1:N relationships (no M:N relationship, as asked in the TA
feedback), which is also how they are implemented (composite primary key of two foreign keys).
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, Polygon, Rectangle

OUT = Path(__file__).with_name("chen_er_diagram.png")
FONT = 10
GAP = 0.13                      # distance between the two lines of weak shapes / double lines

fig, ax = plt.subplots(figsize=(26, 17))
ax.set_xlim(0, 52)
ax.set_ylim(-1.6, 32.4)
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
    ox, oy = -dy / length * 0.07, dx / length * 0.07
    for s in (1, -1):
        ax.plot([a[0] + s * ox, b[0] + s * ox], [a[1] + s * oy, b[1] + s * oy], color="black", lw=1.2, zorder=1)


def label(x, y, text, size=FONT, weight="normal", underline=False, dashed_under=False):
    t = ax.text(x, y, text, ha="center", va="center", fontsize=size, fontweight=weight, zorder=4)
    if underline or dashed_under:
        box = t.get_window_extent(renderer).transformed(ax.transData.inverted())
        ax.plot([box.x0, box.x1], [box.y0 - 0.03, box.y0 - 0.03], color="black", lw=1, zorder=4,
                linestyle=(0, (3, 2)) if dashed_under else "-")


def text_width(text, size, weight="normal"):
    t = ax.text(0, 0, text, fontsize=size, fontweight=weight)
    box = t.get_window_extent(renderer).transformed(ax.transData.inverted())
    t.remove()
    return box.x1 - box.x0


def entity(x, y, name, weak=False, w=3.0, h=1.0):
    w = max(w, text_width(name, FONT + 1, "bold") + 0.7)
    ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, facecolor="white", edgecolor="black", lw=1.6, zorder=2))
    if weak:
        ax.add_patch(Rectangle((x - w / 2 + GAP, y - h / 2 + GAP), w - 2 * GAP, h - 2 * GAP,
                               facecolor="none", edgecolor="black", lw=1.2, zorder=3))
    label(x, y, name, size=FONT + 1, weight="bold")
    return (x, y)


def relation(x, y, name, identifying=False, w=2.6, h=1.25):
    w = max(w, text_width(name, FONT - 0.5, "bold") * 1.75 + 0.5)
    pts = [(x - w / 2, y), (x, y + h / 2), (x + w / 2, y), (x, y - h / 2)]
    ax.add_patch(Polygon(pts, facecolor="white", edgecolor="black", lw=1.4, zorder=2))
    if identifying:
        k = 0.26
        inner = [(x - w / 2 + k, y), (x, y + h / 2 - k * h / w), (x + w / 2 - k, y), (x, y - h / 2 + k * h / w)]
        ax.add_patch(Polygon(inner, facecolor="none", edgecolor="black", lw=1.1, zorder=3))
    label(x, y, name, size=FONT - 0.5, weight="bold")
    return (x, y)


def isa(x, y, size=1.0):
    # the apex points to the superclass (USER, below)
    pts = [(x, y - size * 0.62), (x - size * 0.72, y + size * 0.5), (x + size * 0.72, y + size * 0.5)]
    ax.add_patch(Polygon(pts, facecolor="white", edgecolor="black", lw=1.4, zorder=2))
    label(x, y + 0.1, "ISA", size=FONT - 0.5, weight="bold")
    return (x, y)


def attribute(x, y, name, key=False, partial=False, derived=False, w=None, h=0.66):
    w = w or max(1.5, text_width(name, FONT) * 1.18 + 0.45)
    ax.add_patch(Ellipse((x, y), w, h, facecolor="white", edgecolor="black", lw=1.1, zorder=2,
                         linestyle="--" if derived else "-"))
    label(x, y, name, underline=key, dashed_under=partial)
    return (x, y)


def card(a, b, text, t=0.3, dx=0.16, dy=0.16):
    """Cardinality label on the connector a-b, at fraction t from a."""
    x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
    ax.text(x + dx, y + dy, text, fontsize=FONT + 2, fontweight="bold", zorder=5)


def attach(owner, *attrs):
    for a in attrs:
        line(owner, a)


# ================================================================ entities
user = entity(9.0, 15.0, "USER", w=2.4)
app = entity(7.5, 27.0, "ORGANIZER APPLICATION", weak=True, w=4.6)
orgp = entity(23.0, 27.0, "ORGANIZER PROFILE", w=3.8)
follow = entity(25.0, 20.0, "FOLLOW", weak=True, w=2.4)
favorite = entity(22.0, 12.0, "FAVORITE", weak=True, w=2.7)
event = entity(33.5, 15.0, "EVENT", w=2.4)
category = entity(44.0, 27.0, "EVENT CATEGORY", w=3.6)
ttype = entity(45.0, 15.0, "TICKET TYPE", w=3.2)
venue = entity(33.5, 6.5, "VENUE", w=2.4)
vcap = entity(41.5, 6.5, "VENUE CAPACITY", weak=True, w=3.6)
order = entity(14.5, 3.0, "ORDER", w=2.4)
ticket = entity(45.0, 1.0, "TICKET", w=2.4)

# ================================================================ relationships
submits = relation(3.8, 21.0, "SUBMITS", identifying=True)
reviews = relation(9.8, 21.0, "REVIEWS")
spec = isa(14.5, 20.3)
gives = relation(17.0, 17.2, "GIVES", identifying=True, w=2.3)
receives = relation(24.5, 23.6, "RECEIVES", identifying=True)
saves = relation(15.5, 12.6, "SAVES", identifying=True, w=2.3)
marks = relation(28.2, 13.0, "MARKS", identifying=True, w=2.3)
organizes = relation(30.5, 25.0, "ORGANIZES", w=2.9)
classifies = relation(39.5, 21.5, "CLASSIFIES", w=2.9)
offers = relation(39.5, 15.0, "OFFERS", w=2.4)
hosts = relation(33.5, 10.6, "HOSTS", w=2.3)
has_cap = relation(37.5, 6.5, "HAS", identifying=True, w=2.0)
creates = relation(21.5, 7.2, "CREATES", w=2.6)
places = relation(10.5, 8.0, "PLACES", w=2.4)
contains = relation(30.0, 1.0, "CONTAINS", w=2.8)
issued = relation(45.0, 8.0, "ISSUED AS", w=2.6)

# participation: double line = total participation of that entity
line(user, submits); line(submits, app, double=True)
line(user, reviews); line(reviews, app)
line(user, spec); line(spec, orgp)
line(user, gives); line(gives, follow, double=True)
line(orgp, receives); line(receives, follow, double=True)
line(user, saves); line(saves, favorite, double=True)
line(event, marks); line(marks, favorite, double=True)
line(orgp, organizes); line(organizes, event, double=True)
line(category, classifies); line(classifies, event, double=True)
line(event, offers); line(offers, ttype, double=True)
line(venue, hosts); line(hosts, event, double=True)
line(venue, has_cap, double=True); line(has_cap, vcap, double=True)
line(user, creates); line(creates, venue, double=True)
line(user, places); line(places, order, double=True)
line(order, contains, double=True); line(contains, ticket, double=True)
line(ttype, issued); line(issued, ticket, double=True)

card(submits, user, "1", 0.45, dx=-0.45); card(submits, app, "N", 0.45, dx=-0.5)
card(reviews, user, "1", 0.45); card(reviews, app, "N", 0.45)
card(gives, user, "1", 0.5, dy=0.2); card(gives, follow, "N", 0.45, dy=-0.55)
card(receives, orgp, "1", 0.45); card(receives, follow, "N", 0.45)
card(saves, user, "1", 0.5, dy=-0.6); card(saves, favorite, "N", 0.45, dy=-0.6)
card(marks, event, "1", 0.45, dy=-0.62); card(marks, favorite, "N", 0.45, dy=-0.62)
card(organizes, orgp, "1", 0.45); card(organizes, event, "N", 0.35)
card(classifies, category, "1", 0.4); card(classifies, event, "N", 0.3, dx=0.35, dy=-0.1)
card(offers, event, "1", 0.45); card(offers, ttype, "N", 0.45)
card(hosts, venue, "1", 0.45); card(hosts, event, "N", 0.45)
card(has_cap, venue, "1", 0.5, dy=0.25); card(has_cap, vcap, "N", 0.25, dy=0.25)
card(creates, user, "1", 0.3); card(creates, venue, "N", 0.4)
card(places, user, "1", 0.45); card(places, order, "N", 0.45)
card(contains, order, "1", 0.45); card(contains, ticket, "N", 0.45)
card(issued, ttype, "1", 0.45); card(issued, ticket, "N", 0.45)
ax.text(spec[0] + 1.1, spec[1] - 0.15, "partial", fontsize=FONT - 1, style="italic", zorder=5)

# ================================================================ attributes
attach(user,
       attribute(3.0, 18.4, "user_id", key=True),
       attribute(2.6, 17.1, "email"),
       attribute(2.4, 15.8, "password_hash"),
       attribute(2.4, 14.5, "full_name"),
       attribute(2.6, 13.2, "role"),
       attribute(2.8, 11.9, "is_active"),
       attribute(3.6, 10.6, "created_at"),
       attribute(6.6, 10.4, "deleted_at"))

attach(app,
       attribute(2.3, 29.6, "application_no", partial=True),
       attribute(4.3, 31.2, "organization_name"),
       attribute(8.4, 31.6, "description"),
       attribute(12.0, 31.2, "website"),
       attribute(13.2, 30.2, "contact_phone"),
       attribute(1.6, 25.0, "status"),
       attribute(1.6, 26.3, "applied_at"))
attach(reviews, attribute(13.2, 23.5, "reviewed_at"))

attach(orgp,
       attribute(19.0, 31.0, "organization_name"),
       attribute(23.0, 31.7, "description"),
       attribute(26.6, 31.4, "website"),
       attribute(29.8, 30.4, "contact_phone"),
       attribute(30.6, 28.6, "status"),
       attribute(17.4, 28.9, "approved_at"),
       attribute(17.6, 27.2, "revoked_at"))

attach(follow, attribute(28.6, 20.0, "created_at"))
attach(favorite, attribute(22.0, 9.6, "created_at"))

attach(event,
       attribute(29.6, 17.4, "event_id", key=True),
       attribute(30.2, 18.9, "title"),
       attribute(35.0, 19.7, "status"),
       attribute(29.2, 16.0, "description"),
       attribute(37.3, 13.4, "created_at"),
       attribute(30.0, 11.2, "cancelled_at"))
schedule = attribute(37.4, 11.6, "schedule")
line(event, schedule)
attach(schedule, attribute(36.4, 10.0, "start_time"), attribute(40.2, 11.2, "end_time"))

attach(category,
       attribute(39.6, 30.4, "category_id", key=True),
       attribute(43.2, 31.2, "name"),
       attribute(47.6, 30.6, "description"),
       attribute(49.2, 28.8, "is_active"))

attach(ttype,
       attribute(42.2, 18.6, "ticket_type_id", key=True),
       attribute(45.6, 19.3, "name"),
       attribute(48.7, 18.6, "price"),
       attribute(50.0, 16.8, "quota"),
       attribute(49.6, 13.4, "remaining_seats", derived=True))
sales = attribute(49.0, 11.6, "sales_period")
line(ttype, sales)
attach(sales, attribute(47.6, 9.9, "sales_start"), attribute(50.4, 9.9, "sales_end"))

attach(venue,
       attribute(31.0, 8.7, "venue_id", key=True),
       attribute(35.8, 8.7, "name"),
       attribute(30.8, 4.9, "is_active"))
location = attribute(35.6, 4.2, "location")
line(venue, location)
attach(location, attribute(33.6, 2.9, "address"), attribute(37.6, 2.9, "city"))

attach(vcap,
       attribute(39.5, 9.0, "valid_from", partial=True),
       attribute(42.9, 9.0, "capacity"))

attach(order,
       attribute(8.4, 4.9, "order_id", key=True),
       attribute(8.0, 3.5, "payment_method"),
       attribute(8.4, 2.1, "status"),
       attribute(10.5, 0.4, "created_at"),
       attribute(15.0, 0.0, "cancelled_at"),
       attribute(19.8, 4.6, "total_amount", derived=True))

attach(ticket,
       attribute(49.0, 3.2, "ticket_id", key=True),
       attribute(49.6, 1.4, "ticket_code"),
       attribute(48.4, -0.6, "checked_in_at"))

# ================================================================ legend
ax.text(0.2, -1.25,
        "Chen/EER notation. Rectangle = entity; double rectangle = weak entity; diamond = relationship; double diamond = identifying "
        "relationship; ellipse = attribute; underlined = key; dashed underline = partial key of a weak entity;\n"
        "dashed ellipse = derived attribute (remaining_seats = quota - tickets in paid orders; total_amount = sum of the ticket prices "
        "of the order); an ellipse with its own ellipses = composite attribute; ISA triangle = specialization (ORGANIZER PROFILE is a "
        "subclass of USER, partial);\n"
        "double line = total participation, single line = partial; 1 / N = cardinality. Candidate keys besides the identifier: "
        "USER.email, ORGANIZER PROFILE.organization_name, EVENT CATEGORY.name, TICKET.ticket_code, (EVENT, TICKET TYPE.name). "
        "The final design has no multivalued attribute.",
        fontsize=FONT - 0.5, va="center", ha="left", linespacing=1.5)

fig.savefig(OUT, dpi=150, bbox_inches="tight", facecolor="white")
print(f"saved {OUT}")
