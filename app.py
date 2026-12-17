import os
import secrets
import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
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
    # Marketplace: everyone can browse, logged-in users can buy
    weapon = request.args.get("weapon", "").strip()
    q = request.args.get("q", "").strip()

    sql = """SELECT l.listing_id, l.price, l.seller_id, u.username AS seller,
                    c.item_id, c.skin_name, c.weapon_type, ii.item_condition,
                    (SELECT ROUND(AVG(r.rating), 1) FROM seller_reviews r
                      WHERE r.seller_id = l.seller_id) AS avg_rating,
                    (SELECT COUNT(r.rating) FROM seller_reviews r
                      WHERE r.seller_id = l.seller_id) AS rating_count
             FROM item_listings l
             JOIN inventory_items ii ON ii.inventory_item_id = l.inventory_item_id
             JOIN cs2_items c ON c.item_id = ii.item_id
             JOIN users u ON u.user_id = l.seller_id
             WHERE l.listing_status = 'active'"""
    params = []
    if weapon:
        sql += " AND c.weapon_type = %s"
        params.append(weapon)
    if q:
        sql += " AND c.skin_name LIKE %s"
        params.append(f"%{q}%")
    sql += " ORDER BY c.weapon_type, l.price"

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(sql, tuple(params))
    listings = cursor.fetchall()
    cursor.execute("SELECT DISTINCT weapon_type FROM cs2_items ORDER BY weapon_type")
    weapons = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template("home.html", listings=listings, weapons=weapons, weapon=weapon, q=q)


@app.route("/user/<int:user_id>")
def seller_profile(user_id):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT user_id, username FROM users WHERE user_id = %s", (user_id,))
    seller = cursor.fetchone()
    # The default market seller has no public profile
    if not seller or seller["username"] == "LoadoutX Market":
        cursor.close()
        conn.close()
        abort(404)

    cursor.execute(
        """SELECT ii.inventory_item_id, c.skin_name, c.weapon_type, ii.item_condition, ii.estimated_price,
                  ii.status, l.listing_id, l.price AS listed_price
           FROM inventory_items ii
           JOIN cs2_items c ON c.item_id = ii.item_id
           LEFT JOIN item_listings l
                  ON l.inventory_item_id = ii.inventory_item_id AND l.listing_status = 'active'
           WHERE ii.user_id = %s
           ORDER BY (l.listing_id IS NULL), ii.estimated_price DESC""",
        (user_id,),
    )
    items = cursor.fetchall()

    # Average of all star ratings this seller received (like Uber)
    cursor.execute(
        """SELECT ROUND(AVG(rating), 1) AS avg_rating, ROUND(AVG(rating)) AS avg_whole,
                  COUNT(rating) AS rating_count
           FROM seller_reviews WHERE seller_id = %s""",
        (user_id,),
    )
    stats = cursor.fetchone()

    cursor.execute(
        """SELECT r.rating, r.comment, r.created_at, u.username AS reviewer
           FROM seller_reviews r
           JOIN users u ON u.user_id = r.reviewer_id
           WHERE r.seller_id = %s
           ORDER BY r.created_at DESC
           LIMIT 20""",
        (user_id,),
    )
    reviews = cursor.fetchall()
    cursor.close()
    conn.close()
    total = sum(i["estimated_price"] for i in items)
    return render_template(
        "seller_profile.html",
        seller=seller, items=items, total=total, stats=stats, reviews=reviews,
    )


@app.route("/purchases")
@login_required
def purchases():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """SELECT t.transaction_id, t.price, t.transaction_date, t.seller_id,
                  u.username AS seller, c.skin_name, c.weapon_type, ii.item_condition,
                  r.review_id, r.rating, r.comment
           FROM purchase_transactions t
           JOIN users u ON u.user_id = t.seller_id
           JOIN inventory_items ii ON ii.inventory_item_id = t.inventory_item_id
           JOIN cs2_items c ON c.item_id = ii.item_id
           LEFT JOIN seller_reviews r ON r.transaction_id = t.transaction_id
           WHERE t.buyer_id = %s
           ORDER BY t.transaction_date DESC""",
        (session["user_id"],),
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template("purchases.html", purchases=rows)


