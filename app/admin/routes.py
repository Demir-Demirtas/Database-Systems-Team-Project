"""Administration module — FR-05 (categories); shared dashboard foundation."""
import secrets

from flask import (Blueprint, abort, flash, redirect, render_template,
                   request, session, url_for)
from mysql.connector import Error, IntegrityError

from ..auth.decorators import role_required
from ..db import execute, query, transaction

bp = Blueprint("admin", __name__)
PAGE_SIZE = 12


@bp.before_request
def protect_admin_forms():
    """Protect mutations in this blueprint without changing other modules."""
    if request.method == "POST":
        token = session.get("admin_csrf", "")
        submitted = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
            abort(403)


@bp.app_context_processor
def admin_template_helpers():
    def admin_csrf_token():
        if "admin_csrf" not in session:
            session["admin_csrf"] = secrets.token_urlsafe(32)
        return session["admin_csrf"]
    return {"admin_csrf_token": admin_csrf_token}


@bp.route("/")
@role_required("admin")
def index():
    stats = query("""SELECT
        (SELECT COUNT(*) FROM venues) AS venues,
        (SELECT COUNT(*) FROM event_categories) AS categories,
        (SELECT COUNT(*) FROM events WHERE status = 'published') AS events,
        (SELECT COUNT(*) FROM users WHERE is_active = TRUE) AS users""", one=True)
    return render_template("admin/index.html", stats=stats)


@bp.route("/categories")
@role_required("admin")
def categories():
    search = request.args.get("q", "").strip()[:100]
    status = request.args.get("status", "all")
    if status not in ("all", "active", "inactive"):
        status = "all"
    page = max(1, request.args.get("page", 1, type=int))
    # SQL fragments are constants; user values are passed separately.
    conditions = ["1 = 1"]
    params = []
    if search:
        conditions.append("(LOCATE(%s, c.name) > 0 OR LOCATE(%s, COALESCE(c.description, '')) > 0)")
        params.extend((search, search))
    if status != "all":
        conditions.append("c.is_active = %s")
        params.append(status == "active")
    where = " AND ".join(conditions)
    total = query("SELECT COUNT(*) AS n FROM event_categories c WHERE " + where,
                  tuple(params), one=True)["n"]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    rows = query("""SELECT c.category_id, c.name, c.description, c.is_active,
                (SELECT COUNT(*) FROM events e WHERE e.category_id = c.category_id) AS event_count
                FROM event_categories c WHERE """ + where + " ORDER BY c.name, c.category_id LIMIT %s OFFSET %s",
                 tuple(params) + (PAGE_SIZE, (page - 1) * PAGE_SIZE))
    counts = query("""SELECT COUNT(*) AS total, COALESCE(SUM(is_active = TRUE), 0) AS active
                      FROM event_categories""", one=True)
    return render_template("admin/categories.html", rows=rows, search=search,
                           status=status, page=page, pages=pages, total=total, counts=counts)


def category_form(category_id=None):
    existing = None
    if category_id is not None:
        existing = query("SELECT category_id, name, description, is_active FROM event_categories WHERE category_id = %s",
                         (category_id,), one=True)
        if existing is None:
            abort(404)
    form = {"name": existing["name"] if existing else "",
            "description": (existing["description"] or "") if existing else ""}
    errors = {}
    if request.method == "POST":
        form = {"name": request.form.get("name", "").strip(),
                "description": request.form.get("description", "").strip()}
        if not form["name"] or len(form["name"]) > 100:
            errors["name"] = "Enter a category name between 1 and 100 characters."
        if len(form["description"].encode("utf-8")) > 65535:
            errors["description"] = "Description is too long."
        if not errors:
            try:
                if category_id is None:
                    execute("INSERT INTO event_categories (name, description) VALUES (%s, %s)",
                            (form["name"], form["description"] or None))
                else:
                    with transaction() as cur:
                        cur.execute("SELECT category_id FROM event_categories WHERE category_id = %s FOR UPDATE", (category_id,))
                        if cur.fetchone() is None:
                            abort(404)
                        cur.execute("UPDATE event_categories SET name = %s, description = %s WHERE category_id = %s",
                                    (form["name"], form["description"] or None, category_id))
            except IntegrityError as exc:
                if exc.errno == 1062:
                    errors["name"] = "A category with this name already exists."
                else:
                    errors["general"] = "The change violates a database constraint."
            except Error:
                errors["general"] = "Could not save the category. Please try again."
            else:
                flash("Category created." if category_id is None else "Category updated.", "success")
                return redirect(url_for("admin.categories"))
    return render_template("admin/category_form.html", form=form, errors=errors, category_id=category_id), (400 if errors else 200)


@bp.route("/categories/new", methods=["GET", "POST"])
@role_required("admin")
def category_create():
    return category_form()


@bp.route("/categories/<int:category_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def category_edit(category_id):
    return category_form(category_id)


@bp.route("/categories/<int:category_id>/status", methods=["POST"])
@role_required("admin")
def category_status(category_id):
    target = request.form.get("active")
    if target not in ("0", "1"):
        abort(400)
    try:
        with transaction() as cur:
            cur.execute("SELECT category_id FROM event_categories WHERE category_id = %s FOR UPDATE", (category_id,))
            if cur.fetchone() is None:
                abort(404)
            if target == "0":
                # Conservative lifecycle policy: do not retire categories with live/upcoming published events.
                cur.execute("""SELECT event_id FROM events WHERE category_id = %s
                               AND status = 'published' AND end_time > NOW() LIMIT 1 FOR UPDATE""", (category_id,))
                if cur.fetchone() is not None:
                    flash("This category has an upcoming or ongoing published event and cannot be deactivated.", "warning")
                    return redirect(url_for("admin.categories"))
            cur.execute("UPDATE event_categories SET is_active = %s WHERE category_id = %s", (int(target), category_id))
    except Error:
        flash("Could not change category status. Please try again.", "danger")
    else:
        flash("Category activated." if target == "1" else "Category deactivated.", "success")
    return redirect(url_for("admin.categories"))


@bp.route("/categories/<int:category_id>/delete", methods=["POST"])
@role_required("admin")
def category_delete(category_id):
    try:
        with transaction() as cur:
            cur.execute("SELECT category_id FROM event_categories WHERE category_id = %s FOR UPDATE", (category_id,))
            if cur.fetchone() is None:
                abort(404)
            cur.execute("SELECT event_id FROM events WHERE category_id = %s LIMIT 1 FOR UPDATE", (category_id,))
            if cur.fetchone() is not None:
                flash("This category is referenced by events and cannot be deleted.", "warning")
                return redirect(url_for("admin.categories"))
            cur.execute("DELETE FROM event_categories WHERE category_id = %s", (category_id,))
    except IntegrityError:
        flash("This category is referenced and cannot be deleted.", "warning")
    except Error:
        flash("Could not delete the category. Please try again.", "danger")
    else:
        flash("Category deleted.", "success")
    return redirect(url_for("admin.categories"))


# Next: FR-06 venues, FR-07 user administration, FR-08 reporting.
