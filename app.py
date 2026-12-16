import os
import secrets
import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import mysql.connector
from db import get_connection

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret-key")


# Protects pages that need a logged-in user
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


# How many items a user owns (0 means they have not picked their items yet)
def count_inventory(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM inventory_items WHERE user_id = %s", (user_id,))
    (n,) = cursor.fetchone()
    cursor.close()
    conn.close()
    return n


# Makes the logged-in user's balance available to every template (used in the navbar)
@app.context_processor
def inject_balance():
    if "user_id" not in session:
        return {}
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT credit_balance FROM virtual_wallets WHERE user_id = %s",
        (session["user_id"],),
    )
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return {"nav_balance": row[0] if row else None}


@app.route("/")
def home():
    # Public home page: anyone can see it, logged in or not
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """SELECT skin_name, weapon_type, base_price
           FROM cs2_items
           ORDER BY base_price DESC, weapon_type, skin_name
           LIMIT 6"""
    )
    featured = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template("home.html", featured=featured)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip()
        password = request.form["password"]

        # Basic validation
        if not username or not email or len(password) < 6:
            flash("Fill every field. Password must be at least 6 characters.")
            return render_template("register.html")

        conn = get_connection()
        cursor = conn.cursor()
        try:
            # Save the user with a HASHED password, never the plain one
            cursor.execute(
                "INSERT INTO users (username, email, password_hash) VALUES (%s, %s, %s)",
                (username, email, generate_password_hash(password)),
            )
            new_user_id = cursor.lastrowid
            # Every user gets a wallet (starts with 1000 credits)
            cursor.execute(
                "INSERT INTO virtual_wallets (user_id) VALUES (%s)", (new_user_id,)
            )
            conn.commit()  # both inserts succeed together, or neither does
            flash("Account created! Please log in.")
            return redirect(url_for("login"))
        except mysql.connector.IntegrityError:
            conn.rollback()
            flash("That username or email is already taken.")
        finally:
            cursor.close()
            conn.close()

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identifier = request.form["identifier"].strip()  # username or email
        password = request.form["password"]

        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT * FROM users WHERE username = %s OR email = %s",
            (identifier, identifier),
        )
        user = cursor.fetchone()
        cursor.close()
        conn.close()

        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["user_id"]
            session["username"] = user["username"]
            # First login: the user has no items yet, so let them pick
            if count_inventory(user["user_id"]) == 0:
                return redirect(url_for("select_items"))
            return redirect(url_for("dashboard"))

        flash("Invalid username/email or password.")  # same message for both errors

    return render_template("login.html")


@app.route("/dashboard")
@login_required
def dashboard():
    # Nobody can skip the item selection by typing /dashboard
    if count_inventory(session["user_id"]) == 0:
        return redirect(url_for("select_items"))

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT credit_balance FROM virtual_wallets WHERE user_id = %s",
        (session["user_id"],),
    )
    wallet = cursor.fetchone()
    cursor.close()
    conn.close()
    return render_template("dashboard.html", balance=wallet["credit_balance"])


