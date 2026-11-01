"""Ticketing module — owner: Salih Yiğit Dönmez (FR-13 … FR-16, NFR-07, NFR-08)."""
from flask import Blueprint, render_template

from ..auth.decorators import login_required
from ..db import execute, query  # noqa: F401  (raw SQL helpers)

bp = Blueprint("tickets", __name__)


@bp.route("/")
@login_required
def index():
    return render_template("tickets/index.html")


# TODO (Salih):
#   FR-13  /tickets/buy/<event_id>          — purchase in one transaction (see app.db.transaction)
#   FR-14  /tickets/                        — my orders and tickets
#   FR-15  /tickets/orders/<id>/cancel      — cancel an order
#   FR-16  /tickets/checkin/<event_id>      — attendee list and check-in (organizer)
