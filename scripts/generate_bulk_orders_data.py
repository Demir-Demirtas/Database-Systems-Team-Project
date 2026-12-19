"""Generate a large, consistent set of orders and tickets (owner: Salih Yiğit Dönmez).

Writes sql/generated_orders_data.sql: plain INSERT ... VALUES statements, deterministic (fixed seed).
It is the volume planned in Milestone 2 for the performance checks (NFR-05): about 35,000 orders and
100,000 tickets. It is optional demo data, loaded only into a demo database, after the other files
(it reads the users, events and ticket types they add):

    mysql -u root -p < sql/schema.sql
    mysql -u root -p data_menders < sql/data.sql
    mysql -u root -p data_menders < sql/generated_users_data.sql
    mysql -u root -p data_menders < sql/generated_venues_data.sql
    mysql -u root -p data_menders < sql/generated_events_data.sql
    mysql -u root -p data_menders < sql/generated_orders_data.sql
(In PowerShell: mysql -u root -p data_menders -e "source sql/generated_orders_data.sql")

ID plan: orders 41 and up, tickets 81 and up (1-40 and 1-80 are in sql/data.sql). Only the generated
events (31 and up) are used, so the small sample data of sql/data.sql stays as it is.

Rules kept for every row (the same ones the schema and the application enforce):
- the buyer is one of the generated users (41 and up): an active, not deleted attendee or organizer,
  and not the organizer of the event
- one order = one published event, 1 to 4 tickets of one or two of its ticket types
- created_at is after the buyer and the event were created, inside the sales period of every type
  in the order, before the event starts and not after GENERATED_AT (nothing is in the future)
- tickets in paid orders never exceed a type's quota; one person holds at most 10 paid tickets
  for an event; 'free' is the payment method exactly when the order total is 0
- about 7 % of the orders are cancelled, with cancelled_at after created_at and before the event
  starts (and not after GENERATED_AT); their tickets are never checked in
- about 85 % of the paid tickets of events that already took place are checked in, inside the
  check-in window (from 3 hours before the start until the end) and after the purchase
- ticket codes are unique, 12 characters of the schema's alphabet, and differ from data.sql's
No database connection or password is needed.

Note: the codes come from `random` with a seed, so the file can be reproduced; the application
itself uses `secrets`, so real codes cannot be guessed (NFR-08).

Usage:  python scripts/generate_bulk_orders_data.py [--orders 35000] [--output sql/generated_orders_data.sql]
"""
import argparse
import random
import re
from datetime import datetime, timedelta
from pathlib import Path

SEED = 150230051
ROOT = Path(__file__).resolve().parents[1]
FIRST_ORDER_ID = 41                                  # 1-40 are in sql/data.sql
FIRST_TICKET_ID = 81                                 # 1-80 are in sql/data.sql
FIRST_EVENT_ID = 31                                  # only the generated events are used
GENERATED_AT = datetime(2026, 12, 9, 18, 0)          # the same cut-off as the other generated files
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"        # schema CHECK: A-Z and 2-9 without O, I, 0, 1
CODE_LENGTH = 12
TICKETS_PER_ORDER = {1: 15, 2: 20, 3: 30, 4: 35}     # weights; 2.85 tickets per order on average
TWO_TYPES_RATE = 0.2                                 # orders that mix two types of the same event
CANCEL_RATE = 0.07
CHECK_IN_RATE = 0.85
MAX_PER_EVENT = 10                                   # paid tickets per person and event (as the app)
PAYMENT_METHODS = ["credit_card"] * 6 + ["debit_card"] * 3 + ["bank_transfer"]


def read_sql_rows(path, table):
    """Rows of every INSERT INTO <table> ... VALUES block in a seed file, as lists of raw values."""
    text = Path(path).read_text(encoding="utf-8")
    rows = []
    for block in re.finditer(r"INSERT INTO " + table + r"\b.*?VALUES(.*?);", text, re.S):
        for m in re.finditer(r"\(((?:'(?:[^']|'')*'|[^()'])*)\)", block.group(1)):
            rows.append([v.strip() for v in re.findall(r"\s*('(?:[^']|'')*'|[^,]+)", m.group(1))])
    return rows


