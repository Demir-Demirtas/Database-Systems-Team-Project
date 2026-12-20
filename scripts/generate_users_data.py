"""Generate a large, consistent set of users, organizer applications and organizer profiles
(owner: Demir Demirtaş).

Writes sql/generated_users_data.sql: plain INSERT ... VALUES statements, deterministic (fixed seed).
It is optional demo data and is loaded only into a demo database, right after sql/data.sql and
before the other generated files (their generators may read the users it adds):
    mysql -u root -p < sql/schema.sql
    mysql -u root -p data_menders < sql/data.sql
    mysql -u root -p data_menders < sql/generated_users_data.sql
    mysql -u root -p data_menders < sql/generated_venues_data.sql
    mysql -u root -p data_menders < sql/generated_events_data.sql
(In PowerShell: mysql -u root -p data_menders -e "source sql/generated_users_data.sql")

ID plan: users 41 to 40 + USERS. The first two are extra admins (reviewers), the rest attendees,
some of whom apply to become organizers.

Rules kept for every row (the same ones the schema and the application enforce):
- unique, plain-ASCII e-mail addresses; Turkish names; one demo password for everyone
- created_at between the platform start (2026-09-01) and GENERATED_AT; nothing is in the future
- deleted accounts are anonymized like the application does (deleted-<id>@deleted.invalid,
  'Deleted user', inactive, role attendee); a few accounts are only deactivated
- applications are numbered 1, 2, ... per user; at most one pending application per user;
  users who signed up in the last 45 days have only pending applications (not reviewed yet);
  applied_at >= created_at; reviewed_at >= applied_at; the reviewer is an admin, never the applicant
- an organizer profile exists only for an approved user; approved_at is the review time of the
  approving application; organization names are unique; revoked profiles belong to attendees
- role = 'organizer' exactly for users with an approved profile, so Q-05 returns no rows
No database connection or password is needed.
"""
import argparse
import random
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

SEED = 150240093
ROOT = Path(__file__).resolve().parents[1]
FIRST_USER_ID = 41                                  # 1-40 are in sql/data.sql
USERS = 3000
PLATFORM_START = datetime(2026, 9, 1, 10, 0)        # admin 1 was created then
GENERATED_AT = datetime(2026, 12, 9, 18, 0)
SEED_ADMIN = 1
# Same hash as the demo accounts' password 'DemoPass123!' (user 2 in sql/data.sql); hashing it 3000
# times would only make the script slow, and every demo account shares the password anyway.
PASSWORD_HASH = ("scrypt:32768:8:1$026DFu9HgixfRyiq$d870c0a913f63ecfd4b083d9afe57a5985ea9671508e3dfc3fa29a651"
                 "ea35899770a803b300f9969f2e310233ccc35b3ed3135ee461416d40c9d1a009aa0e187")
SEED_ORGANIZATIONS = {"Kadıköy Sahne Kolektifi", "Boğaziçi Müzik Atölyesi", "Moda Fotoğraf Kulübü",
                      "Gece Koşucuları", "Galata Caz Gecesi", "Üsküdar Kitap ve Söyleşi"}

FIRST = ["Ahmet", "Mehmet", "Mustafa", "Ali", "Hüseyin", "Hasan", "İbrahim", "Emre", "Burak", "Can", "Cem", "Deniz",
         "Efe", "Kaan", "Kerem", "Mert", "Onur", "Ozan", "Serkan", "Tolga", "Ufuk", "Yiğit", "Barış", "Berk", "Arda",
         "Ayşe", "Fatma", "Zeynep", "Elif", "Merve", "Ece", "Selin", "Defne", "İrem", "Gizem", "Buse", "Esra",
         "Derya", "Seda", "Nazlı", "Ceren", "Duygu", "Pınar", "Şule", "Gül", "Aslı", "Ebru", "Melis", "Damla", "Naz"]
LAST = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Yıldız", "Yıldırım", "Öztürk", "Aydın", "Özdemir", "Arslan",
        "Doğan", "Kılıç", "Aslan", "Çetin", "Kara", "Koç", "Kurt", "Özkan", "Şimşek", "Polat", "Erdoğan", "Güneş",
        "Aksoy", "Tekin", "Bulut", "Korkmaz", "Erten", "Tokdemir", "Dönmez", "Güngör", "Ünal", "Acar", "Uçar"]
PLACES = ["Kadıköy", "Beşiktaş", "Üsküdar", "Beyoğlu", "Moda", "Cihangir", "Bornova", "Karşıyaka", "Alsancak",
          "Çankaya", "Kızılay", "Nilüfer", "Konyaaltı", "Muratpaşa", "Ege", "Anadolu", "Marmara", "Karadeniz",
          "Boğaziçi", "Haliç", "Galata", "Kordon", "Bağdat", "Nişantaşı"]
