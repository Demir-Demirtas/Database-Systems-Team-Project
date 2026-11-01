"""Create a user with a hashed password (e.g., the first admin account).

Usage (from the project root, with the virtual environment active):
    python scripts/create_user.py admin@example.com "Admin User" admin
    python scripts/create_user.py organizer@example.com "Ayla Organizer" organizer

The password is asked interactively so it never appears in the shell history.
"""
import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.db import execute  # noqa: E402

ROLES = ("admin", "organizer", "attendee")


def main():
    if len(sys.argv) != 4 or sys.argv[3] not in ROLES:
        print(__doc__)
        sys.exit(1)
    email, full_name, role = sys.argv[1].strip().lower(), sys.argv[2].strip(), sys.argv[3]
    password = getpass.getpass("Password (min. 8 characters): ")
    if len(password) < 8:
        sys.exit("Password too short.")

    app = create_app()
    with app.app_context():
        user_id = execute(
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, %s)",
            (email, generate_password_hash(password), full_name, role),
        )
    print(f"Created {role} user #{user_id}: {email}")


if __name__ == "__main__":
    main()