@app.route("/review/<int:transaction_id>", methods=["POST"])
@login_required
def review(transaction_id):
    # Both the stars and the written review are optional
    rating_raw = request.form.get("rating", "").strip()
    comment = request.form.get("comment", "").strip()

    rating = None
    if rating_raw:
        if rating_raw not in ("1", "2", "3", "4", "5"):
            flash("Invalid rating.")
            return redirect(url_for("purchases"))
        rating = int(rating_raw)

    if rating is None and not comment:
        flash("Choose some stars or write a review (you can also skip this).")
        return redirect(url_for("purchases"))
    if len(comment) > 500:
        flash("Reviews can be at most 500 characters.")
        return redirect(url_for("purchases"))

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # Only the buyer of a completed purchase can review its seller
        cursor.execute(
            """SELECT t.seller_id, u.username AS seller
               FROM purchase_transactions t
               JOIN users u ON u.user_id = t.seller_id
               WHERE t.transaction_id = %s AND t.buyer_id = %s""",
            (transaction_id, session["user_id"]),
        )
        t = cursor.fetchone()
        if not t:
            flash("You can only review sellers from your own purchases.")
        elif t["seller"] == "LoadoutX Market":
            flash("The default market seller cannot be reviewed.")
        else:
            cursor.execute(
                """INSERT INTO seller_reviews
                   (transaction_id, reviewer_id, seller_id, rating, comment)
                   VALUES (%s, %s, %s, %s, %s)""",
                (transaction_id, session["user_id"], t["seller_id"], rating, comment or None),
            )
            conn.commit()
            flash("Thanks for your feedback!")
    except mysql.connector.IntegrityError:
        conn.rollback()
        flash("You already reviewed this purchase.")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for("purchases"))


@app.route("/buy/<int:listing_id>", methods=["POST"])
@login_required
def buy(listing_id):
    buyer_id = session["user_id"]
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # Lock the listing so two buyers cannot buy the same item
        cursor.execute(
            """SELECT listing_id, inventory_item_id, seller_id, price
               FROM item_listings
               WHERE listing_id = %s AND listing_status = 'active'
               FOR UPDATE""",
            (listing_id,),
        )
        listing = cursor.fetchone()
        if not listing:
            conn.rollback()
            flash("This listing is no longer available.")
            return redirect(url_for("home"))

        if listing["seller_id"] == buyer_id:
            conn.rollback()
            flash("You cannot buy your own listing.")
            return redirect(url_for("home"))

        # Lock both wallets (always in the same order to avoid deadlocks)
        cursor.execute(
            """SELECT user_id, credit_balance FROM virtual_wallets
               WHERE user_id IN (%s, %s) ORDER BY user_id FOR UPDATE""",
            (buyer_id, listing["seller_id"]),
        )
        wallets = {w["user_id"]: w["credit_balance"] for w in cursor.fetchall()}
        if buyer_id not in wallets or listing["seller_id"] not in wallets:
            conn.rollback()
            flash("Wallet not found.")
            return redirect(url_for("home"))
        if wallets[buyer_id] < listing["price"]:
            conn.rollback()
            flash("Not enough credits for this purchase.")
            return redirect(url_for("home"))

        # Move the credits
        cursor.execute(
            "UPDATE virtual_wallets SET credit_balance = credit_balance - %s WHERE user_id = %s",
            (listing["price"], buyer_id),
        )
        cursor.execute(
            "UPDATE virtual_wallets SET credit_balance = credit_balance + %s WHERE user_id = %s",
            (listing["price"], listing["seller_id"]),
        )
        # Transfer the item to the buyer
        cursor.execute(
            "UPDATE inventory_items SET user_id = %s, status = 'available' WHERE inventory_item_id = %s",
            (buyer_id, listing["inventory_item_id"]),
        )
        # Close the listing and record the purchase
        cursor.execute(
            "UPDATE item_listings SET listing_status = 'sold' WHERE listing_id = %s",
            (listing_id,),
        )
        cursor.execute(
            """INSERT INTO purchase_transactions
               (buyer_id, seller_id, listing_id, inventory_item_id, price)
               VALUES (%s, %s, %s, %s, %s)""",
            (buyer_id, listing["seller_id"], listing_id, listing["inventory_item_id"], listing["price"]),
        )
        transaction_id = cursor.lastrowid
        # Record the sale price for the price history graph
        cursor.execute(
            """INSERT INTO price_history (item_id, transaction_id, recorded_price)
               SELECT ii.item_id, %s, %s FROM inventory_items ii
               WHERE ii.inventory_item_id = %s""",
            (transaction_id, listing["price"], listing["inventory_item_id"]),
        )
        conn.commit()  # credits, ownership, listing, record and price history all succeed together
        flash("Purchase complete! The item is now in your inventory. You can rate the seller below (optional).")
        return redirect(url_for("purchases"))
    except Exception:
        conn.rollback()
        flash("Something went wrong. Nothing was charged.")
        return redirect(url_for("home"))
    finally:
        cursor.close()
        conn.close()


