"""Tally: a small expense tracker with category totals."""
import os
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pymysql
from flask import (Flask, flash, jsonify, redirect, render_template, request,
                   url_for)

from . import db

MAX_AMOUNT = Decimal("9999999.99")
ROW_LIMIT = 200


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-me-in-production")
    app.config["CURRENCY"] = os.environ.get("CURRENCY", "Rs")

    app.teardown_appcontext(db.close_db)

    db.wait_for_database()
    db.init_schema()
    if os.environ.get("SEED_DEMO", "false").lower() == "true":
        db.seed_demo_data()

    register_filters(app)
    register_routes(app)
    return app


def register_filters(app):
    @app.template_filter("money")
    def money(value):
        amount = Decimal(value or 0)
        return f"{app.config['CURRENCY']} {amount:,.2f}"

    @app.template_filter("shortdate")
    def shortdate(value):
        return f"{value.day} {value.strftime('%b')}"


def month_bounds(month):
    """Return (first day, first day of next month) for a YYYY-MM string."""
    start = datetime.strptime(month, "%Y-%m").date()
    if start.month == 12:
        end = date(start.year + 1, 1, 1)
    else:
        end = date(start.year, start.month + 1, 1)
    return start, end


def month_label(month):
    return datetime.strptime(month, "%Y-%m").strftime("%B %Y")


def parse_month(raw):
    """Accept 'all' or YYYY-MM. Anything else falls back to the current month."""
    current = date.today().strftime("%Y-%m")
    if raw is None or raw == "":
        return current
    if raw == "all":
        return "all"
    try:
        datetime.strptime(raw, "%Y-%m")
    except ValueError:
        return current
    return raw


