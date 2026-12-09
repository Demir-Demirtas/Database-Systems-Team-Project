"""Build the team ER diagram (crow's foot, course style) as Graphviz DOT and render it to PNG."""
import subprocess
import sys

# entity -> list of (attribute, type, key marker)
ENTITIES = {
    "User": [("user_id", "INT", "PK"), ("email", "VARCHAR(255)", "UK"), ("password_hash", "VARCHAR(255)", ""),
             ("full_name", "VARCHAR(100)", ""), ("role", "VARCHAR(20)", ""), ("is_active", "BOOLEAN", ""),
             ("created_at", "DATETIME", ""), ("deleted_at", "DATETIME", "")],
    "Organizer Profile": [("user_id", "INT", "PK, FK"), ("organization_name", "VARCHAR(100)", "UK"),
                          ("description", "TEXT", ""), ("website", "VARCHAR(255)", ""),
                          ("contact_phone", "VARCHAR(20)", ""), ("status", "VARCHAR(20)", ""),
                          ("approved_at", "DATETIME", ""), ("revoked_at", "DATETIME", "")],
    "Organizer Application": [("user_id", "INT", "PK, FK"), ("application_no", "INT", "PK (partial key)"),
                              ("organization_name", "VARCHAR(100)", ""), ("description", "TEXT", ""),
                              ("website", "VARCHAR(255)", ""), ("contact_phone", "VARCHAR(20)", ""),
                              ("status", "VARCHAR(20)", ""), ("applied_at", "DATETIME", ""),
                              ("reviewed_at", "DATETIME", ""), ("reviewed_by", "INT", "FK")],
    "Venue": [("venue_id", "INT", "PK"), ("name", "VARCHAR(150)", ""), ("address", "VARCHAR(255)", ""),
              ("city", "VARCHAR(100)", ""), ("created_by", "INT", "FK"),
              ("is_active", "BOOLEAN", "")],
    "Venue Capacity": [("venue_id", "INT", "PK, FK"), ("valid_from", "DATETIME", "PK (partial key)"),
                       ("capacity", "INT", "")],
    "Event Category": [("category_id", "INT", "PK"), ("name", "VARCHAR(100)", "UK"), ("description", "TEXT", ""),
                       ("is_active", "BOOLEAN", "")],
    "Event": [("event_id", "INT", "PK"), ("organizer_id", "INT", "FK"), ("venue_id", "INT", "FK"),
              ("category_id", "INT", "FK"), ("title", "VARCHAR(150)", ""), ("description", "TEXT", ""),
              ("start_time", "DATETIME", ""), ("end_time", "DATETIME", ""), ("status", "VARCHAR(20)", ""),
              ("created_at", "DATETIME", ""), ("cancelled_at", "DATETIME", "")],
    "Ticket Type": [("ticket_type_id", "INT", "PK"), ("event_id", "INT", "FK"), ("name", "VARCHAR(50)", ""),
                    ("price", "DECIMAL(10,2)", ""), ("quota", "INT", ""), ("sales_start", "DATETIME", ""),
                    ("sales_end", "DATETIME", "")],
    "Order": [("order_id", "INT", "PK"), ("user_id", "INT", "FK"), ("payment_method", "VARCHAR(20)", ""),
              ("status", "VARCHAR(20)", ""), ("created_at", "DATETIME", ""), ("cancelled_at", "DATETIME", "")],
    "Follow": [("user_id", "INT", "PK, FK"), ("organizer_id", "INT", "PK, FK"), ("created_at", "DATETIME", "")],
    "Favorite": [("user_id", "INT", "PK, FK"), ("event_id", "INT", "PK, FK"), ("created_at", "DATETIME", "")],
    "Ticket": [("ticket_id", "INT", "PK"), ("order_id", "INT", "FK"), ("ticket_type_id", "INT", "FK"),
               ("ticket_code", "CHAR(12)", "UK"), ("checked_in_at", "DATETIME", "")],
}

# crow's foot end markers (Graphviz arrow names are read from the entity outwards)
ONE = "teetee"          # exactly one       ||
ZERO_ONE = "teeodot"    # zero or one       o|
MANY = "crowtee"        # one or many       |<
ZERO_MANY = "crowodot"  # zero or many      o<