THEMES = [("Müzik", "concerts and live music nights"), ("Caz", "jazz nights and jam sessions"),
          ("Tiyatro", "theatre plays and improvisation shows"), ("Stand-up", "stand-up and comedy nights"),
          ("Sinema", "film screenings and director talks"), ("Fotoğraf", "photo walks and exhibitions"),
          ("Kitap", "author meetings and reading clubs"), ("Teknoloji", "tech talks and meetups"),
          ("Girişim", "startup and networking events"), ("Sanat", "art workshops and exhibitions"),
          ("Dans", "dance classes and social nights"), ("Spor", "amateur tournaments and runs"),
          ("Doğa", "hiking trips and nature workshops"), ("Gastronomi", "food festivals and tastings"),
          ("Seramik", "ceramics and pottery workshops"), ("Satranç", "chess tournaments and lessons")]
KINDS = ["Kolektifi", "Topluluğu", "Atölyesi", "Kulübü", "Derneği", "Platformu", "Sahnesi", "Etkinlikleri"]
VAGUE = ["Events.", "Various events.", "We organize events.", "Concerts and more."]


def ascii_slug(text):
    text = text.replace("ı", "i").replace("İ", "I")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().replace(" ", "")


def sql(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, datetime):
        return "'" + value.strftime("%Y-%m-%d %H:%M:%S") + "'"
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def random_time(rnd, start, end):
    seconds = int((end - start).total_seconds())
    return (start + timedelta(seconds=rnd.randint(0, seconds))).replace(second=0)


def registration_time(rnd):
    # more sign-ups as the platform grows: the square root skews the draw towards later dates
    span = (GENERATED_AT - timedelta(days=1) - PLATFORM_START).total_seconds()
    t = PLATFORM_START + timedelta(seconds=span * rnd.random() ** 0.6)
    return t.replace(second=0, microsecond=0)


def build(rnd):
    users, applications, profiles = [], [], []
    seed = (ROOT / "sql" / "data.sql").read_text(encoding="utf-8")
    used_emails = {e.lower() for e in re.findall(r"'([^'@\s]+@[^'\s]+)'", seed)}   # seed accounts keep theirs
    used_orgs = set(SEED_ORGANIZATIONS)
    admins = [SEED_ADMIN]

    for i in range(USERS):
        uid = FIRST_USER_ID + i
        first, last = rnd.choice(FIRST), rnd.choice(LAST)
        name = f"{first} {last}"
        base = f"{ascii_slug(first)}.{ascii_slug(last)}"
        email, n = f"{base}@example.com", 1
        while email in used_emails:
            n += 1
            email = f"{base}{n}@example.com"
        used_emails.add(email)
        if i < 2:   # two extra admins, created early, who review applications as well
            created = PLATFORM_START + timedelta(days=1 + i, hours=1)
            users.append(dict(id=uid, email=email, name=name, role="admin", active=True,
                              created=created, deleted=None))
            admins.append(uid)
            continue
        created = registration_time(rnd)
        r = rnd.random()
        if r < 0.01:      # deleted: anonymized
            deleted = random_time(rnd, created + timedelta(days=1), GENERATED_AT)
            users.append(dict(id=uid, email=f"deleted-{uid}@deleted.invalid", name="Deleted user",
                              role="attendee", active=False, created=created, deleted=deleted))
        elif r < 0.03:    # deactivated
            users.append(dict(id=uid, email=email, name=name, role="attendee", active=False,
                              created=created, deleted=None))
        else:
            users.append(dict(id=uid, email=email, name=name, role="attendee", active=True,
                              created=created, deleted=None))

    def org_name():
        while True:
            theme = rnd.choice(THEMES)
            candidate = f"{rnd.choice(PLACES)} {theme[0]} {rnd.choice(KINDS)}"
            if candidate.lower() not in {o.lower() for o in used_orgs}:
                used_orgs.add(candidate)
                return candidate, theme[1]

    def contact(org):
        slug = ascii_slug(org).replace("-", "")
        site = f"https://example.com/{slug}" if rnd.random() < 0.7 else None
        phone = f"+90 {rnd.choice(['212', '216', '232', '312', '224', '242'])} 555 {rnd.randint(1000, 9999)}" \
            if rnd.random() < 0.6 else None
        return site, phone

    # about 10 % of the active attendees apply; outcomes follow a few realistic patterns
    applicants = [u for u in users if u["role"] == "attendee" and u["active"]
                  and u["created"] < GENERATED_AT - timedelta(days=45)]
    applicants = rnd.sample(applicants, k=int(len(applicants) * 0.10))
    for u in sorted(applicants, key=lambda x: x["id"]):
        org, what = org_name()
        site, phone = contact(org)
        pattern = rnd.choices(["approved", "rejected", "rejected_then_approved", "rejected_then_pending",
                               "pending", "approved_then_revoked", "rejected_twice"],
                              weights=[45, 15, 12, 6, 12, 5, 5])[0]
        t = random_time(rnd, u["created"] + timedelta(hours=2), GENERATED_AT - timedelta(days=40))
        steps = {"approved": ["approved"], "rejected": ["rejected"], "pending": ["pending"],
                 "rejected_then_approved": ["rejected", "approved"], "rejected_then_pending": ["rejected", "pending"],
                 "approved_then_revoked": ["approved"], "rejected_twice": ["rejected", "rejected"]}[pattern]
        approved_at = None
        for no, status in enumerate(steps, start=1):
            first_try = no == 1 and status == "rejected"
            description = rnd.choice(VAGUE) if first_try else f"{what.capitalize()} in {org.split()[0]}."
            row = dict(user=u["id"], no=no, org=org, description=description,
                       site=None if first_try else site, phone=None if first_try else phone,
                       status=status, applied=t, reviewed=None, reviewer=None)
            if status != "pending":
                row["reviewed"] = t + timedelta(hours=rnd.randint(2, 96))
                row["reviewer"] = rnd.choice([a for a in admins if a != u["id"]])
                if status == "approved":
                    approved_at = row["reviewed"]
                t = row["reviewed"] + timedelta(days=rnd.randint(3, 15), hours=rnd.randint(0, 12))
            assert row["applied"] >= u["created"] and (row["reviewed"] or t) <= GENERATED_AT
            applications.append(row)
        if approved_at:
            revoked = None
            if pattern == "approved_then_revoked":
                revoked = random_time(rnd, approved_at + timedelta(days=5), GENERATED_AT)
            profiles.append(dict(user=u["id"], org=org, description=applications[-1]["description"],
                                 site=site, phone=phone, status="revoked" if revoked else "approved",
                                 approved=approved_at, revoked=revoked))
            if not revoked:
                u["role"] = "organizer"

    # Recent sign-ups (last 45 days) apply too, but their applications are still waiting for review:
    # none is approved yet, so no profile is created and no role changes. This runs after everything
    # above, so the rows above (and the files generated from them) stay exactly the same.
    recent = [u for u in users if u["role"] == "attendee" and u["active"]
              and GENERATED_AT - timedelta(days=45) <= u["created"] <= GENERATED_AT - timedelta(days=1)]
    for u in sorted(rnd.sample(recent, k=int(len(recent) * 0.05)), key=lambda x: x["id"]):
        org, what = org_name()
        site, phone = contact(org)
        row = dict(user=u["id"], no=1, org=org, description=f"{what.capitalize()} in {org.split()[0]}.",
                   site=site, phone=phone, status="pending",
                   applied=random_time(rnd, u["created"] + timedelta(hours=2), GENERATED_AT - timedelta(hours=1)),
                   reviewed=None, reviewer=None)
        assert u["created"] <= row["applied"] <= GENERATED_AT
        applications.append(row)
    return users, applications, profiles


