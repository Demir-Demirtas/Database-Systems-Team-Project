"""Social module — owner: Bünyamin Tokdemir (FR-17 … FR-20, NFR-09, NFR-10)."""
from flask import Blueprint, render_template

from ..auth.decorators import login_required
from ..db import execute, query  # noqa: F401  (raw SQL helpers)

bp = Blueprint("social", __name__)


@bp.route("/")
@login_required
def index():
    return render_template("social/index.html")


# TODO (Bünyamin):
#   FR-17  /social/follow/<organizer_id>    — follow / unfollow organizers
#   FR-18  /social/favorites                — save / remove favorite events
#   FR-19  /social/feed                     — personalized feed
#   FR-20  /social/dashboard                — organizer dashboard