def validate_expense(form, valid_category_ids):
    errors = []
    title = (form.get("title") or "").strip()
    note = (form.get("note") or "").strip()
    amount = None
    spent_on = None
    category_id = None

    if not title:
        errors.append("Enter a title for the expense.")
    elif len(title) > 120:
        errors.append("Keep the title under 120 characters.")

    try:
        amount = Decimal((form.get("amount") or "").strip())
        if amount <= 0:
            errors.append("The amount must be greater than zero.")
        elif amount > MAX_AMOUNT:
            errors.append("The amount is too large to record.")
        amount = amount.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        errors.append("Enter the amount as a number, for example 1250.50.")

    try:
        category_id = int(form.get("category_id", ""))
        if category_id not in valid_category_ids:
            raise ValueError
    except ValueError:
        errors.append("Choose a category from the list.")

    try:
        spent_on = datetime.strptime((form.get("spent_on") or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        errors.append("Pick the date the money was spent.")

    if len(note) > 255:
        errors.append("Keep the note under 255 characters.")

    return errors, {
        "title": title,
        "amount": amount,
        "category_id": category_id,
        "spent_on": spent_on,
        "note": note or None,
    }


def register_routes(app):
    @app.route("/")
    def index():
        conn = db.get_db()
        month = parse_month(request.args.get("month"))
        category_slug = request.args.get("category", "").strip().lower()

        with conn.cursor() as cur:
            cur.execute("SELECT id, name, slug, color FROM categories ORDER BY id")
            categories = cur.fetchall()
            slugs = {c["slug"] for c in categories}
            if category_slug not in slugs:
                category_slug = ""

            date_sql, date_args = "", []
            if month != "all":
                start, end = month_bounds(month)
                date_sql = "AND e.spent_on >= %s AND e.spent_on < %s"
                date_args = [start, end]

            # Totals per category for the chosen month. The category filter does not
            # apply here so the breakdown always shows every category.
            cur.execute(
                f"""
                SELECT c.id, c.name, c.slug, c.color,
                       COALESCE(SUM(e.amount), 0) AS total,
                       COUNT(e.id) AS entries
                FROM categories c
                LEFT JOIN expenses e ON e.category_id = c.id {date_sql}
                GROUP BY c.id, c.name, c.slug, c.color
                ORDER BY c.id
                """,
                date_args,
            )
            breakdown = cur.fetchall()

            month_total = sum((row["total"] for row in breakdown), Decimal("0"))
            month_count = sum(row["entries"] for row in breakdown)
            for row in breakdown:
                share = (row["total"] / month_total * 100) if month_total else Decimal("0")
                row["share"] = share
                row["share_text"] = f"{share:.0f}%"

            where, args = [], []
            if month != "all":
                where.append("e.spent_on >= %s AND e.spent_on < %s")
                args += [start, end]
            if category_slug:
                where.append("c.slug = %s")
                args.append(category_slug)
            where_sql = ("WHERE " + " AND ".join(where)) if where else ""

            cur.execute(
                f"""
                SELECT e.id, e.title, e.amount, e.spent_on, e.note,
                       c.name AS category, c.slug, c.color
                FROM expenses e JOIN categories c ON c.id = e.category_id
                {where_sql}
                ORDER BY e.spent_on DESC, e.id DESC
                LIMIT {ROW_LIMIT}
                """,
                args,
            )
            expenses = cur.fetchall()

            cur.execute(
                f"""
                SELECT COALESCE(SUM(e.amount), 0) AS total, COUNT(*) AS entries
                FROM expenses e JOIN categories c ON c.id = e.category_id {where_sql}
                """,
                args,
            )
            shown = cur.fetchone()

            cur.execute(
                "SELECT DISTINCT DATE_FORMAT(spent_on, '%Y-%m') AS ym "
                "FROM expenses ORDER BY ym DESC"
            )
            months = {row["ym"] for row in cur.fetchall()}

        months.add(date.today().strftime("%Y-%m"))
        if month != "all":
            months.add(month)
        month_options = [(m, month_label(m)) for m in sorted(months, reverse=True)]

        active_category = next((c for c in categories if c["slug"] == category_slug), None)

        return render_template(
            "index.html",
            categories=categories,
            breakdown=breakdown,
            expenses=expenses,
            month=month,
            month_name="All time" if month == "all" else month_label(month),
            month_options=month_options,
            month_total=month_total,
            month_count=month_count,
            shown_total=shown["total"],
            shown_count=shown["entries"],
            category_slug=category_slug,
            active_category=active_category,
            today=date.today().isoformat(),
            form=request.args,
            row_limit=ROW_LIMIT,
        )

    @app.route("/expenses", methods=["POST"])
    def add_expense():
        conn = db.get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM categories")
            valid_ids = {row["id"] for row in cur.fetchall()}

        errors, data = validate_expense(request.form, valid_ids)
        if errors:
            for message in errors:
                flash(message, "error")
            return redirect(url_for("index", month=request.form.get("month") or None))

        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO expenses (title, amount, category_id, spent_on, note) "
                "VALUES (%s, %s, %s, %s, %s)",
                (data["title"], data["amount"], data["category_id"],
                 data["spent_on"], data["note"]),
            )
        flash(f"Added {data['title']}.", "success")
        return redirect(url_for("index", month=data["spent_on"].strftime("%Y-%m")))

    @app.route("/expenses/<int:expense_id>/delete", methods=["POST"])
    def delete_expense(expense_id):
        conn = db.get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT title FROM expenses WHERE id = %s", (expense_id,))
            row = cur.fetchone()
            if row is None:
                flash("That expense no longer exists.", "error")
            else:
                cur.execute("DELETE FROM expenses WHERE id = %s", (expense_id,))
                flash(f"Deleted {row['title']}.", "success")
        return redirect(url_for(
            "index",
            month=request.form.get("month") or None,
            category=request.form.get("category") or None,
        ))

    @app.route("/health")
    def health():
        try:
            with db.get_db().cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        except pymysql.MySQLError:
            return jsonify(status="unavailable"), 503
        return jsonify(status="ok")

print(undefined_name_xyz)