# (from, to, label, end at 'from', end at 'to')
RELS = [
    ("User", "Organizer Profile", "has (1:1)", ONE, ZERO_ONE),
    ("User", "Organizer Application", "submits (1:N)\nidentifying", ONE, ZERO_MANY),
    ("User", "Organizer Application", "reviews (1:N)", ZERO_ONE, ZERO_MANY),
    ("User", "Follow", "follows (1:N)", ONE, ZERO_MANY),
    ("Organizer Profile", "Follow", "is followed in (1:N)", ONE, ZERO_MANY),
    ("User", "Venue", "creates (1:N)", ONE, ZERO_MANY),
    ("Organizer Profile", "Event", "organizes (1:N)", ONE, ZERO_MANY),
    ("Venue", "Event", "hosts (1:N)", ONE, ZERO_MANY),
    ("Venue", "Venue Capacity", "has (1:N)\nidentifying", ONE, MANY),
    ("Event Category", "Event", "classifies (1:N)", ONE, ZERO_MANY),
    ("User", "Favorite", "saves (1:N)", ONE, ZERO_MANY),
    ("Favorite", "Event", "is saved in (1:N)", ZERO_MANY, ONE),   # drawn right-to-left so Favorite sits left of Event
    ("Event", "Ticket Type", "offers (1:N)", ONE, ZERO_MANY),
    ("User", "Order", "places (1:N)", ONE, ZERO_MANY),
    ("Order", "Ticket", "contains (1:N)", ONE, MANY),
    ("Ticket Type", "Ticket", "is issued as (1:N)", ONE, ZERO_MANY),
]


# fixed attachment sides so that no line seems to point at a single attribute row
PORTS = {
    ("Organizer Profile", "Event", "organizes"): ', headport="hl:n"',
    ("Venue", "Event", "hosts"): ', headport="hc:n"',
    ("Event Category", "Event", "classifies"): ', headport="hr:n"',
}


def node_id(name):
    return name.replace(" ", "_")


WEAK = {"Organizer Application", "Venue Capacity"}


def html_table(name, attrs):
    if name in WEAK:   # weak entity: double border, partial key underlined with a dashed look (text marker)
        inner = _table(name, attrs, partial=True)[1:-1]
        return f'<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3"><TR><TD>{inner}</TD></TR></TABLE>>'
    return _table(name, attrs)


def _table(name, attrs, partial=False):
    rows = "".join(
        f'<TR><TD ALIGN="LEFT">{_key(a, k)}</TD>'
        f'<TD ALIGN="LEFT">{"<B>" + k + "</B>" if k else " "}</TD></TR>'
        for a, t, k in attrs)
    return (f'<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3" BGCOLOR="white">'
            f'<TR><TD COLSPAN="2" BGCOLOR="#C8C8C8" CELLPADDING="0"><TABLE BORDER="0" CELLSPACING="0" CELLPADDING="3"><TR>'
            f'<TD PORT="hl" WIDTH="30"> </TD><TD PORT="hc"><B>{name}</B></TD><TD PORT="hr" WIDTH="30"> </TD>'
            f'</TR></TABLE></TD></TR>{rows}</TABLE>>')


def _key(a, k):
    if "partial" in k:
        return "<I>" + a + "</I>"       # partial key: italic (dashed underline is not possible in Graphviz)
    return "<U>" + a + "</U>" if "PK" in k else a


def build():
    out = ['digraph ER {',
           '  graph [rankdir=TB, splines=spline, nodesep=0.3, newrank=true, ranksep=0.6, fontname="Helvetica", pad=0.2, dpi=220];',
           '  node [shape=plain, fontname="Helvetica", fontsize=17];',
           '  edge [dir=both, fontname="Helvetica", fontsize=15, arrowsize=1.3, penwidth=1.1];']
    for name, attrs in ENTITIES.items():
        out.append(f'  {node_id(name)} [label={html_table(name, attrs)}];')
    # layout hints: three tiers
    out.append('  { rank=same; Organizer_Application; Organizer_Profile; Follow; Venue; Venue_Capacity; Event_Category; }')
    out.append('  Organizer_Profile -> Follow -> Organizer_Application -> Venue -> Venue_Capacity -> Event_Category [style=invis, dir=none, weight=10];')
    out.append('  { rank=same; Favorite; Event; Order; }')
    out.append('  Favorite -> Event -> Order [style=invis, dir=none, weight=10];')
    out.append('  { rank=same; Ticket_Type; Ticket; }')
    for a, b, label, end_a, end_b in RELS:
        lab = label.replace("\n", "\\n")
        ports = PORTS.get((a, b, label.split(" (")[0]), "")
        out.append(f'  {node_id(a)} -> {node_id(b)} [arrowtail={end_a}, arrowhead={end_b}, label="{lab}"{ports}];')
    out.append('}')
    return "\n".join(out)


if __name__ == "__main__":
    dot = build()
    with open("er.dot", "w") as f:
        f.write(dot)
    subprocess.run(["dot", "-Tpng", "er.dot", "-o", sys.argv[1] if len(sys.argv) > 1 else "er_diagram.png"], check=True)
