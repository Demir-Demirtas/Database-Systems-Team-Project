"""Generate follows and favorites from the users, organizers and events in the database (owner: Bünyamin Tokdemir).

Two modes, both deterministic (fixed seed) and both writing plain INSERT … VALUES statements:

1. Seed section (default) — rewrites the follows/favorites section of sql/data.sql from the seed parents
   of the README ID plan (users 1-40, events 1-30):

       mysql -u root -p < sql/schema.sql
       mysql -u root -p data_menders < sql/data.sql
       python scripts/generate_social_data.py

2. Bulk file (--output) — writes a separate file for a large demo database, from every parent row that is
   loaded (the seed plus the other members' generated users, organizers and events). Pairs that already
   exist are skipped, so the file is loaded after data.sql and after the other generated files:

       python scripts/generate_social_data.py --output sql/generated_social_data.sql \\
              --target-follows 10000 --target-favorites 20000
       mysql -u root -p data_menders < sql/generated_social_data.sql

The connection settings come from .env (same as the app); an optional database name can be given with --db.

Rules (README "Sample data ID plan" and docs/milestone2/bunyamin_tokdemir_follows_favorites.md):
  * followers and savers are active attendees that are not deleted and not special test cases (5-8);
  * only approved organizers with an active account are followed; nobody follows themselves;
  * only published or cancelled events of approved, active organizers are saved (never drafts), and only
    before the event started and before it was cancelled;
  * every created_at is after the user registered, after the organizer was approved / the event was
    created, and before the snapshot time;
  * popularity is uneven: a few organizers and events attract most followers and favorites, and users
    tend to follow organizers whose events they saved;
  * seed mode: user 2 (ayse.yilmaz@example.com, demo attendee) gets a fixed, explainable set of rows, and
    user 11 never follows organizer 10, so sql/social_crud.sql can demonstrate a new follow.
"""
import argparse
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mysql.connector  # noqa: E402
from app.config import Config  # noqa: E402  (reads .env)

SEED = 20261209
SNAPSHOT = datetime(2026, 12, 8, 22, 0)      # no row is newer than this
SEED_MAX_USER, SEED_MAX_EVENT = 40, 30       # README ID plan: seed users 1-40, seed events 1-30
SPECIAL_USERS = {5, 6, 7, 8}
DEMO_USER = 2
DEMO_FOLLOWS = (3, 4, 9)
DEMO_FAVORITES = (2, 6, 11, 14, 17, 25)
RESERVED_FOLLOWS = {(11, 10)}
FOLLOWS_PER_USER = 2.4                       # averages used when no target is given
FAVORITES_PER_USER = 4.5
MAX_FOLLOWS_PER_USER = 15                    # realism caps for one user, whatever the targets
MAX_FAVORITES_PER_USER = 40
SAVED_ORGANIZER_BIAS = 0.5                   # share of follow picks taken from organizers of saved events
ROWS_PER_INSERT = 1000
HEADER = "-- Bünyamin Tokdemir — follows, favorites"
GAP = timedelta(hours=1)                     # a row is never created right at a boundary


def connect(database):
    return mysql.connector.connect(host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
                                   password=Config.DB_PASSWORD, database=database, charset="utf8mb4")


# ---------------------------------------------------------------------------- reading the parents
def load_parents(cur, seed_only):
    """Eligible users, organizers and events with the time window in which a row may be created."""
    user_limit = f"AND user_id <= {SEED_MAX_USER}" if seed_only else ""
    event_limit = f"AND e.event_id <= {SEED_MAX_EVENT}" if seed_only else ""
    cur.execute(f"""SELECT user_id, created_at FROM users
                    WHERE role = 'attendee' AND is_active = TRUE AND deleted_at IS NULL {user_limit}
                    ORDER BY user_id""")
    users = {uid: created for uid, created in cur.fetchall() if uid not in SPECIAL_USERS}
    cur.execute(f"""SELECT op.user_id, op.approved_at FROM organizer_profiles op
                    JOIN users u ON u.user_id = op.user_id
                    WHERE op.status = 'approved' AND u.is_active = TRUE {user_limit.replace('user_id', 'op.user_id')}
                    ORDER BY op.user_id""")
    organizers = {oid: (approved + GAP, SNAPSHOT) for oid, approved in cur.fetchall()}
    cur.execute(f"""SELECT e.event_id, e.organizer_id, e.created_at, e.start_time, e.cancelled_at
                    FROM events e
                    JOIN organizer_profiles op ON op.user_id = e.organizer_id AND op.status = 'approved'
                    JOIN users u ON u.user_id = op.user_id AND u.is_active = TRUE
                    WHERE e.status IN ('published', 'cancelled') {event_limit}
                    ORDER BY e.event_id""")
    events = {}
    for eid, org, created, start, cancelled in cur.fetchall():
        begin, end = created + GAP, min(start, cancelled or start, SNAPSHOT) - GAP
        if end - begin > timedelta(minutes=2):
            events[eid] = (org, begin, end, start)
    return users, organizers, events


