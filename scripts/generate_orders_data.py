"""Sample data for orders and tickets (Salih Yiğit Dönmez).

Prints the INSERT statements of my section in sql/data.sql:
40 orders (order_id 1-40) and 80 tickets (ticket_id 1-80), following the README ID plan.

    python scripts/generate_orders_data.py > orders.sql

The random generator has a fixed seed, so the output is always the same and matches
data.sql. The user sign-up dates and the ticket types below are copied from the users
and ticket_types sections of data.sql.

Note: the ticket codes here come from `random` with a seed, so the data can be
reproduced. The application itself will use the `secrets` module, so real codes
cannot be guessed (NFR-08).
"""
import random
import sys
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8")
rnd = random.Random(150230051)

# Same rule as the CHECK on tickets.ticket_code: A-Z and 2-9 without O, I (32 characters)
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 12
LAST_ORDER_TIME = datetime(2026, 11, 29, 22, 0)   # no order after the data was prepared


def to_dt(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M")


# Buyers: user_id -> created_at (users 2 and 11-40 are the active attendees)
USERS = {
    2: "2026-09-03 14:20", 11: "2026-09-28 02:12", 12: "2026-09-29 00:36", 13: "2026-09-30 21:48",
    14: "2026-10-03 02:37", 15: "2026-10-04 23:58", 16: "2026-10-06 03:40", 17: "2026-10-08 09:41",
    18: "2026-10-10 21:55", 19: "2026-10-13 07:03", 20: "2026-10-15 11:06", 21: "2026-10-17 18:10",
    22: "2026-10-19 13:58", 23: "2026-10-21 10:52", 24: "2026-10-23 13:10", 25: "2026-10-25 19:55",
    26: "2026-10-27 20:19", 27: "2026-10-29 11:05", 28: "2026-10-30 15:10", 29: "2026-10-31 14:58",
    30: "2026-11-02 06:10", 31: "2026-11-04 04:28", 32: "2026-11-05 16:21", 33: "2026-11-07 06:55",
    34: "2026-11-09 06:35", 35: "2026-11-10 17:43", 36: "2026-11-11 14:58", 37: "2026-11-12 11:58",
    38: "2026-11-14 14:23", 39: "2026-11-15 15:56", 40: "2026-11-17 18:06",
}
USERS = {uid: to_dt(d) for uid, d in USERS.items()}

# Ticket types we sell: ticket_type_id -> (event_id, sales_start, sales_end, quota).
# Only published events whose sales period comes after the accounts were created.
TICKET_TYPES = {
    19: (10, "2026-09-05 21:00", "2026-10-17 21:00", 60),   # Late Night Laughs, Standard
    20: (10, "2026-09-05 21:00", "2026-10-17 21:00", 25),   # Late Night Laughs, Student
    21: (11, "2026-10-31 20:00", "2026-12-12 20:00", 60),   # Winter Rock Night, Standard
    22: (11, "2026-10-31 20:00", "2026-12-12 20:00", 20),   # Winter Rock Night, Student
    23: (11, "2026-10-31 20:00", "2026-12-12 20:00", 10),   # Winter Rock Night, VIP
    24: (12, "2026-11-07 14:00", "2026-12-19 14:00", 20),   # Watercolor Workshop, Standard
    25: (13, "2026-11-28 10:00", "2027-01-09 10:00", 70),   # Ancient Coins, Standard
    26: (13, "2026-11-28 10:00", "2027-01-09 10:00", 25),   # Ancient Coins, Student
    28: (14, "2026-11-28 17:00", "2027-01-16 17:00", 25),   # Winter Light Festival, Early Bird
}
TICKET_TYPES = {t: (e, to_dt(a), to_dt(b), q) for t, (e, a, b, q) in TICKET_TYPES.items()}

# Events that already took place: event_id -> start_time (only these get check-ins)
PAST_EVENTS = {10: to_dt("2026-10-17 21:00")}

# The order plan: (user_id, [(ticket_type_id, how many), ...], cancelled?)
# order_id is the position in this list (1-40).
PLAN = [
    # Event 10, Late Night Laughs (17 Oct, already over): 10 orders, one cancelled
    (2,  [(19, 2)], False), (11, [(19, 2), (20, 1)], False), (12, [(20, 2)], False),
    (13, [(19, 2)], False), (14, [(19, 1)], False), (15, [(20, 2)], True),
    (16, [(19, 2)], False), (17, [(19, 2), (20, 2)], False), (18, [(19, 1)], False),
    (19, [(20, 1)], False),
    # Event 11, Winter Rock Night (12 Dec): 14 orders, VIP sold out (2 + 4 + 2 + 2 = 10)
    (11, [(21, 2)], False), (20, [(23, 2)], False), (21, [(21, 3)], False),
    (22, [(22, 2)], False), (23, [(23, 4)], False), (24, [(21, 2), (22, 1)], True),
    (25, [(21, 1)], False), (26, [(23, 2)], False), (27, [(22, 2)], False),
    (28, [(21, 3)], False), (29, [(23, 2)], False), (30, [(21, 2)], True),
    (31, [(22, 1)], False), (2,  [(21, 1)], False),
    # Event 12, Watercolor Painting Workshop (19 Dec): 7 orders
    (32, [(24, 2)], False), (33, [(24, 1)], False), (34, [(24, 2)], False),
    (35, [(24, 1)], True), (36, [(24, 2)], False), (12, [(24, 2)], False),
    (37, [(24, 1)], False),
    # Event 13, Ancient Coins Exhibition (9 Jan): 5 orders
    (38, [(25, 2), (26, 1)], False), (39, [(26, 2)], False), (40, [(25, 3)], False),
    (13, [(25, 1)], True), (14, [(26, 2)], False),
    # Event 14, Winter Light Festival, Early Bird (23 Jan): 4 orders
    (16, [(28, 2)], False), (17, [(28, 1)], False), (18, [(28, 3)], False),
    (19, [(28, 2)], False),
]

# Most people pay by credit card
PAYMENT_METHODS = ["credit_card"] * 6 + ["debit_card"] * 3 + ["bank_transfer"]
CHECK_IN_RATE = 0.85   # share of people who actually came to a past event


def random_time(earliest, latest):
    """A random minute between the two times."""
    minutes = int((latest - earliest).total_seconds() // 60)
    return earliest + timedelta(minutes=rnd.randint(0, minutes))


def new_code(used):
    """A 12-character code that was not used before."""
    while True:
        code = "".join(rnd.choice(ALPHABET) for _ in range(CODE_LENGTH))
        if code not in used:
            used.add(code)
            return code


orders, tickets, used_codes, sold = [], [], set(), {}

for order_id, (user_id, items, cancelled) in enumerate(PLAN, start=1):
    # The order must be after the user signed up and inside the sales period of its types.
    earliest = max(USERS[user_id], *(TICKET_TYPES[t][1] for t, _ in items)) + timedelta(hours=2)
    latest = min(LAST_ORDER_TIME, *(TICKET_TYPES[t][2] for t, _ in items)) - timedelta(hours=3)
    assert earliest < latest, f"order {order_id}: no valid time"

    # Cancelled orders get some room so they can be cancelled before the sales period ends.
    created_at = random_time(earliest, latest - timedelta(hours=3) if cancelled else latest)
    cancelled_at = None
    if cancelled:
        cancelled_at = random_time(created_at + timedelta(hours=1),
                                   min(latest, created_at + timedelta(days=4)))
    orders.append((order_id, user_id, rnd.choice(PAYMENT_METHODS), cancelled, created_at, cancelled_at))

    for ticket_type_id, count in items:
        sold[ticket_type_id] = sold.get(ticket_type_id, 0) + count
        for _ in range(count):
            code = new_code(used_codes)
            event_id = TICKET_TYPES[ticket_type_id][0]
            checked_in_at = None
            # Past event and order not cancelled: most tickets were scanned at the door
            if event_id in PAST_EVENTS and not cancelled and rnd.random() < CHECK_IN_RATE:
                checked_in_at = PAST_EVENTS[event_id] - timedelta(minutes=rnd.randint(5, 55))
            tickets.append((order_id, ticket_type_id, code, checked_in_at))

# No ticket type may be sold over its quota
for ticket_type_id, count in sold.items():
    assert count <= TICKET_TYPES[ticket_type_id][3], f"type {ticket_type_id} over quota"


def sql_time(value):
    return "NULL" if value is None else value.strftime("'%Y-%m-%d %H:%M:00'")


order_rows = [f"({o}, {u}, '{m}', '{'cancelled' if c else 'paid'}', {sql_time(cr)}, {sql_time(ca)})"
              for o, u, m, c, cr, ca in orders]
ticket_rows = [f"({i}, {o}, {t}, '{code}', {sql_time(ch)})"
               for i, (o, t, code, ch) in enumerate(tickets, start=1)]

print("INSERT INTO orders (order_id, user_id, payment_method, status, created_at, cancelled_at) VALUES")
print(",\n".join(order_rows) + ";")
print()
print("INSERT INTO tickets (ticket_id, order_id, ticket_type_id, ticket_code, checked_in_at) VALUES")
print(",\n".join(ticket_rows) + ";")

print(f"-- {len(orders)} orders, {len(tickets)} tickets, sold per type: {dict(sorted(sold.items()))}",
      file=sys.stderr)