@app.route("/sell/<int:inventory_item_id>", methods=["POST"])
@login_required
def sell(inventory_item_id):
    user_id = session["user_id"]
    try:
        price = Decimal(request.form.get("price", "")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        flash("Enter a valid price.")
        return redirect(url_for("inventory"))
    if not price.is_finite() or price <= 0 or price > Decimal("99999999.99"):
        flash("Enter a valid price.")
        return redirect(url_for("inventory"))

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # Lock the item; it must be yours and still available
        cursor.execute(
            """SELECT status FROM inventory_items
               WHERE inventory_item_id = %s AND user_id = %s FOR UPDATE""",
            (inventory_item_id, user_id),
        )
        item = cursor.fetchone()
        if not item:
            conn.rollback()
            flash("That item is not in your inventory.")
        elif item["status"] != "available":
            conn.rollback()
            flash("This item is not available for listing.")
        else:
            cursor.execute(
                "UPDATE inventory_items SET status = 'listed' WHERE inventory_item_id = %s",
                (inventory_item_id,),
            )
            cursor.execute(
                "INSERT INTO item_listings (inventory_item_id, seller_id, price) VALUES (%s, %s, %s)",
                (inventory_item_id, user_id, price),
            )
            conn.commit()
            flash("Your item is now listed on the marketplace.")
    except Exception:
        conn.rollback()
        flash("Something went wrong. Please try again.")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for("inventory"))