def load_existing(cur):
    cur.execute("SELECT user_id, organizer_id FROM follows")
    follows = set(cur.fetchall())
    cur.execute("SELECT user_id, event_id FROM favorites")
    return follows, set(cur.fetchall())


# ---------------------------------------------------------------------------- generating rows
def random_time(rnd, start, end):
    """A minute-precision time strictly inside (start, end)."""
    minutes = int((end - start).total_seconds() // 60)
    return start + timedelta(minutes=rnd.randint(1, minutes - 1))


def window(user_created, target_window):
    begin, end = max(user_created + GAP, target_window[0]), target_window[1]
    return (begin, end) if end - begin > timedelta(minutes=2) else None


def how_many(rnd, mean, cap):
    """Rows for one user: skewed around `mean` (many users have a few rows, some have many, some none)."""
    if mean <= 0 or cap <= 0:
        return 0
    return min(cap, int(rnd.gammavariate(2.0, mean / 2.0) + 0.5))


def per_user_mean(target, users, default, cap):
    """Average rows per user for a total target, limited so no user gets an unrealistic number."""
    if not target:
        return default
    mean = target / max(1, users)
    if mean > cap / 2:
        print(f"note: {target} rows over {users} attendees would need {mean:.1f} per user; using {cap / 2:.1f}")
        return cap / 2
    return mean


class WeightedPicker:
    """Draws keys with probability proportional to their weight (bisect on cumulative weights)."""

    def __init__(self, weights):
        self.keys = sorted(weights)
        total, self.cum = 0.0, []
        for k in self.keys:
            total += weights[k]
            self.cum.append(total)

    def draw(self, rnd):
        return rnd.choices(self.keys, cum_weights=self.cum)[0]


def pick(rnd, draw, k, acceptable):
    """Up to k different keys from draw(); keys failing acceptable() are skipped (bounded attempts)."""
    chosen, attempts = set(), 0
    while len(chosen) < k and attempts < 40 * k:
        attempts += 1
        key = draw()
        if key not in chosen and acceptable(key):
            chosen.add(key)
    return sorted(chosen)


def generate(users, organizers, events, existing_follows, existing_favorites,
             follows_per_user, favorites_per_user, seed_mode):
    rnd = random.Random(SEED)
    # Uneven popularity (log-normal): a few organizers and events get most of the attention.
    popularity = {o: rnd.lognormvariate(0, 0.8) for o in sorted(organizers)}
    event_weight = {e: rnd.lognormvariate(0, 0.6) * popularity[events[e][0]] for e in sorted(events)}
    org_picker = WeightedPicker(popularity) if organizers else None
    event_picker = WeightedPicker(event_weight) if events else None
    touched = {u for u, _ in existing_follows} | {u for u, _ in existing_favorites}
    follows, favorites = [], []

    for uid, created in users.items():
        if not seed_mode and (uid == DEMO_USER or uid in touched):
            continue                    # bulk mode adds rows only for users without social rows yet

        # ---- favorites
        def can_save(e, uid=uid, created=created):
            return (uid, e) not in existing_favorites and window(created, events[e][1:3]) is not None

        if seed_mode and uid == DEMO_USER:
            saved = [e for e in DEMO_FAVORITES if e in events and can_save(e)]
        elif event_picker:
            k = how_many(rnd, favorites_per_user, min(len(events), MAX_FAVORITES_PER_USER))
            saved = pick(rnd, lambda: event_picker.draw(rnd), k, can_save)
        else:
            saved = []
        for e in saved:
            favorites.append((uid, e, random_time(rnd, *window(created, events[e][1:3]))))

        # ---- follows: partly drawn from the organizers of the saved events
        def can_follow(o, uid=uid, created=created):
            return (o != uid and (uid, o) not in RESERVED_FOLLOWS and (uid, o) not in existing_follows
                    and window(created, organizers[o]) is not None)

        saved_orgs = sorted({events[e][0] for e in saved})

        def draw_org():
            if saved_orgs and rnd.random() < SAVED_ORGANIZER_BIAS:
                return rnd.choice(saved_orgs)
            return org_picker.draw(rnd)

        if seed_mode and uid == DEMO_USER:
            followed = [o for o in DEMO_FOLLOWS if o in organizers and can_follow(o)]
        elif org_picker:
            followed = pick(rnd, draw_org, how_many(rnd, follows_per_user, min(len(organizers), MAX_FOLLOWS_PER_USER)),
                            can_follow)
        else:
            followed = []
        for o in followed:
            follows.append((uid, o, random_time(rnd, *window(created, organizers[o]))))
    return follows, favorites


# ---------------------------------------------------------------------------- writing SQL
def values(rows):
    return ",\n".join(f" ({a}, {b}, '{t:%Y-%m-%d %H:%M:%S}')" for a, b, t in rows)


def inserts(table, column, rows):
    out = []
    for i in range(0, len(rows), ROWS_PER_INSERT):
        out.append(f"INSERT INTO {table} (user_id, {column}, created_at) VALUES\n{values(rows[i:i + ROWS_PER_INSERT])};\n")
    return "\n".join(out)


def summary(follows, favorites, events, users):
    upcoming = sum(1 for _, e, _ in favorites if events[e][3] > SNAPSHOT)
    return (f"-- {len(follows)} follows and {len(favorites)} favorites ({upcoming} of them on events after the snapshot), from {len({u for u, _, _ in follows} | {u for u, _, _ in favorites})} of "
            f"{len(users)} eligible attendees.")


def seed_section(follows, favorites, events, users):
    return f"""-- =====================================================================
{HEADER}
-- =====================================================================
-- Written by scripts/generate_social_data.py (seed {SEED}, snapshot {SNAPSHOT:%Y-%m-%d %H:%M}); do not edit by hand.
{summary(follows, favorites, events, users)}
-- Followers/savers: active attendees 2 and 11-40 only. Organizers: approved, active (3, 4, 9, 10).
-- Favorites: published or cancelled events only, saved before the event started or was cancelled.
-- Every created_at is after the user registered and after the organizer was approved / the event created.
-- User 2 (demo attendee): follows 3, 4, 9 and saved events {", ".join(map(str, DEMO_FAVORITES))} -> the feed shows events of
-- 3, 4 and 9, and the recommendations show organizer 10's events in the saved categories.
-- User 11 does not follow organizer 10: sql/social_crud.sql uses that pair for its demo.

{inserts("follows", "organizer_id", follows)}
{inserts("favorites", "event_id", favorites)}"""


def bulk_file(follows, favorites, events, users, args):
    return f"""-- Bulk follows and favorites, generated by scripts/generate_social_data.py (owner: Bünyamin Tokdemir)
-- Seed {SEED}, snapshot {SNAPSHOT:%Y-%m-%d %H:%M}, targets: {args.target_follows or 'default'} follows, {args.target_favorites or 'default'} favorites.
{summary(follows, favorites, events, users)}
-- Load into a demo database after sql/data.sql and after the other generated files (users, events),
-- never before running the tests. Pairs that already existed when the file was generated are not repeated.
USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;
START TRANSACTION;

{inserts("follows", "organizer_id", follows)}
{inserts("favorites", "event_id", favorites)}
COMMIT;

-- Refresh the index statistics. Without this MySQL still expects the few rows of data.sql
-- and chooses worse plans for the social pages until the statistics are updated (NFR-05).
ANALYZE TABLE follows, favorites;
"""


def write_seed_section(text):
    data_sql = ROOT / "sql" / "data.sql"
    current = data_sql.read_text(encoding="utf-8")
    start = current.find(HEADER)
    if start == -1:
        sys.exit("Social section header not found in sql/data.sql")
    start = current.rfind("-- =====", 0, start)
    data_sql.write_text(current[:start] + text, encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", default=Config.DB_NAME, help="database to read the parents from (default: DB_NAME)")
    parser.add_argument("--output", type=Path, help="bulk mode: write this file instead of the data.sql section")
    parser.add_argument("--target-follows", type=int, help="approximate number of follows to generate")
    parser.add_argument("--target-favorites", type=int, help="approximate number of favorites to generate")
    args = parser.parse_args()
    seed_mode = args.output is None

    conn = connect(args.db)
    cur = conn.cursor()
    users, organizers, events = load_parents(cur, seed_only=seed_mode)
    existing_follows, existing_favorites = (set(), set()) if seed_mode else load_existing(cur)
    conn.close()

    new_users = [u for u in users if u != DEMO_USER and u not in
                 ({u for u, _ in existing_follows} | {u for u, _ in existing_favorites})]
    eligible = len(users) if seed_mode else max(1, len(new_users))
    follows_mean = per_user_mean(args.target_follows, eligible, FOLLOWS_PER_USER, MAX_FOLLOWS_PER_USER)
    favorites_mean = per_user_mean(args.target_favorites, eligible, FAVORITES_PER_USER, MAX_FAVORITES_PER_USER)

    follows, favorites = generate(users, organizers, events, existing_follows, existing_favorites,
                                  follows_mean, favorites_mean, seed_mode)
    if seed_mode:
        write_seed_section(seed_section(follows, favorites, events, users))
        print(f"sql/data.sql: {len(follows)} follows, {len(favorites)} favorites written")
    else:
        args.output.write_text(bulk_file(follows, favorites, events, users, args), encoding="utf-8", newline="\n")
        print(f"{args.output}: {len(follows)} follows, {len(favorites)} favorites written "
              f"({len(new_users)} attendees, {len(organizers)} organizers, {len(events)} events eligible)")


if __name__ == "__main__":
    main()