def unquote(value):
    return value[1:-1].replace("''", "'") if value.startswith("'") else value


def to_dt(value):
    return datetime.strptime(unquote(value)[:16], "%Y-%m-%d %H:%M")


def load_parents():
    sql = ROOT / "sql"
    users = {}
    # Buyers come from the generated users only (data.sql's users keep their small sample).
    # user_id, email, password_hash, full_name, role, is_active, created_at, deleted_at
    for r in read_sql_rows(sql / "generated_users_data.sql", "users"):
        if unquote(r[4]) in ("attendee", "organizer") and r[5].upper() == "TRUE" and r[7].upper() == "NULL":
            users[int(r[0])] = to_dt(r[6])
    events = {}
    # event_id, organizer_id, venue_id, category_id, title, description, start, end, status, created, cancelled
    for r in read_sql_rows(sql / "generated_events_data.sql", "events"):
        if int(r[0]) >= FIRST_EVENT_ID and unquote(r[8]) == "published":
            events[int(r[0])] = {"organizer": int(r[1]), "start": to_dt(r[6]), "end": to_dt(r[7]),
                                 "created": to_dt(r[9]), "types": []}
    types = {}
    # ticket_type_id, event_id, name, price, quota, sales_start, sales_end
    for r in read_sql_rows(sql / "generated_events_data.sql", "ticket_types"):
        event = events.get(int(r[1]))
        if event is None:
            continue
        t = {"id": int(r[0]), "event": int(r[1]), "price": float(r[3]), "quota": int(r[4]),
             "start": to_dt(r[5]), "end": to_dt(r[6]), "paid": 0}
        # The latest moment it can be bought: in the sales period, before the event, not in the future.
        t["last"] = min(t["end"], event["start"] - timedelta(minutes=30), GENERATED_AT)
        t["first"] = max(t["start"], event["created"])
        if t["first"] + timedelta(hours=1) < t["last"]:
            types[t["id"]] = t
            event["types"].append(t)
    events = {e: info for e, info in events.items() if info["types"]}
    used_codes = {unquote(r[3]) for r in read_sql_rows(sql / "data.sql", "tickets")}
    return users, events, used_codes


