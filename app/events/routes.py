"""Events module — owner: Mustafa Kerem Erten (FR-09 … FR-12, NFR-05, NFR-06)."""
import re

from flask import Blueprint, render_template

from ..db import execute, query  # noqa: F401  (raw SQL helpers)

bp = Blueprint("events", __name__)

# Characters that are operators in MySQL FULLTEXT boolean mode. Left in user input they
# change the search, and some of them ("@", "(", "+", "*", "--") make MySQL raise error 1064.
_FULLTEXT_OPERATORS = re.compile(r'[+\-<>()~*"@]')


def search_terms(text, max_words=10):
    """Turn the user's search text into a safe boolean-mode string for MATCH ... AGAINST.

    Operators are removed, words shorter than 3 letters are dropped (MySQL does not index
    them), and every word gets a trailing * so "rock" also finds "rocks".
    Returns "" when nothing searchable is left: then the search query adds no MATCH at all.
    The result is still passed as a %s parameter, never put into the SQL text.
    """
    words = _FULLTEXT_OPERATORS.sub(" ", text or "").split()
    words = [w for w in words if len(w) >= 3][:max_words]
    return " ".join(w + "*" for w in words)


@bp.route("/")
def index():
    return render_template("events/index.html")


# TODO (Mustafa):
#   FR-09  /events/new, /events/<id>/edit   — create, edit, publish events (organizer)
#   FR-10  /events/<id>/cancel               — cancel or delete an event
#   FR-11  /events/<id>/ticket-types         — define ticket types
#   FR-12  /events/?q=&category=&city=…      — search and filter; event detail page
