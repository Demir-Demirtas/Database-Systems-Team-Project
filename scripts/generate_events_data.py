"""Generate a large, consistent set of events and ticket types (owner: Mustafa Kerem Erten).

Writes sql/generated_events_data.sql: plain INSERT ... VALUES statements, deterministic (fixed seed).
It is optional demo data for the search and performance checks (NFR-05) and is loaded only into a
demo database, after sql/data.sql and sql/generated_venues_data.sql (it uses venues 11-200):

    mysql -u root -p < sql/schema.sql
    mysql -u root -p data_menders < sql/data.sql
    mysql -u root -p data_menders < sql/generated_venues_data.sql
    mysql -u root -p data_menders < sql/generated_events_data.sql

Venues, their capacities and the categories are read from those two SQL files, so the output always
matches them. Rules kept for every row (the same ones the application enforces):
- every event belongs to an approved organizer whose account is active and not deleted, approved at
  least a day before the event's created_at (sql/data.sql and sql/generated_users_data.sql); the demo
  organizers 3, 4, 9, 10 get a larger share, the others an uneven one (a few busy, many small)
- an organizer never gets an event they bought tickets for in sql/generated_orders_data.sql (when that
  file exists), so the orders file stays valid and its generator gives the same file again
- only active venues and categories; the total quota fits the venue capacity on the event date
- one venue holds one event at a time: an event that would overlap another non-cancelled event at its
  venue (also the sample events of sql/data.sql) is moved to a free venue with enough seats, in the same
  city if possible; only its venue_id (and a city name in its title) changes, so no other file changes
- created_at <= sales_start < sales_end <= start_time < end_time; created_at never in the future
- drafts are always upcoming; cancelled events have cancelled_at between created_at and the start
No database connection or password is needed.

Usage:  python scripts/generate_events_data.py [--events 5000] [--output sql/generated_events_data.sql]
"""
import argparse
import random
import re
from datetime import datetime, timedelta
from pathlib import Path

SEED = 3022026
ROOT = Path(__file__).resolve().parents[1]
FIRST_EVENT_ID = 31            # 1-30 are in sql/data.sql
FIRST_TYPE_ID = 61             # 1-60 are in sql/data.sql
ORGANIZERS = (3, 4, 9, 10)     # the demo organizers of sql/data.sql
ORGANIZER_SEED = SEED + 1      # a second generator, so choosing organizers changes no other value
DEMO_WEIGHT = 3.0              # share of a demo organizer, against about 1.4 on average for the others
EARLIEST_CREATED = datetime(2026, 10, 1, 9, 0)     # after every organizer account (latest: 2026-09-26)
GENERATED_AT = datetime(2026, 12, 9, 18, 0)       # created_at / cancelled_at are never later than this
PAST_FROM, PAST_TO = datetime(2026, 10, 20), datetime(2026, 12, 6)
FUTURE_FROM, FUTURE_TO = datetime(2026, 12, 12), datetime(2027, 12, 20)

# category name -> (title patterns, duration in hours (min, max), base price range, free chance)
STYLE = {
    "Concert": (["{a} Live", "{a} in Concert", "An Evening with {a}", "{t} Night"], (2, 4), (150, 900), 0.02),
    "Theatre": (["{p}", "{p} (New Staging)", "{p}: Premiere"], (2, 3), (120, 500), 0.02),
    "Workshop": (["{t} Workshop", "Introduction to {t}", "{t} for Beginners", "Hands-on {t}"], (2, 6), (100, 600), 0.05),
    "Festival": (["{c} {t} Festival", "{t} Days", "{c} Summer Festival"], (6, 12), (150, 1200), 0.05),
    "Exhibition": (["{t} Exhibition", "The Art of {t}", "{a}: Retrospective"], (6, 9), (40, 250), 0.30),
    "Stand-up": (["{a} Stand-up", "Comedy Night with {a}", "Open Mic Night"], (1, 3), (100, 450), 0.03),
    "Sports": (["{c} {s} Cup", "{s} Tournament", "{c} {s} Challenge"], (2, 6), (50, 400), 0.10),
    "Conference": (["{t} Conference", "{t} Summit", "{c} {t} Forum"], (4, 9), (200, 1500), 0.05),
    "Cinema": (["{f} Screening", "Classic Film Night: {f}", "Open-air Cinema: {f}"], (2, 3), (60, 250), 0.10),
    "Networking": (["{t} Meetup", "{c} {t} Networking", "Founders and {t}"], (2, 4), (0, 300), 0.35),
    "Literature": (["Reading Night: {w}", "Meet the Author: {w}", "{t} Book Club"], (1, 3), (0, 200), 0.40),
}
DEFAULT_STYLE = (["{t} Event"], (2, 4), (100, 400), 0.05)
ARTISTS = ["Deniz Aksoy", "Mira Kaya", "The Blue Notes", "Kuzey Band", "Selin Arda", "Atlas Quartet", "Lale Duo",
           "Barış Tan", "Night Owls", "Ece Demir", "Orkestra Ada", "Poyraz Trio", "Yakamoz", "Defne Ensemble"]