def random_time(rng, low, high):
    """A random minute between two datetimes."""
    minutes = int((high - low).total_seconds() // 60)
    return (low + timedelta(minutes=rng.randint(0, max(minutes, 0)))).replace(second=0)


def new_code(rng, used):
    while True:
        code = "".join(rng.choice(ALPHABET) for _ in range(CODE_LENGTH))
        if code not in used:
            used.add(code)
            return code


def generate(order_count, rng):
    users, events, used_codes = load_parents()
    user_ids = sorted(users)
    event_ids = sorted(events)
    # Some events are much more popular than others; the weight also grows with the seats offered.
    weights = [sum(t["quota"] for t in events[e]["types"]) * rng.choice([0.3, 0.6, 1, 1, 1.5, 3])
               for e in event_ids]
    held = {}                                       # (user_id, event_id) -> paid tickets
    orders, tickets = [], []
    order_id, ticket_id = FIRST_ORDER_ID, FIRST_TICKET_ID
    sizes, size_weights = list(TICKETS_PER_ORDER), list(TICKETS_PER_ORDER.values())

    while len(orders) < order_count:
        event_id = rng.choices(event_ids, weights)[0]
        event = events[event_id]
        size = rng.choices(sizes, size_weights)[0]
        chosen = rng.sample(event["types"], 2 if len(event["types"]) > 1 and size > 1 and rng.random() < TWO_TYPES_RATE else 1)
        split = [size] if len(chosen) == 1 else [rng.randint(1, size - 1)]
        if len(chosen) == 2:
            split.append(size - split[0])
        cancelled = rng.random() < CANCEL_RATE
        if not cancelled and any(t["paid"] + n > t["quota"] for t, n in zip(chosen, split)):
            continue                                # sold out: choose again
        first = max(t["first"] for t in chosen)
        last = min(t["last"] for t in chosen)
        user_id = None
        for _ in range(20):                         # a buyer who signed up early enough and has room left
            candidate = rng.choice(user_ids)
            if (candidate != event["organizer"] and users[candidate] + timedelta(hours=1) < last
                    and (cancelled or held.get((candidate, event_id), 0) + size <= MAX_PER_EVENT)):
                user_id = candidate
                break
        if user_id is None:
            continue
        low = max(first, users[user_id] + timedelta(minutes=30))
        if low + timedelta(minutes=30) >= last:
            continue
        created = random_time(rng, low, last - (timedelta(minutes=20) if cancelled else timedelta(0)))
        cancelled_at = None
        if cancelled:
            cancelled_at = random_time(rng, created + timedelta(minutes=5),
                                       min(event["start"] - timedelta(minutes=10), GENERATED_AT,
                                           created + timedelta(days=10)))
        else:
            held[(user_id, event_id)] = held.get((user_id, event_id), 0) + size
            for t, n in zip(chosen, split):
                t["paid"] += n
        total = sum(t["price"] * n for t, n in zip(chosen, split))
        method = "free" if total == 0 else rng.choice(PAYMENT_METHODS)
        orders.append((order_id, user_id, method, "cancelled" if cancelled else "paid", created, cancelled_at))

        took_place = event["start"] <= GENERATED_AT
        for t, n in zip(chosen, split):
            for _ in range(n):
                checked_in = None
                if took_place and not cancelled and rng.random() < CHECK_IN_RATE:
                    low = max(event["start"] - timedelta(hours=1), created + timedelta(minutes=5))
                    high = min(event["start"] + timedelta(minutes=45), event["end"], GENERATED_AT)
                    if low < high:
                        checked_in = random_time(rng, low, high)
                tickets.append((ticket_id, order_id, t["id"], new_code(rng, used_codes), checked_in))
                ticket_id += 1
        order_id += 1
    return orders, tickets


def sql_time(value):
    return "NULL" if value is None else value.strftime("'%Y-%m-%d %H:%M:00'")


def chunks(rows, size=1000):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--orders", type=int, default=35000, help="number of orders to generate (default 35000)")
    parser.add_argument("--output", default=str(ROOT / "sql" / "generated_orders_data.sql"))
    args = parser.parse_args()
    orders, tickets = generate(args.orders, random.Random(SEED))
    lines = ["-- Bulk orders and tickets, generated by scripts/generate_bulk_orders_data.py (seed %d)." % SEED,
             "-- Load only into a demo database, after sql/generated_users_data.sql and sql/generated_events_data.sql.",
             "-- Order IDs %d-%d, ticket IDs %d-%d. Do not load twice." % (
                 FIRST_ORDER_ID, orders[-1][0], FIRST_TICKET_ID, tickets[-1][0]),
             "USE data_menders;", "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;", "START TRANSACTION;", ""]
    for part in chunks(orders):
        lines.append("INSERT INTO orders (order_id, user_id, payment_method, status, created_at, cancelled_at) VALUES")
        lines.append(",\n".join(f"({o}, {u}, '{m}', '{s}', {sql_time(c)}, {sql_time(x)})"
                                for o, u, m, s, c, x in part) + ";\n")
    for part in chunks(tickets):
        lines.append("INSERT INTO tickets (ticket_id, order_id, ticket_type_id, ticket_code, checked_in_at) VALUES")
        lines.append(",\n".join(f"({i}, {o}, {t}, '{code}', {sql_time(ch)})"
                                for i, o, t, code, ch in part) + ";\n")
    lines += ["COMMIT;", "",
              "-- Refresh the index statistics. Without this MySQL still expects the few rows of data.sql",
              "-- and reads the whole tickets table instead of using the indexes (NFR-05).",
              "ANALYZE TABLE users, organizer_profiles, venues, events, ticket_types, orders, tickets;"]
    Path(args.output).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    cancelled = sum(o[3] == "cancelled" for o in orders)
    checked = sum(t[4] is not None for t in tickets)
    print(f"wrote {len(orders)} orders ({cancelled} cancelled) and {len(tickets)} tickets "
          f"({checked} checked in) to {args.output}")


if __name__ == "__main__":
    main()