@app.route("/cancel/<int:listing_id>", methods=["POST"])
@login_required
def cancel_listing(listing_id):
    user_id = session["user_id"]
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """SELECT inventory_item_id FROM item_listings
               WHERE listing_id = %s AND seller_id = %s AND listing_status = 'active'
               FOR UPDATE""",
            (listing_id, user_id),
        )
        listing = cursor.fetchone()
        if not listing:
            conn.rollback()
            flash("That listing cannot be cancelled.")
        else:
            cursor.execute(
                "UPDATE item_listings SET listing_status = 'cancelled' WHERE listing_id = %s",
                (listing_id,),
            )
            cursor.execute(
                "UPDATE inventory_items SET status = 'available' WHERE inventory_item_id = %s",
                (listing["inventory_item_id"],),
            )
            conn.commit()
            flash("Listing cancelled.")
    except Exception:
        conn.rollback()
        flash("Something went wrong. Please try again.")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for("inventory"))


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
            return redirect(url_for("home"))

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
    # True for brand-new users with no items; False when adding more later
    first_time = count_inventory(user_id) == 0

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

            if len(ids) == 0:
                flash("Please choose at least one item.")
            else:
                marks = ",".join(["%s"] * len(ids))
                cursor.execute(
                    f"SELECT item_id, base_price, has_condition FROM cs2_items WHERE item_id IN ({marks})",
                    tuple(ids),
                )
                found = cursor.fetchall()

                to_add = []
                valid = len(found) == len(ids)
                for row in found:
                    if row["has_condition"]:
                        condition = request.form.get(f"condition_{row['item_id']}")
                        if condition not in multipliers or condition == "Default":
                            valid = False
                            break
                        price = (row["base_price"] * multipliers[condition]).quantize(Decimal("0.01"))
                    else:
                        # Knives: no wear, fixed "Default" condition, full base price
                        condition = "Default"
                        price = row["base_price"]
                    to_add.append((user_id, row["item_id"], condition, price))

                if not valid:
                    flash("Please choose a valid condition for every selected item.")
                else:
                    for values in to_add:
                        cursor.execute(
                            """INSERT INTO inventory_items
                               (user_id, item_id, item_condition, estimated_price)
                               VALUES (%s, %s, %s, %s)""",
                            values,
                        )
                    conn.commit()  # all selected items are saved together
                    flash("Your inventory is ready!" if first_time else "Items added to your inventory!")
                    return redirect(url_for("inventory"))

        cursor.execute(
            """SELECT item_id, skin_name, weapon_type, base_price, has_condition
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
        first_time=first_time,
    )


@app.route("/inventory")
@login_required
def inventory():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """SELECT ii.inventory_item_id, c.item_id, c.skin_name, c.weapon_type, c.category,
                  ii.item_condition, ii.estimated_price, ii.status,
                  l.listing_id, l.price AS listed_price
           FROM inventory_items ii
           JOIN cs2_items c ON c.item_id = ii.item_id
           LEFT JOIN item_listings l
                  ON l.inventory_item_id = ii.inventory_item_id AND l.listing_status = 'active'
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


@app.route("/item/<int:item_id>")
def item_page(item_id):
    condition = request.args.get("condition", "").strip()

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """SELECT item_id, skin_name, weapon_type, category, base_price, has_condition
           FROM cs2_items WHERE item_id = %s""",
        (item_id,),
    )
    item = cursor.fetchone()
    if not item:
        cursor.close()
        conn.close()
        abort(404)

    # Conditions that exist for this skin (knives only have "Default")
    cursor.execute(
        "SELECT condition_name, price_multiplier FROM item_conditions ORDER BY price_multiplier DESC"
    )
    relevant = [
        c for c in cursor.fetchall()
        if (c["condition_name"] == "Default") == (not item["has_condition"])
    ]
    condition_names = [c["condition_name"] for c in relevant]
    if condition not in condition_names:
        condition = ""  # show all conditions together

    # Shared part of the price history queries
    base = """FROM price_history ph
              JOIN purchase_transactions t ON t.transaction_id = ph.transaction_id
              JOIN inventory_items ii ON ii.inventory_item_id = t.inventory_item_id
              WHERE ph.item_id = %s"""
    params = [item_id]
    if condition:
        base += " AND ii.item_condition = %s"
        params.append(condition)

    # One point per day for the graph (average sale price and number of sales)
    cursor.execute(
        "SELECT DATE(ph.recorded_date) AS day, ROUND(AVG(ph.recorded_price), 2) AS avg_price, "
        "COUNT(*) AS sales " + base + " GROUP BY DATE(ph.recorded_date) ORDER BY day",
        tuple(params),
    )
    daily = cursor.fetchall()

    cursor.execute(
        "SELECT COUNT(*) AS sales, ROUND(AVG(ph.recorded_price), 2) AS avg_price, "
        "MIN(ph.recorded_price) AS low, MAX(ph.recorded_price) AS high " + base,
        tuple(params),
    )
    stats = cursor.fetchone()

    cursor.execute(
        "SELECT ph.recorded_price, ph.recorded_date " + base +
        " ORDER BY ph.recorded_date DESC, ph.price_record_id DESC LIMIT 1",
        tuple(params),
    )
    last = cursor.fetchone()

    # Compare the conditions: reference price, average sale price and cheapest listing
    cursor.execute(
        """SELECT ii.item_condition, COUNT(*) AS sales, ROUND(AVG(ph.recorded_price), 2) AS avg_sale
           FROM price_history ph
           JOIN purchase_transactions t ON t.transaction_id = ph.transaction_id
           JOIN inventory_items ii ON ii.inventory_item_id = t.inventory_item_id
           WHERE ph.item_id = %s
           GROUP BY ii.item_condition""",
        (item_id,),
    )
    sold = {r["item_condition"]: r for r in cursor.fetchall()}
    cursor.execute(
        """SELECT ii.item_condition, MIN(l.price) AS lowest, COUNT(*) AS listed
           FROM item_listings l
           JOIN inventory_items ii ON ii.inventory_item_id = l.inventory_item_id
           WHERE ii.item_id = %s AND l.listing_status = 'active'
           GROUP BY ii.item_condition""",
        (item_id,),
    )
    listed = {r["item_condition"]: r for r in cursor.fetchall()}

    cond_rows = []
    for c in relevant:
        name = c["condition_name"]
        cond_rows.append({
            "condition": name,
            "reference": (item["base_price"] * c["price_multiplier"]).quantize(Decimal("0.01")),
            "avg_sale": sold[name]["avg_sale"] if name in sold else None,
            "sales": sold[name]["sales"] if name in sold else 0,
            "lowest": listed[name]["lowest"] if name in listed else None,
            "listed": listed[name]["listed"] if name in listed else 0,
        })

    # Other skins of the same weapon, to compare prices
    cursor.execute(
        """SELECT c.item_id, c.skin_name, c.base_price,
                  (SELECT ROUND(AVG(p.recorded_price), 2) FROM price_history p
                    WHERE p.item_id = c.item_id) AS avg_sale
           FROM cs2_items c
           WHERE c.weapon_type = %s AND c.item_id <> %s
           ORDER BY c.base_price DESC, c.skin_name""",
        (item["weapon_type"], item_id),
    )
    similar = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template(
        "item.html",
        item=item, condition=condition, condition_names=condition_names,
        stats=stats, last=last, cond_rows=cond_rows, similar=similar,
        labels=[str(d["day"]) for d in daily],
        prices=[float(d["avg_price"]) for d in daily],
        volumes=[d["sales"] for d in daily],
    )

    
