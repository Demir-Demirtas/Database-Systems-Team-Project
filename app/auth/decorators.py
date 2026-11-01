"""Access control decorators (NFR-02)."""
from functools import wraps

from flask import abort, flash, redirect, request, session, url_for


def login_required(view):
    """Redirect anonymous users to the login page."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    """Allow only users whose role is in `roles`; others get HTTP 403.

    Example:
        @bp.route("/categories")
        @role_required("admin")
        def categories(): ...
    """
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if session.get("role") not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator
