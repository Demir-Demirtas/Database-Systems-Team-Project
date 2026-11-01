"""Administration module — owner: Ufuk Talha Can Güngör (FR-05 … FR-08, NFR-03, NFR-04)."""
from flask import Blueprint, render_template

from ..auth.decorators import role_required
from ..db import execute, query  # noqa: F401  (raw SQL helpers)

bp = Blueprint("admin", __name__)


@bp.route("/")
@role_required("admin")
def index():
    return render_template("admin/index.html")


# TODO (Ufuk):
#   FR-05  /admin/categories         — create, edit, delete event categories
#   FR-06  /admin/venues             — create, edit, delete venues (organizer or admin)
#   FR-07  /admin/users              — list/search users, change role, suspend, delete
#   FR-08  /admin/dashboard          — platform statistics