# ---------------------------------------------------------------------------
# Trade offers
# ---------------------------------------------------------------------------

def trade_fairness(offered_value, requested_value):
    """Compare the estimated values of the two items. Within 10% counts as fair."""
    if requested_value == 0:
        return {"label": "Fair", "css": "fair", "pct": 0}
    diff = (offered_value - requested_value) / requested_value
    pct = int((diff * 100).quantize(Decimal("1")))
    if abs(diff) <= Decimal("0.10"):
        return {"label": "Fair", "css": "fair", "pct": pct}
    if diff < 0:
        return {"label": "Underpriced offer", "css": "under", "pct": pct}
    return {"label": "Overpriced offer", "css": "over", "pct": pct}


def release_offered_item(cursor, offered_item_id, sender_id):
    # The sender's item goes back to 'available' if it is still reserved for a trade
    cursor.execute(
        """UPDATE inventory_items SET status = 'available'
           WHERE inventory_item_id = %s AND user_id = %s AND status = 'in_trade'""",
        (offered_item_id, sender_id),
    )


@app.route("/trade/new/<int:requested_item_id>", methods=["GET", "POST"])
@login_required
def trade_new(requested_item_id):
    me = session["user_id"]
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """SELECT ii.inventory_item_id, ii.user_id, ii.status, ii.item_condition,
                      ii.estimated_price, c.skin_name, c.weapon_type, u.username AS owner
               FROM inventory_items ii
               JOIN cs2_items c ON c.item_id = ii.item_id
               JOIN users u ON u.user_id = ii.user_id
               WHERE ii.inventory_item_id = %s""",
            (requested_item_id,),
        )
        requested = cursor.fetchone()
        if (
            not requested
            or requested["user_id"] == me
            or requested["owner"] == "LoadoutX Market"
            or requested["status"] != "available"
        ):
            flash("That item is not available for trading.")
            return redirect(url_for("home"))

        if request.method == "POST":
            try:
                offered_id = int(request.form.get("offered_item_id", ""))
            except ValueError:
                flash("Choose one of your items to offer.")
                return redirect(url_for("trade_new", requested_item_id=requested_item_id))

            # Lock both items (lowest id first, to avoid deadlocks) and check them again
            cursor.execute(
                """SELECT inventory_item_id, user_id, status FROM inventory_items
                   WHERE inventory_item_id IN (%s, %s)
                   ORDER BY inventory_item_id FOR UPDATE""",
                (offered_id, requested_item_id),
            )
            locked = {r["inventory_item_id"]: r for r in cursor.fetchall()}
            offered_row = locked.get(offered_id)
            requested_row = locked.get(requested_item_id)

            if offered_id == requested_item_id or not offered_row or not requested_row:
                conn.rollback()
                flash("Invalid trade.")
            elif offered_row["user_id"] != me or offered_row["status"] != "available":
                conn.rollback()
                flash("Your item is not available for trading.")
            elif requested_row["user_id"] != requested["user_id"] or requested_row["status"] != "available":
                conn.rollback()
                flash("That item is no longer available for trading.")
            else:
                cursor.execute(
                    """INSERT INTO trade_offers
                       (sender_id, receiver_id, offered_item_id, requested_item_id)
                       VALUES (%s, %s, %s, %s)""",
                    (me, requested["user_id"], offered_id, requested_item_id),
                )
                # Reserve the offered item so it cannot be listed or traded twice
                cursor.execute(
                    "UPDATE inventory_items SET status = 'in_trade' WHERE inventory_item_id = %s",
                    (offered_id,),
                )
                conn.commit()
                flash("Trade offer sent!")
                return redirect(url_for("trades"))
            return redirect(url_for("trade_new", requested_item_id=requested_item_id))

        cursor.execute(
            """SELECT ii.inventory_item_id, ii.item_condition, ii.estimated_price,
                      c.skin_name, c.weapon_type
               FROM inventory_items ii
               JOIN cs2_items c ON c.item_id = ii.item_id
               WHERE ii.user_id = %s AND ii.status = 'available'
               ORDER BY ii.estimated_price DESC""",
            (me,),
        )
        my_items = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()
    return render_template("trade_new.html", requested=requested, my_items=my_items)


@app.route("/trades")
@login_required
def trades():
    me = session["user_id"]
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """SELECT o.trade_offer_id, o.sender_id, o.receiver_id, o.status,
                  o.created_at, o.responded_at,
                  su.username AS sender, ru.username AS receiver,
                  oc.skin_name AS offered_name, oc.weapon_type AS offered_weapon,
                  oi.item_condition AS offered_condition, oi.estimated_price AS offered_value,
                  rc.skin_name AS requested_name, rc.weapon_type AS requested_weapon,
                  ri.item_condition AS requested_condition, ri.estimated_price AS requested_value
           FROM trade_offers o
           JOIN users su ON su.user_id = o.sender_id
           JOIN users ru ON ru.user_id = o.receiver_id
           JOIN inventory_items oi ON oi.inventory_item_id = o.offered_item_id
           JOIN cs2_items oc ON oc.item_id = oi.item_id
           JOIN inventory_items ri ON ri.inventory_item_id = o.requested_item_id
           JOIN cs2_items rc ON rc.item_id = ri.item_id
           WHERE o.sender_id = %s OR o.receiver_id = %s
           ORDER BY o.created_at DESC""",
        (me, me),
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()

    for r in rows:
        r["fair"] = trade_fairness(r["offered_value"], r["requested_value"])

    received = [r for r in rows if r["status"] == "pending" and r["receiver_id"] == me]
    sent = [r for r in rows if r["status"] == "pending" and r["sender_id"] == me]
    history = [r for r in rows if r["status"] != "pending"]
    return render_template("trades.html", received=received, sent=sent, history=history, me=me)


