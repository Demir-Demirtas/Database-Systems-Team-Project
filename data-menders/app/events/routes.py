"""Events module — owner: Mustafa Kerem Erten (FR-09 … FR-12, NFR-05, NFR-06)."""
from flask import Blueprint, render_template

from ..db import execute, query  # noqa: F401  (raw SQL helpers)

bp = Blueprint("events", __name__)


@bp.route("/")
def index():
    return render_template("events/index.html")


# TODO (Mustafa):
#   FR-09  /events/new, /events/<id>/edit   — create, edit, publish events (organizer)
#   FR-10  /events/<id>/cancel               — cancel or delete an event
#   FR-11  /events/<id>/ticket-types         — define ticket types
#   FR-12  /events/?q=&category=&city=…      — search and filter; event detail page