TOPICS = ["Photography", "Pottery", "Creative Writing", "Film", "Street Food", "Electronic Music", "Painting",
          "Robotics", "Coffee", "Typography", "Dance", "Board Games", "Jazz", "Data Science", "Design",
          "Sustainability", "Startups", "Calligraphy", "Ceramics", "Chess"]
PLAYS = ["The Lighthouse", "A Midsummer Night's Dream", "Hamlet", "The Seagull", "Waiting for the Train",
         "The Glass Room", "Kerem and Aslı", "Twelfth Night", "The Last Ferry"]
FILMS = ["Cinema Paradiso", "The Bicycle Thief", "Winter Sleep", "Amélie", "Modern Times", "Spirited Away"]
WRITERS = ["Orhan Pamuk", "Elif Şafak", "Sabahattin Ali", "Yaşar Kemal", "Sait Faik", "Oğuz Atay"]
SPORTS = ["Basketball", "Chess", "Table Tennis", "Running", "Climbing", "Volleyball"]
SENTENCES = ["Doors open one hour before the start.", "Seats are limited, so book early.",
             "Suitable for all ages.", "Organized by a local team.", "Bring your ticket code to the entrance.",
             "Refreshments are available at the venue.", "The programme may change slightly."]
TIERS = [  # name, price factor, share of the quota, chance to be offered
    ("Standard", 1.0, 0.6, 1.0), ("Student", 0.6, 0.2, 0.6), ("Early Bird", 0.8, 0.15, 0.3), ("VIP", 2.5, 0.1, 0.25)]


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


def load_parents():
    files = [ROOT / "sql" / "data.sql", ROOT / "sql" / "generated_venues_data.sql"]
    venues, capacities, categories = {}, {}, {}
    for f in files:
        for r in read_sql_rows(f, "venues"):
            venues[int(r[0])] = {"name": unquote(r[1]), "city": unquote(r[3]), "active": r[5].upper() == "TRUE"}
        for r in read_sql_rows(f, "venue_capacities"):
            start = datetime.strptime(unquote(r[1]), "%Y-%m-%d %H:%M:%S")
            capacities.setdefault(int(r[0]), []).append((start, int(r[2])))
        for r in read_sql_rows(f, "event_categories"):
            categories[int(r[0])] = {"name": unquote(r[1]), "active": r[-1].upper() == "TRUE"}
    for periods in capacities.values():
        periods.sort()
    return venues, capacities, categories


def capacity_on(periods, when):
    """Capacity on a date: the latest period that started by then (None if none)."""
    current = None
    for start, cap in periods:
        if start <= when:
            current = cap
    return current


def q(value):
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def dt(value):
    return q(value.strftime("%Y-%m-%d %H:%M:%S"))