@app.route("/trade/<int:offer_id>/accept", methods=["POST"])
@login_required
def trade_accept(offer_id):
    me = session["user_id"]
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # Only the receiver can accept, and only while the offer is still pending
        cursor.execute(
            """SELECT trade_offer_id, sender_id, receiver_id, offered_item_id, requested_item_id
               FROM trade_offers
               WHERE trade_offer_id = %s AND receiver_id = %s AND status = 'pending'
               FOR UPDATE""",
            (offer_id, me),
        )
        offer = cursor.fetchone()
        if not offer:
            conn.rollback()
            flash("This offer is no longer pending.")
            return redirect(url_for("trades"))

        cursor.execute(
            """SELECT inventory_item_id, user_id, status FROM inventory_items
               WHERE inventory_item_id IN (%s, %s)
               ORDER BY inventory_item_id FOR UPDATE""",
            (offer["offered_item_id"], offer["requested_item_id"]),
        )
        items = {r["inventory_item_id"]: r for r in cursor.fetchall()}
        offered = items.get(offer["offered_item_id"])
        requested = items.get(offer["requested_item_id"])

        # Both users must still own their item and both items must still be free to trade
        valid = bool(
            offered and requested
            and offered["user_id"] == offer["sender_id"] and offered["status"] == "in_trade"
            and requested["user_id"] == me and requested["status"] == "available"
        )
        if not valid:
            cursor.execute(
                "UPDATE trade_offers SET status = 'cancelled', responded_at = NOW() WHERE trade_offer_id = %s",
                (offer_id,),
            )
            release_offered_item(cursor, offer["offered_item_id"], offer["sender_id"])
            conn.commit()
            flash("This trade is no longer valid, so it was cancelled.")
            return redirect(url_for("trades"))

        # Swap the owners
        cursor.execute(
            "UPDATE inventory_items SET user_id = %s, status = 'available' WHERE inventory_item_id = %s",
            (me, offer["offered_item_id"]),
        )
        cursor.execute(
            "UPDATE inventory_items SET user_id = %s, status = 'available' WHERE inventory_item_id = %s",
            (offer["sender_id"], offer["requested_item_id"]),
        )
        cursor.execute(
            "UPDATE trade_offers SET status = 'accepted', responded_at = NOW() WHERE trade_offer_id = %s",
            (offer_id,),
        )
        cursor.execute(
            "INSERT INTO completed_trades (trade_offer_id) VALUES (%s)", (offer_id,)
        )
        conn.commit()  # both items change owner together, or nothing changes
        flash("Trade completed! The items have been swapped.")
    except Exception:
        conn.rollback()
        flash("Something went wrong. Nothing was changed.")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for("trades"))


@app.route("/trade/<int:offer_id>/reject", methods=["POST"])
@login_required
def trade_reject(offer_id):
    me = session["user_id"]
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """SELECT sender_id, offered_item_id FROM trade_offers
               WHERE trade_offer_id = %s AND receiver_id = %s AND status = 'pending'
               FOR UPDATE""",
            (offer_id, me),
        )
        offer = cursor.fetchone()
        if not offer:
            conn.rollback()
            flash("This offer is no longer pending.")
        else:
            cursor.execute(
                "UPDATE trade_offers SET status = 'rejected', responded_at = NOW() WHERE trade_offer_id = %s",
                (offer_id,),
            )
            release_offered_item(cursor, offer["offered_item_id"], offer["sender_id"])
            conn.commit()
            flash("Trade offer rejected.")
    except Exception:
        conn.rollback()
        flash("Something went wrong. Please try again.")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for("trades"))


@app.route("/trade/<int:offer_id>/cancel", methods=["POST"])
@login_required
def trade_cancel(offer_id):
    me = session["user_id"]
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """SELECT sender_id, offered_item_id FROM trade_offers
               WHERE trade_offer_id = %s AND sender_id = %s AND status = 'pending'
               FOR UPDATE""",
            (offer_id, me),
        )
        offer = cursor.fetchone()
        if not offer:
            conn.rollback()
            flash("This offer is no longer pending.")
        else:
            cursor.execute(
                "UPDATE trade_offers SET status = 'cancelled', responded_at = NOW() WHERE trade_offer_id = %s",
                (offer_id,),
            )
            release_offered_item(cursor, offer["offered_item_id"], offer["sender_id"])
            conn.commit()
            flash("Trade offer cancelled.")
    except Exception:
        conn.rollback()
        flash("Something went wrong. Please try again.")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for("trades"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)