@app.route("/select-items", methods=["GET", "POST"])
@login_required
def select_items():
    user_id = session["user_id"]
    if count_inventory(user_id) > 0:
        return redirect(url_for("inventory"))  # selection is only for the first time

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # All conditions and their price multipliers (Factory New = 1.00, etc.)
        cursor.execute(
            "SELECT condition_name, price_multiplier FROM item_conditions ORDER BY price_multiplier DESC"
        )
        conditions = cursor.fetchall()
        multipliers = {c["condition_name"]: c["price_multiplier"] for c in conditions}

        if request.method == "POST":
            try:
                ids = {int(i) for i in request.form.getlist("item_ids")}
            except ValueError:
                ids = set()

            # Condition chosen for each ticked skin
            chosen = {i: request.form.get(f"condition_{i}") for i in ids}

            if len(ids) == 0:
                flash("Please choose at least one item.")
            elif any(c not in multipliers for c in chosen.values()):
                flash("Please choose a valid condition for every selected item.")
            else:
                marks = ",".join(["%s"] * len(ids))
                cursor.execute(
                    f"SELECT item_id, base_price FROM cs2_items WHERE item_id IN ({marks})",
                    tuple(ids),
                )
                found = cursor.fetchall()
                if len(found) != len(ids):
                    flash("One or more selected items are invalid.")
                else:
                    for row in found:
                        condition = chosen[row["item_id"]]
                        price = (row["base_price"] * multipliers[condition]).quantize(Decimal("0.01"))
                        cursor.execute(
                            """INSERT INTO inventory_items
                               (user_id, item_id, item_condition, estimated_price)
                               VALUES (%s, %s, %s, %s)""",
                            (user_id, row["item_id"], condition, price),
                        )
                    conn.commit()  # all selected items are saved together
                    flash("Your inventory is ready!")
                    return redirect(url_for("inventory"))

        cursor.execute(
            """SELECT item_id, skin_name, weapon_type, base_price
               FROM cs2_items ORDER BY weapon_type, skin_name"""
        )
        catalog = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    multipliers_js = {name: float(m) for name, m in multipliers.items()}
    return render_template(
        "select_items.html",
        catalog=catalog,
        conditions=conditions,
        multipliers=multipliers_js,
    )


@app.route("/inventory")
@login_required
def inventory():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """SELECT c.skin_name, c.weapon_type, c.category,
                  ii.item_condition, ii.estimated_price, ii.status
           FROM inventory_items ii
           JOIN cs2_items c ON c.item_id = ii.item_id
           WHERE ii.user_id = %s
           ORDER BY ii.estimated_price DESC""",
        (session["user_id"],),
    )
    items = cursor.fetchall()
    cursor.close()
    conn.close()
    total = sum(i["estimated_price"] for i in items)
    return render_template("inventory.html", items=items, total=total)


def now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    reset_link = None
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip()

        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT user_id FROM users WHERE username = %s AND email = %s",
                (username, email),
            )
            user = cursor.fetchone()
            if user:
                token = secrets.token_urlsafe(32)
                token_hash = hashlib.sha256(token.encode()).hexdigest()
                expires = now_utc() + timedelta(minutes=15)
                # cancel any older unused links for this user
                cursor.execute(
                    "UPDATE password_resets SET used = 1 WHERE user_id = %s AND used = 0",
                    (user["user_id"],),
                )
                cursor.execute(
                    "INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (%s, %s, %s)",
                    (user["user_id"], token_hash, expires),
                )
                conn.commit()
                reset_link = url_for("reset_password", token=token)
            else:
                flash("No account matches that username and email.")
        finally:
            cursor.close()
            conn.close()

    return render_template("forgot_password.html", reset_link=reset_link)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT reset_id, user_id, expires_at, used FROM password_resets WHERE token_hash = %s",
            (token_hash,),
        )
        row = cursor.fetchone()

        if not row or row["used"] or row["expires_at"] < now_utc():
            flash("This reset link is invalid or has expired.")
            return redirect(url_for("forgot_password"))

        if request.method == "POST":
            password = request.form["password"]
            confirm = request.form["confirm"]
            if len(password) < 6:
                flash("Password must be at least 6 characters.")
            elif password != confirm:
                flash("Passwords do not match.")
            else:
                cursor.execute(
                    "UPDATE users SET password_hash = %s WHERE user_id = %s",
                    (generate_password_hash(password), row["user_id"]),
                )
                cursor.execute(
                    "UPDATE password_resets SET used = 1 WHERE reset_id = %s",
                    (row["reset_id"],),
                )
                conn.commit()
                flash("Password changed! Please log in.")
                return redirect(url_for("login"))
    finally:
        cursor.close()
        conn.close()

    return render_template("reset_password.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)