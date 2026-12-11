import os
from functools import wraps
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


@app.route("/")
def home():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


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
            return redirect(url_for("dashboard"))

        flash("Invalid username/email or password.")  # same message for both errors

    return render_template("login.html")


@app.route("/dashboard")
@login_required
def dashboard():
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


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)