def random_time(rng, low, high):
    """A random time between two datetimes, rounded to a quarter hour."""
    minutes = int((high - low).total_seconds() // 60)
    value = low + timedelta(minutes=rng.randint(0, max(minutes, 0)))
    return value.replace(minute=value.minute - value.minute % 15, second=0)


def make_title(rng, category, city):
    patterns = STYLE.get(category, DEFAULT_STYLE)[0]
    return rng.choice(patterns).format(a=rng.choice(ARTISTS), t=rng.choice(TOPICS), p=rng.choice(PLAYS),
                                       f=rng.choice(FILMS), w=rng.choice(WRITERS), s=rng.choice(SPORTS), c=city)


def generate(count, rng):
    venues, capacities, categories = load_parents()
    venue_ids = [v for v, info in sorted(venues.items()) if info["active"] and v in capacities]
    type_events = {}
    info = {}                     # event_id -> venue, times, status, city and total quota, for separate_venues()
    category_ids = [c for c, info in sorted(categories.items()) if info["active"]]
    events, types = [], []
    type_id = FIRST_TYPE_ID
    for n in range(count):
        event_id = FIRST_EVENT_ID + n
        past = rng.random() < 0.25
        roll = rng.random()
        status = "published" if past or roll < 0.85 else ("draft" if roll < 0.93 else "cancelled")
        if status == "cancelled" and rng.random() < 0.3:
            past = True
        start = random_time(rng, *((PAST_FROM, PAST_TO) if past else (FUTURE_FROM, FUTURE_TO)))
        start = start.replace(hour=rng.choice([10, 11, 14, 17, 18, 19, 20, 21]))
        category_id = rng.choice(category_ids)
        category = categories[category_id]["name"]
        _, (hmin, hmax), (pmin, pmax), free_chance = STYLE.get(category, DEFAULT_STYLE)
        end = start + timedelta(hours=rng.randint(hmin, hmax))

        venue_id = rng.choice(venue_ids)
        capacity = capacity_on(capacities[venue_id], start)
        while capacity is None or capacity < 20:          # every generated venue has a 2026-01-01 period
            venue_id = rng.choice(venue_ids)
            capacity = capacity_on(capacities[venue_id], start)

        latest_created = min(start - timedelta(days=3), GENERATED_AT)
        created = random_time(rng, EARLIEST_CREATED, max(latest_created, EARLIEST_CREATED))
        cancelled = "NULL"
        if status == "cancelled":
            latest_cancel = min(start - timedelta(hours=1), GENERATED_AT)
            if latest_cancel <= created:
                status = "published"
            else:
                cancelled = dt(random_time(rng, created + timedelta(minutes=15), latest_cancel))
        city = venues[venue_id]["city"]
        title = make_title(rng, category, city)
        description = " ".join(rng.sample(SENTENCES, 2))
        rng.choice(ORGANIZERS)      # kept so that every later random value stays as it was; see assign_organizers()
        info[event_id] = {"venue": venue_id, "start": start, "end": end, "status": status, "city": city, "quota": 0}
        events.append((event_id, created,
                       f"({event_id}, @ORG@, {venue_id}, {category_id}, {q(title)}, {q(description)}, "
                       f"{dt(start)}, {dt(end)}, '{status}', {dt(created)}, {cancelled})"))

        if status == "draft" and rng.random() < 0.3:
            continue                                       # some drafts have no ticket type yet
        offered = [t for t in TIERS if rng.random() < t[3]] or [TIERS[0]]
        offered = offered[:3]
        total_share = sum(t[2] for t in offered)
        budget = int(capacity * rng.uniform(0.3, 0.9))     # seats offered stay within the capacity
        free = rng.random() < free_chance
        base_price = 0 if free else rng.randrange(max(pmin, 10), pmax + 1, 5)
        sales_start = random_time(rng, created, max(created, start - timedelta(days=7)))
        if sales_start >= start:
            sales_start = created
        for name, factor, share, _ in offered:
            quota = max(1, int(budget * share / total_share))
            price = 0 if free else round(base_price * factor / 5) * 5
            sales_end = start
            if name == "Early Bird":
                sales_end = max(sales_start + timedelta(hours=1), start - timedelta(days=7))
                sales_end = min(sales_end, start)
            types.append(f"({type_id}, {event_id}, {q(name)}, {price:.2f}, {quota}, {dt(sales_start)}, {dt(sales_end)})")
            type_events[type_id] = event_id
            info[event_id]["quota"] += quota
            type_id += 1
    events = separate_venues(events, info, venues, capacities, venue_ids)
    return events, types, type_events


def separate_venues(events, info, venues, capacities, venue_ids):
    """Move every event that overlaps another non-cancelled event at its venue to a free venue.

    The sample events of sql/data.sql are booked first, then the generated ones in ID order. A clashing
    event goes to the first venue (by id) that is free at that time and holds its total quota on the event
    date, in the same city if there is one, else in any city (a city name in the title follows it).
    No random value is used, so the rest of the file is unchanged."""
    booked = {}
    # The sample events are read row by row: their descriptions may contain ";", which ends read_sql_rows()'s block.
    text = (ROOT / "sql" / "data.sql").read_text(encoding="utf-8")
    section = text[text.index("INSERT INTO events "):]
    section = section[:section.index("INSERT INTO", 20)]
    sample = re.findall(r"^\((\d+), \d+, (\d+), \d+, '(?:[^']|'')*', (?:'(?:[^']|'')*'|NULL), "
                        r"'([^']+)', '([^']+)', '(\w+)'", section, re.M)
    for _, venue, start, end, status in sample:
        if status != "cancelled":
            booked.setdefault(int(venue), []).append(
                (datetime.strptime(start, "%Y-%m-%d %H:%M:%S"), datetime.strptime(end, "%Y-%m-%d %H:%M:%S")))
    if len(sample) != 30:
        raise SystemExit(f"expected the 30 sample events of sql/data.sql, read {len(sample)}")

    def free(venue, start, end):
        return all(not (s < end and e > start) for s, e in booked.get(venue, []))

    rows = []
    for event_id, created, row in events:
        e = info[event_id]
        if e["status"] != "cancelled":
            if not free(e["venue"], e["start"], e["end"]):
                need = max(e["quota"], 20)
                fits = [v for v in venue_ids if free(v, e["start"], e["end"])
                        and (capacity_on(capacities[v], e["start"]) or 0) >= need]
                choice = next((v for v in fits if venues[v]["city"] == e["city"]), fits[0])
                row = row.replace(f"({event_id}, @ORG@, {e['venue']}, ", f"({event_id}, @ORG@, {choice}, ", 1)
                new_city = venues[choice]["city"]
                if new_city != e["city"]:
                    head, rest = row.split(", ", 5)[:5], row.split(", ", 5)[5]   # rest starts with the title
                    title_end = re.match(r"'(?:[^']|'')*'", rest).end()
                    row = ", ".join(head) + ", " + rest[:title_end].replace(e["city"], new_city) + rest[title_end:]
                e["venue"] = choice
            booked.setdefault(e["venue"], []).append((e["start"], e["end"]))
        rows.append((event_id, created, row))
    return rows


def load_organizers():
    """Approved organizers with an active, not deleted account: user_id -> approved_at."""
    files = [ROOT / "sql" / "data.sql", ROOT / "sql" / "generated_users_data.sql"]
    active = set()
    approved = {}
    for f in files:
        if not f.exists():
            continue
        # user_id, email, password_hash, full_name, role, is_active, created_at, deleted_at
        for r in read_sql_rows(f, "users"):
            if unquote(r[4]) == "organizer" and r[5].upper() == "TRUE" and r[7].upper() == "NULL":
                active.add(int(r[0]))
        # user_id, organization_name, description, website, contact_phone, status, approved_at, revoked_at
        for r in read_sql_rows(f, "organizer_profiles"):
            if unquote(r[5]) == "approved":
                approved[int(r[0])] = datetime.strptime(unquote(r[6]), "%Y-%m-%d %H:%M:%S")
    return {u: when for u, when in approved.items() if u in active}


def load_buyers(type_events):
    """(user_id, event_id) pairs of everyone who has an order for a generated event."""
    path = ROOT / "sql" / "generated_orders_data.sql"
    if not path.exists():
        return set()
    order_user = {int(r[0]): int(r[1]) for r in read_sql_rows(path, "orders")}   # order_id, user_id, ...
    return {(order_user[int(r[1])], type_events[int(r[2])])                         # ticket_id, order_id, type_id
            for r in read_sql_rows(path, "tickets") if int(r[2]) in type_events}


def assign_organizers(events, type_events, rng):
    """Choose the organizer of every event among those approved a day before it was created."""
    organizers = load_organizers()
    buyers = load_buyers(type_events)
    ids = sorted(organizers)
    weight = {o: DEMO_WEIGHT if o in ORGANIZERS else rng.lognormvariate(0, 0.8) for o in ids}
    rows = []
    for event_id, created, row in events:
        eligible = [o for o in ids if organizers[o] + timedelta(days=1) <= created and (o, event_id) not in buyers]
        organizer = rng.choices(eligible, [weight[o] for o in eligible])[0]
        rows.append(row.replace("@ORG@", str(organizer), 1))
    return rows


def chunks(rows, size=500):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--events", type=int, default=5000, help="number of events to generate (default 5000)")
    parser.add_argument("--output", default=str(ROOT / "sql" / "generated_events_data.sql"))
    args = parser.parse_args()
    events, types, type_events = generate(args.events, random.Random(SEED))
    events = assign_organizers(events, type_events, random.Random(ORGANIZER_SEED))
    lines = ["-- M3 bulk events and ticket types, generated by scripts/generate_events_data.py (seed %d)." % SEED,
             "-- Load only into a demo database, after sql/data.sql and sql/generated_venues_data.sql.",
             "-- Event IDs %d-%d, ticket type IDs %d-%d. Do not load twice." % (
                 FIRST_EVENT_ID, FIRST_EVENT_ID + len(events) - 1, FIRST_TYPE_ID, FIRST_TYPE_ID + len(types) - 1),
             "USE data_menders;", "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;", "START TRANSACTION;", ""]
    for part in chunks(events):
        lines.append("INSERT INTO events (event_id, organizer_id, venue_id, category_id, title, description,\n"
                     "                    start_time, end_time, status, created_at, cancelled_at) VALUES")
        lines.append(",\n".join(part) + ";\n")
    for part in chunks(types):
        lines.append("INSERT INTO ticket_types (ticket_type_id, event_id, name, price, quota, sales_start, sales_end) VALUES")
        lines.append(",\n".join(part) + ";\n")
    lines.append("COMMIT;")
    Path(args.output).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(events)} events and {len(types)} ticket types to {args.output}")


if __name__ == "__main__":
    main()