def render(users, applications, profiles):
    out = ["-- Generated by scripts/generate_users_data.py — do not edit by hand.",
           f"-- users {FIRST_USER_ID}-{FIRST_USER_ID + len(users) - 1}: {len(users)} users, "
           f"{len(applications)} organizer applications, {len(profiles)} organizer profiles.",
           "-- Load right after sql/data.sql, only into a demo database. All passwords: DemoPass123!",
           "USE data_menders;", "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;", "START TRANSACTION;", ""]

    def insert(head, rows, chunk=500):
        for s in range(0, len(rows), chunk):
            out.append(head + " VALUES")
            out.append(",\n".join(" (" + ", ".join(sql(v) for v in r) + ")" for r in rows[s:s + chunk]) + ";")
            out.append("")

    insert("INSERT INTO users (user_id, email, password_hash, full_name, role, is_active, created_at, deleted_at)",
           [(u["id"], u["email"], PASSWORD_HASH, u["name"], u["role"], u["active"], u["created"], u["deleted"])
            for u in users])
    insert("INSERT INTO organizer_applications (user_id, application_no, organization_name, description, website, "
           "contact_phone, status, applied_at, reviewed_at, reviewed_by)",
           [(a["user"], a["no"], a["org"], a["description"], a["site"], a["phone"], a["status"], a["applied"],
             a["reviewed"], a["reviewer"]) for a in applications])
    insert("INSERT INTO organizer_profiles (user_id, organization_name, description, website, contact_phone, "
           "status, approved_at, revoked_at)",
           [(p["user"], p["org"], p["description"], p["site"], p["phone"], p["status"], p["approved"],
             p["revoked"]) for p in profiles])
    out.append("COMMIT;")
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--output", type=Path, default=ROOT / "sql" / "generated_users_data.sql")
    args = parser.parse_args()
    users, applications, profiles = build(random.Random(SEED))
    args.output.write_text(render(users, applications, profiles), encoding="utf-8", newline="\n")
    organizers = sum(u["role"] == "organizer" for u in users)
    print(f"{args.output}: {len(users)} users ({organizers} organizers), "
          f"{len(applications)} applications, {len(profiles)} profiles")


if __name__ == "__main__":
    main()
