# ==========================================================
#  LUSINE ATM  -  Flask application
#  Designed & built by Anjan Kumar Balaga (AK)
# ==========================================================

from datetime import date
import re
from decimal import Decimal, InvalidOperation
from functools import wraps
from time import time
import secrets
import hmac

from flask import (
    Flask, render_template, request, redirect, url_for, session, flash
)
from mysql.connector import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from config import SECRET_KEY
from database import get_db_connection, upgrade_admins_table
from translations import get_translations, SUPPORTED_LANGUAGES

app = Flask(__name__)
app.secret_key = SECRET_KEY

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

import os as _os
if _os.getenv("PRODUCTION") == "1":
    app.config["SESSION_COOKIE_SECURE"] = True  # online (https) only
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # host sits behind a proxy


# ==========================================================
#  TEMPLATE HELPERS
# ==========================================================

@app.context_processor
def inject_globals():
    """Make translations (t) and the current language available everywhere."""
    lang = session.get("language", "en")
    return {"t": get_translations(lang), "lang": lang}


def _to_datetime(value):
    from datetime import datetime, date
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


@app.template_filter("fdate")
def format_date(value):
    """12 Aug 2026  (or a dash when empty)."""
    dt = _to_datetime(value)
    return dt.strftime("%d %b %Y") if dt else "—"


@app.template_filter("fdatetime")
def format_datetime(value):
    """12 Aug 2026, 05:30 PM  (or empty)."""
    dt = _to_datetime(value)
    return dt.strftime("%d %b %Y, %I:%M %p") if dt else ""



@app.after_request
def no_cache(response):
    """Stop the browser 'Back' button from showing old banking pages."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


# ==========================================================
#  CSRF PROTECTION  (every POST form must carry the hidden token)
# ==========================================================

def csrf_token():
    token = session.get("_csrf")
    if not token:
        token = secrets.token_hex(16)
        session["_csrf"] = token
    return token


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def csrf_protect():
    if request.method != "POST":
        return None
    sent = request.form.get("csrf_token", "").encode("utf-8")
    expected = session.get("_csrf", "").encode("utf-8")
    if not sent or not expected or not hmac.compare_digest(sent, expected):
        flash("Your page expired. Please try again.", "error")
        return redirect(url_for("home"))
    return None


# ==========================================================
#  LOGIN LOCKOUT  (stops someone trying all 10,000 PINs)
#  5 wrong tries on one card / admin name -> locked for 10 minutes
# ==========================================================

LOGIN_MAX_FAILS = 5
LOGIN_LOCK_SECONDS = 600
_login_fails = {}      # identity -> [fail_count, time_of_last_fail]


def login_lock_minutes(identity):
    """Minutes still locked (0 = not locked)."""
    record = _login_fails.get(identity.lower())
    if not record:
        return 0
    count, last = record
    waited = time() - last
    if waited >= LOGIN_LOCK_SECONDS:
        _login_fails.pop(identity.lower(), None)
        return 0
    if count >= LOGIN_MAX_FAILS:
        return int((LOGIN_LOCK_SECONDS - waited) // 60) + 1
    return 0


def record_login_fail(identity):
    key = identity.lower()
    count = _login_fails.get(key, [0, 0])[0] + 1
    _login_fails[key] = [count, time()]


def clear_login_fails(identity):
    _login_fails.pop(identity.lower(), None)


# ==========================================================
#  ATM PIN SECURITY
#  Every sensitive operation must be unlocked with the ATM PIN.
# ==========================================================

PIN_ACCESS_TIMEOUT = 120      # seconds a verified PIN stays valid
MAX_PIN_ATTEMPTS = 3          # wrong PINs allowed before auto-logout

OPERATION_LABELS = {
    "balance": "Check Balance",
    "deposit": "Deposit Money",
    "withdraw": "Withdraw Money",
    "statement": "Account Statement",
    "change_pin": "Change PIN",
}


def clear_pin_verification():
    session.pop("pin_verified_for", None)
    session.pop("pin_verified_time", None)


def require_atm_pin(operation):
    def decorator(view_function):
        @wraps(view_function)
        def wrapper(*args, **kwargs):

            if not session.get("user_id"):
                return redirect(url_for("login"))

            verified_operation = session.get("pin_verified_for")
            verified_time = session.get("pin_verified_time", 0)

            if time() - verified_time > PIN_ACCESS_TIMEOUT:
                clear_pin_verification()
                verified_operation = None

            if verified_operation != operation:
                return redirect(url_for("verify_atm_pin", operation=operation))

            return view_function(*args, **kwargs)

        return wrapper
    return decorator


def parse_amount(raw_value):
    """Return a valid Decimal amount (max 2 decimals, 0 < x <= 10 lakh) or None."""
    try:
        amount = Decimal(str(raw_value).strip())
        if (not amount.is_finite()
                or amount <= 0
                or amount > Decimal("1000000.00")
                or amount.as_tuple().exponent < -2):
            return None
        return amount.quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return None


# ---------- ATM cash rules ----------
WITHDRAW_MIN = 100            # smallest withdrawal
WITHDRAW_MAX = 10000          # limit per withdrawal
NOTE_STEP = 100               # the ATM pays in notes of 100 / 200 / 500, so multiples of 100
DEPOSIT_MAX = 1000000         # largest single deposit
NOTE_COUNT_MAX = 10000        # largest number of notes of one kind


def popup(title, message, icon="⚠️"):
    """A big pop-up in the middle of the screen (see base.html)."""
    flash(f"{icon}|{title}|{message}", "popup")


def parse_whole_rupees(raw_value):
    """'1500' -> 1500.  Anything else (decimals, letters, spaces inside, 1e3 ...) -> None."""
    text = str(raw_value or "").strip()
    if not text.isascii() or not text.isdigit() or len(text) > 9:
        return None
    return int(text)


def parse_note_count(raw_value):
    """Number of notes: blank counts as 0. Returns None when invalid."""
    text = str(raw_value or "").strip()
    if text == "":
        return 0
    if not text.isascii() or not text.isdigit() or len(text) > 6:
        return None
    value = int(text)
    return value if value <= NOTE_COUNT_MAX else None


def rupees(value):
    return f"{int(value):,}"


def money(value):
    return f"{Decimal(value):,.2f}"


# ==========================================================
#  AGE RULE  +  GENDER  (new)
# ==========================================================

MIN_AGE = 18                       # only 18 and above can open a bank account
VALID_GENDERS = ("MALE", "FEMALE")


def calculate_age(born, today=None):
    """Age in full years on `today`."""
    today = today or date.today()
    years = today.year - born.year
    if (today.month, today.day) < (born.month, born.day):
        years -= 1
    return years


def ensure_gender_column():
    """Adds users.gender to an OLD database automatically (runs once, harmless after)."""
    connection = get_db_connection()
    if connection is None:
        return
    cursor = connection.cursor()
    try:
        cursor.execute("SHOW COLUMNS FROM users LIKE 'gender'")
        if cursor.fetchone() is None:
            cursor.execute("ALTER TABLE users ADD COLUMN gender VARCHAR(10) NULL")
            connection.commit()
            print("Database updated: added users.gender column.")
    except Exception as error:
        print("Gender column check skipped:", repr(error))
    finally:
        cursor.close()
        connection.close()


ensure_gender_column()


def ensure_admin_columns():
    """Adds the sub-admin columns to an OLD database automatically (harmless after)."""
    connection = get_db_connection()
    if connection is None:
        return
    try:
        upgrade_admins_table(connection)
    except Exception as error:
        print("Admin columns check skipped:", repr(error))
    finally:
        connection.close()


ensure_admin_columns()


# ==========================================================
#  HOME
# ==========================================================

@app.route("/")
def home():
    if session.get("admin_id"):
        return redirect(url_for("admin_dashboard"))
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


# ==========================================================
#  CUSTOMER SIGNUP
# ==========================================================

@app.route("/signup", methods=["GET", "POST"])
def signup():

    if request.method == "POST":

        name = " ".join(request.form.get("full_name", "").split()).upper()
        dob = request.form.get("date_of_birth") or None
        gender = request.form.get("gender", "").strip().upper()
        email = request.form.get("email", "").strip().lower()
        mobile = request.form.get("mobile", "").strip()
        address = request.form.get("address", "").strip()
        pin = request.form.get("pin", "").strip()
        confirm_pin = request.form.get("confirm_pin", "").strip()

        if not all([name, email, mobile, pin, confirm_pin]):
            flash("Please fill all required fields.", "error")
            return redirect(url_for("signup"))

        if "@" not in email or "." not in email.split("@")[-1]:
            flash("Please enter a valid email address.", "error")
            return redirect(url_for("signup"))

        if not mobile.isdigit() or len(mobile) != 10:
            flash("Mobile number must contain 10 digits.", "error")
            return redirect(url_for("signup"))

        if not pin.isdigit() or len(pin) != 4:
            flash("ATM PIN must contain exactly 4 digits.", "error")
            return redirect(url_for("signup"))

        if pin != confirm_pin:
            flash("PINs do not match.", "error")
            return redirect(url_for("signup"))

        if gender not in VALID_GENDERS:
            flash("Please select your gender (Male or Female).", "error")
            return redirect(url_for("signup"))

        if not dob:
            flash("Please select your date of birth.", "error")
            return redirect(url_for("signup"))

        try:
            born = date.fromisoformat(dob)
        except ValueError:
            flash("Please select a valid date of birth.", "error")
            return redirect(url_for("signup"))

        if born > date.today():
            flash("Date of birth cannot be in the future.", "error")
            return redirect(url_for("signup"))

        if calculate_age(born) < MIN_AGE:
            flash("Sorry, only people aged 18 and above can open a bank account.", "error")
            return redirect(url_for("signup"))

        connection = get_db_connection()

        if connection is None:
            flash("Database connection failed.", "error")
            return redirect(url_for("signup"))

        cursor = connection.cursor(dictionary=True)

        try:
            cursor.execute(
                "SELECT email, mobile FROM users WHERE email = %s OR mobile = %s",
                (email, mobile)
            )
            existing = cursor.fetchone()

            if existing:
                if existing["email"] == email:
                    flash("This email address is already registered.", "error")
                else:
                    flash("This mobile number is already registered.", "error")
                return redirect(url_for("signup"))

            pin_hash = generate_password_hash(pin)

            cursor.execute(
                """
                INSERT INTO users (full_name, date_of_birth, gender, email, mobile, address)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (name, dob, gender, email, mobile, address)
            )
            user_id = cursor.lastrowid

            # Unique 12-digit account number and card number
            while True:
                account_number = str(secrets.randbelow(900000000000) + 100000000000)
                card_number = str(secrets.randbelow(900000000000) + 100000000000)

                cursor.execute(
                    """
                    SELECT account_id FROM bank_accounts
                    WHERE account_number = %s OR card_number = %s
                    """,
                    (account_number, card_number)
                )
                if cursor.fetchone() is None:
                    break

            cursor.execute(
                """
                INSERT INTO bank_accounts
                (user_id, account_number, card_number, pin_hash, balance, account_status)
                VALUES (%s, %s, %s, %s, %s, 'PENDING')
                """,
                (user_id, account_number, card_number, pin_hash, Decimal("0.00"))
            )

            connection.commit()

            # Show the card on a dedicated big "card created" page
            session["new_account"] = {
                "name": name,
                "card_number": card_number,
                "account_number": account_number,
            }

            return redirect(url_for("signup_success"))

        except IntegrityError as error:
            connection.rollback()
            print("Signup Duplicate Error:", error)
            flash("Email or mobile number already exists. Please check your details.", "error")
            return redirect(url_for("signup"))

        except Exception as error:
            connection.rollback()
            print("FULL SIGNUP ERROR:", repr(error))
            flash("Registration failed due to a database error.", "error")
            return redirect(url_for("signup"))

        finally:
            cursor.close()
            connection.close()

    return render_template("signup.html")


@app.route("/signup-success")
def signup_success():
    data = session.get("new_account")
    if not data:
        return redirect(url_for("login"))
    return render_template("signup_success.html", **data)


# ==========================================================
#  CUSTOMER LOGIN
# ==========================================================

# ==========================================================
#  ONE LOGIN PAGE FOR EVERYBODY
#   - customer : 12-digit ATM card number  +  4-digit PIN
#   - admin    : admin NAME (max 18 characters)  +  8-character password
#  The first box decides: digits only -> customer, a name -> admin.
# ==========================================================

CARD_LENGTH = 12          # customer card number
NAME_MAX = 18             # admin name typed in the card box
PIN_LENGTH = 4            # customer PIN
ADMIN_PASSWORD_LENGTH = 8 # admin password


def is_admin_name(identity):
    """True when the text in the card box matches an admin name in the database."""
    if not identity or identity.isdigit() or len(identity) > NAME_MAX:
        return False
    connection = get_db_connection()
    if connection is None:
        return False
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT 1 FROM admins WHERE username = %s", (identity,))
        return cursor.fetchone() is not None
    except Exception as error:
        print("ADMIN NAME CHECK ERROR:", repr(error))
        return False
    finally:
        cursor.close()
        connection.close()


@app.route("/api/identity")
def api_identity():
    """The login page asks this when the person leaves the first box."""
    identity = request.args.get("name", "").strip()
    admin = is_admin_name(identity)
    return {"role": "admin" if admin else "user"}


def admin_sign_in(identity, password):
    """Check an admin name + password. Returns a redirect response."""
    if len(password) != ADMIN_PASSWORD_LENGTH:
        flash(f"Admin password must be exactly {ADMIN_PASSWORD_LENGTH} characters.", "error")
        return redirect(url_for("login"))

    connection = get_db_connection()
    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("login"))

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("SELECT * FROM admins WHERE username = %s", (identity,))
        admin = cursor.fetchone()

        if admin and check_password_hash(admin["password_hash"], password):
            session.clear()
            session["admin_id"] = admin["admin_id"]
            session["admin_username"] = admin["username"]
            session["admin_role"] = admin.get("role") or "SUB"
            clear_login_fails(identity)
            return redirect(url_for("admin_dashboard"))

        record_login_fail(identity)
        flash("Invalid admin name or password.", "error")
    except Exception as error:
        print("ADMIN LOGIN ERROR:", repr(error))
        flash("Login failed due to a system error.", "error")
    finally:
        cursor.close()
        connection.close()
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():

    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    if session.get("admin_id"):
        return redirect(url_for("admin_dashboard"))

    if request.method == "GET":
        session.pop("new_account", None)

    if request.method == "POST":

        identity = request.form.get("card_number", "").strip()
        secret = request.form.get("pin", "")

        if not identity or not secret:
            flash("Please fill in both boxes.", "error")
            return redirect(url_for("login"))

        wait = login_lock_minutes(identity)
        if wait:
            flash(f"Too many wrong attempts. For security this login is locked. "
                  f"Please try again in about {wait} minute(s).", "error")
            return redirect(url_for("login"))

        # ---------- a NAME was typed  ->  admin login ----------
        if not identity.isdigit():
            if len(identity) > NAME_MAX:
                flash(f"Admin name can be at most {NAME_MAX} characters.", "error")
                return redirect(url_for("login"))
            if not is_admin_name(identity):
                flash("This name is not an administrator. Customers must enter their "
                      f"{CARD_LENGTH}-digit ATM card number.", "error")
                return redirect(url_for("login"))
            return admin_sign_in(identity, secret)

        # ---------- only digits  ->  customer login ----------
        card_number = identity
        pin = secret.strip()

        if len(card_number) != CARD_LENGTH:
            flash(f"ATM card number must contain exactly {CARD_LENGTH} digits.", "error")
            return redirect(url_for("login"))

        if not pin.isdigit() or len(pin) != PIN_LENGTH:
            flash(f"ATM PIN must contain exactly {PIN_LENGTH} digits.", "error")
            return redirect(url_for("login"))

        connection = get_db_connection()

        if connection is None:
            flash("Database connection failed.", "error")
            return redirect(url_for("login"))

        cursor = connection.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT b.account_id, b.user_id, b.account_number, b.card_number,
                       b.pin_hash, b.account_status, u.full_name, u.gender
                FROM bank_accounts b
                JOIN users u ON b.user_id = u.user_id
                WHERE b.card_number = %s
                """,
                (card_number,)
            )
            account = cursor.fetchone()

            if not account:
                cursor.execute(
                    "INSERT INTO login_activity (user_id, login_status) VALUES (NULL, 'FAILED')"
                )
                connection.commit()
                record_login_fail(card_number)
                flash("Invalid ATM card number or PIN.", "error")
                return redirect(url_for("login"))

            if account["account_status"] != "ACTIVE":
                cursor.execute(
                    "INSERT INTO login_activity (user_id, login_status) VALUES (%s, 'FAILED')",
                    (account["user_id"],)
                )
                connection.commit()

                if account["account_status"] == "PENDING":
                    flash("Your account is waiting for admin approval.", "error")
                elif account["account_status"] == "SUSPENDED":
                    flash("Your account is SUSPENDED (frozen). Please contact the bank admin.", "error")
                else:
                    flash("Your account is INACTIVE. Please contact the bank admin.", "error")
                return redirect(url_for("login"))

            if not check_password_hash(account["pin_hash"], pin):
                cursor.execute(
                    "INSERT INTO login_activity (user_id, login_status) VALUES (%s, 'FAILED')",
                    (account["user_id"],)
                )
                connection.commit()
                record_login_fail(card_number)
                flash("Incorrect ATM PIN.", "error")
                return redirect(url_for("login"))

            cursor.execute(
                "INSERT INTO login_activity (user_id, login_status) VALUES (%s, 'SUCCESS')",
                (account["user_id"],)
            )
            connection.commit()

            clear_login_fails(card_number)
            session.clear()
            session["user_id"] = account["user_id"]
            session["account_id"] = account["account_id"]
            session["account_number"] = account["account_number"]
            session["customer_name"] = (account["full_name"] or "").upper()
            session["gender"] = (account.get("gender") or "").upper() or None

            return redirect(url_for("language"))

        except Exception as error:
            connection.rollback()
            print("CUSTOMER LOGIN ERROR:", repr(error))
            flash("Login failed due to a system error.", "error")

        finally:
            cursor.close()
            connection.close()

    return render_template("login.html")


# ==========================================================
#  VERIFY ATM PIN (before every sensitive operation)
# ==========================================================

@app.route("/verify-pin/<operation>", methods=["GET", "POST"])
def verify_atm_pin(operation):

    if operation not in OPERATION_LABELS:
        return redirect(url_for("dashboard"))

    if not session.get("user_id"):
        return redirect(url_for("login"))

    if request.method == "POST":

        pin = request.form.get("pin", "").strip()

        if not pin.isdigit() or len(pin) != 4:
            flash("Please enter a valid 4-digit PIN.", "error")
            return redirect(url_for("verify_atm_pin", operation=operation))

        connection = get_db_connection()

        if connection is None:
            flash("Database connection failed.", "error")
            return redirect(url_for("dashboard"))

        cursor = connection.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT pin_hash, account_status FROM bank_accounts
                WHERE account_id = %s AND user_id = %s
                """,
                (session["account_id"], session["user_id"])
            )
            account = cursor.fetchone()

            if not account:
                flash("Bank account not found.", "error")
                return redirect(url_for("dashboard"))

            if account["account_status"] != "ACTIVE":
                flash("Your account is not active.", "error")
                return redirect(url_for("dashboard"))

            if check_password_hash(account["pin_hash"], pin):
                session["pin_verified_for"] = operation
                session["pin_verified_time"] = time()
                session.pop("pin_attempts", None)
                return redirect(url_for(operation))

            attempts = session.get("pin_attempts", 0) + 1
            session["pin_attempts"] = attempts

            if attempts >= MAX_PIN_ATTEMPTS:
                session.clear()
                flash("Too many wrong PIN attempts. You have been logged out for security.", "error")
                return redirect(url_for("login"))

            left = MAX_PIN_ATTEMPTS - attempts
            flash(f"Incorrect ATM PIN. {left} attempt(s) left.", "error")

        except Exception as error:
            print("PIN VERIFICATION ERROR:", repr(error))
            flash("PIN verification failed.", "error")

        finally:
            cursor.close()
            connection.close()

    return render_template(
        "verify_pin.html",
        operation=operation,
        operation_label=OPERATION_LABELS[operation]
    )


# ==========================================================
#  ADMIN LOGIN / LOGOUT
# ==========================================================

@app.before_request
def drop_deleted_admin():
    """If the main admin deletes a sub-admin, that person is logged out immediately."""
    if not session.get("admin_id") or request.endpoint in (None, "static", "admin_logout"):
        return None
    connection = get_db_connection()
    if connection is None:
        return None
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT role FROM admins WHERE admin_id = %s", (session["admin_id"],))
        row = cursor.fetchone()
    finally:
        cursor.close()
        connection.close()
    if row is None:
        session.clear()
        flash("This admin account has been removed.", "error")
        return redirect(url_for("login"))
    session["admin_role"] = row[0]
    return None


@app.route("/admin-login")
def admin_login():
    """Old link - admins now use the one common login page."""
    return redirect(url_for("login"))


@app.route("/admin/logout")
def admin_logout():
    if not session.get("admin_id"):
        return redirect(url_for("login"))

    session.clear()
    flash("Admin logged out successfully.", "success")
    return redirect(url_for("login"))


# ==========================================================
#  ADMIN DASHBOARD  (now shows balances)
# ==========================================================

@app.route("/admin/dashboard")
def admin_dashboard():

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("login"))

    cursor = connection.cursor(dictionary=True)

    try:
        # Every customer with ALL their details
        cursor.execute(
            """
            SELECT u.user_id, u.full_name, u.gender, u.email, u.mobile, u.date_of_birth,
                   u.address, u.created_at,
                   b.account_id, b.account_number, b.card_number,
                   b.balance, b.account_status
            FROM users u
            JOIN bank_accounts b ON u.user_id = b.user_id
            ORDER BY u.user_id DESC
            """
        )
        all_customers = cursor.fetchall()

        active_customers = [c for c in all_customers if c["account_status"] != "PENDING"]
        pending_customers = [c for c in all_customers if c["account_status"] == "PENDING"]

        cursor.execute(
            """
            SELECT u.full_name, u.email, u.mobile, b.account_number,
                   l.login_status, l.login_time
            FROM login_activity l
            JOIN users u ON l.user_id = u.user_id
            LEFT JOIN bank_accounts b ON b.user_id = u.user_id
            WHERE l.login_status = 'SUCCESS'
            ORDER BY l.activity_id DESC
            LIMIT 300
            """
        )
        success_logins = cursor.fetchall()

        cursor.execute(
            "SELECT COUNT(*) AS total FROM login_activity WHERE login_status = 'SUCCESS'"
        )
        total_logins = cursor.fetchone()["total"]

        total_balance = sum((c["balance"] or 0) for c in active_customers)

        return render_template(
            "admin_dashboard.html",
            total_users=len(all_customers),
            total_logins=total_logins,
            active_accounts=len(active_customers),
            pending_accounts=len(pending_customers),
            total_balance=total_balance,
            all_customers=all_customers,
            active_customers=active_customers,
            pending_customers=pending_customers,
            success_logins=success_logins,
            is_main_admin=(session.get("admin_role") == "MAIN")
        )

    finally:
        cursor.close()
        connection.close()


# ==========================================================
#  SUB-ADMINS  (only the MAIN admin; at most 3 sub-admins)
# ==========================================================

MAX_SUB_ADMINS = 3
EMAIL_PATTERN = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")


def main_admin_required():
    """Returns a redirect if the person is not the logged-in MAIN admin, else None."""
    if not session.get("admin_id"):
        return redirect(url_for("login"))
    if session.get("admin_role") != "MAIN":
        flash("Only the main admin can manage sub-admins.", "error")
        return redirect(url_for("admin_dashboard"))
    return None


@app.route("/admin/sub-admins", methods=["GET", "POST"])
def sub_admins():

    blocked = main_admin_required()
    if blocked:
        return blocked

    connection = get_db_connection()
    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("admin_dashboard"))

    cursor = connection.cursor(dictionary=True)
    form = {}

    try:
        if request.method == "POST":
            form = {
                "full_name": request.form.get("full_name", "").strip().upper(),
                "username": request.form.get("username", "").strip(),
                "email": request.form.get("email", "").strip().lower(),
                "mobile": request.form.get("mobile", "").strip(),
            }
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")

            error = None
            if not all([form["full_name"], form["username"], form["email"],
                        form["mobile"], password, confirm]):
                error = "All fields are required."
            elif (len(form["username"]) < 4 or len(form["username"]) > NAME_MAX
                  or not re.match(r"^[A-Za-z0-9_. -]+$", form["username"])
                  or form["username"].isdigit()):
                error = (f"Admin name needs 4 to {NAME_MAX} characters (letters, numbers, spaces, _ . - only) "
                         "and must contain at least one letter.")
            elif not EMAIL_PATTERN.match(form["email"]):
                error = "Please enter a valid email address."
            elif not re.match(r"^[0-9]{10}$", form["mobile"]):
                error = "Mobile number must be exactly 10 digits."
            elif len(password) != ADMIN_PASSWORD_LENGTH:
                error = f"Admin password must be exactly {ADMIN_PASSWORD_LENGTH} characters."
            elif password != confirm:
                error = "Passwords do not match."

            if error:
                flash(error, "error")
            else:
                # lock the current sub-admins so two clicks cannot slip past the limit
                cursor.execute("SELECT admin_id FROM admins WHERE role = 'SUB' FOR UPDATE")
                if len(cursor.fetchall()) >= MAX_SUB_ADMINS:
                    connection.rollback()
                    flash("You already have %d sub-admins. Delete one to add another." % MAX_SUB_ADMINS, "error")
                else:
                    try:
                        cursor.execute(
                            """
                            INSERT INTO admins
                            (username, email, password_hash, role, full_name, mobile, created_by)
                            VALUES (%s, %s, %s, 'SUB', %s, %s, %s)
                            """,
                            (form["username"], form["email"], generate_password_hash(password),
                             form["full_name"], form["mobile"], session["admin_id"])
                        )
                        connection.commit()
                        flash("Sub-admin '%s' added successfully." % form["username"], "success")
                        return redirect(url_for("sub_admins"))
                    except IntegrityError:
                        connection.rollback()
                        flash("That username or email is already used by another admin.", "error")

        cursor.execute(
            """
            SELECT admin_id, username, email, full_name, mobile, role, created_at
            FROM admins
            ORDER BY (role = 'MAIN') DESC, admin_id ASC
            """
        )
        admins = cursor.fetchall()
        subs = [a for a in admins if a["role"] != "MAIN"]

        return render_template(
            "admin_sub_admins.html",
            admins=admins,
            sub_count=len(subs),
            max_subs=MAX_SUB_ADMINS,
            form=form
        )

    except Exception as error:
        connection.rollback()
        print("SUB-ADMIN ERROR:", repr(error))
        flash("Something went wrong.", "error")
        return redirect(url_for("admin_dashboard"))

    finally:
        cursor.close()
        connection.close()


@app.route("/admin/sub-admins/delete/<int:admin_id>", methods=["POST"])
def delete_sub_admin(admin_id):

    blocked = main_admin_required()
    if blocked:
        return blocked

    connection = get_db_connection()
    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("sub_admins"))

    cursor = connection.cursor()

    try:
        # role = 'SUB' in the query means the main admin can never be deleted this way
        cursor.execute("DELETE FROM admins WHERE admin_id = %s AND role = 'SUB'", (admin_id,))
        if cursor.rowcount == 1:
            connection.commit()
            flash("Sub-admin deleted. They can no longer log in.", "success")
        else:
            connection.rollback()
            flash("Sub-admin not found.", "error")

    except Exception as error:
        connection.rollback()
        print("SUB-ADMIN DELETE ERROR:", repr(error))
        flash("Unable to delete sub-admin.", "error")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("sub_admins"))


# ==========================================================
#  ADMIN CUSTOMERS / APPROVE / REJECT / DELETE
# ==========================================================

@app.route("/admin/customers")
def admin_customers():

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("admin_dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT u.user_id, u.full_name, u.gender, u.email, u.mobile, u.date_of_birth,
                   u.address, u.created_at,
                   b.account_id, b.account_number, b.card_number,
                   b.balance, b.account_status
            FROM users u
            JOIN bank_accounts b ON u.user_id = b.user_id
            ORDER BY u.user_id DESC
            """
        )
        all_customers = cursor.fetchall()

        pending_customers = [c for c in all_customers if c["account_status"] == "PENDING"]
        active_customers = [c for c in all_customers if c["account_status"] != "PENDING"]

        return render_template(
            "customers.html",
            pending_customers=pending_customers,
            active_customers=active_customers
        )

    finally:
        cursor.close()
        connection.close()


def permanently_delete_customer(cursor, account_id):

    cursor.execute(
        "SELECT user_id FROM bank_accounts WHERE account_id = %s", (account_id,)
    )
    account = cursor.fetchone()

    if not account:
        return False

    user_id = account["user_id"]

    cursor.execute("DELETE FROM login_activity WHERE user_id = %s", (user_id,))
    cursor.execute("DELETE FROM transactions WHERE account_id = %s", (account_id,))
    cursor.execute("DELETE FROM bank_accounts WHERE account_id = %s", (account_id,))
    cursor.execute("DELETE FROM users WHERE user_id = %s", (user_id,))

    return True


@app.route("/admin/approve/<int:account_id>", methods=["POST"])
def approve_customer(account_id):

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute(
            """
            UPDATE bank_accounts SET account_status = 'ACTIVE'
            WHERE account_id = %s AND account_status = 'PENDING'
            """,
            (account_id,)
        )
        connection.commit()

        if cursor.rowcount:
            flash("Customer account approved!", "success")
        else:
            flash("Account not found or already processed.", "error")

    except Exception as error:
        connection.rollback()
        print("Approval Error:", error)
        flash("Unable to approve account.", "error")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("admin_customers"))


@app.route("/admin/reject/<int:account_id>", methods=["POST"])
def reject_customer(account_id):
    """Reject = remove the pending registration completely (matches the
    confirmation text) so the person can register again with the same details."""

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            "SELECT account_status FROM bank_accounts WHERE account_id = %s",
            (account_id,)
        )
        account = cursor.fetchone()

        if not account or account["account_status"] != "PENDING":
            flash("Account not found or already processed.", "error")
        elif permanently_delete_customer(cursor, account_id):
            connection.commit()
            flash("Customer registration rejected and removed.", "success")

    except Exception as error:
        connection.rollback()
        print("Rejection Error:", error)
        flash("Unable to reject account.", "error")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("admin_customers"))


@app.route("/admin/delete-customer/<int:account_id>", methods=["POST"])
def delete_customer(account_id):

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            "SELECT account_status FROM bank_accounts WHERE account_id = %s",
            (account_id,)
        )
        account = cursor.fetchone()

        if not account or account["account_status"] == "PENDING":
            flash("Only approved customers can be deleted here.", "error")
            return redirect(url_for("admin_customers"))

        if permanently_delete_customer(cursor, account_id):
            connection.commit()
            flash("Customer deleted successfully.", "success")

    except Exception as error:
        connection.rollback()
        print("CUSTOMER DELETE ERROR:", repr(error))
        flash("Unable to delete customer.", "error")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("admin_customers"))


# ==========================================================
#  ADMIN: UPDATE CUSTOMER DETAILS + CHANGE ACCOUNT STATUS
# ==========================================================

EDITABLE_STATUSES = ("ACTIVE", "SUSPENDED", "INACTIVE")


@app.route("/admin/customer/<int:account_id>/edit", methods=["GET", "POST"])
def edit_customer(account_id):

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()
    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("admin_customers"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT u.user_id, u.full_name, u.gender, u.email, u.mobile, u.date_of_birth,
                   u.address, b.account_id, b.account_number, b.card_number, b.account_status
            FROM users u
            JOIN bank_accounts b ON u.user_id = b.user_id
            WHERE b.account_id = %s AND b.account_status <> 'PENDING'
            """,
            (account_id,)
        )
        customer = cursor.fetchone()

        if not customer:
            flash("Approved customer not found.", "error")
            return redirect(url_for("admin_customers"))

        if request.method == "POST":

            name = " ".join(request.form.get("full_name", "").split()).upper()
            gender = request.form.get("gender", "").strip().upper()
            dob = request.form.get("date_of_birth", "").strip()
            email = request.form.get("email", "").strip().lower()
            mobile = request.form.get("mobile", "").strip()
            address = request.form.get("address", "").strip()
            status = request.form.get("account_status", "").strip().upper()

            # keep what was typed so the form is not emptied after an error
            customer.update({"full_name": name, "gender": gender, "email": email, "mobile": mobile,
                             "address": address, "account_status": status})
            try:
                customer["date_of_birth"] = date.fromisoformat(dob)
            except ValueError:
                pass

            error = None
            born = None
            try:
                born = date.fromisoformat(dob)
            except ValueError:
                pass

            if not name or len(name) < 2:
                error = "Customer name is required."
            elif gender not in VALID_GENDERS:
                error = "Please choose Male or Female."
            elif born is None:
                error = "Please select a valid date of birth."
            elif born > date.today():
                error = "Date of birth cannot be in the future."
            elif calculate_age(born) < MIN_AGE:
                error = "Customer must be 18 years or older."
            elif not EMAIL_PATTERN.match(email):
                error = "Please enter a valid email address."
            elif not re.match(r"^[0-9]{10}$", mobile):
                error = "Mobile number must contain exactly 10 digits."
            elif status not in EDITABLE_STATUSES:
                error = "Please choose a valid account status."

            if error:
                flash(error, "error")
                return render_template("edit_customer.html", c=customer, statuses=EDITABLE_STATUSES)

            cursor.execute(
                "SELECT email, mobile FROM users WHERE (email = %s OR mobile = %s) AND user_id <> %s",
                (email, mobile, customer["user_id"])
            )
            clash = cursor.fetchone()
            if clash:
                flash("This email address is already used by another customer."
                      if clash["email"] == email else
                      "This mobile number is already used by another customer.", "error")
                return render_template("edit_customer.html", c=customer, statuses=EDITABLE_STATUSES)

            cursor.execute(
                """
                UPDATE users SET full_name = %s, gender = %s, date_of_birth = %s,
                                 email = %s, mobile = %s, address = %s
                WHERE user_id = %s
                """,
                (name, gender, born, email, mobile, address, customer["user_id"])
            )
            cursor.execute(
                "UPDATE bank_accounts SET account_status = %s WHERE account_id = %s",
                (status, account_id)
            )
            connection.commit()

            flash(f"✅ Details of {name} were updated successfully.", "success")
            return redirect(url_for("admin_customers"))

        return render_template("edit_customer.html", c=customer, statuses=EDITABLE_STATUSES)

    except Exception as error:
        connection.rollback()
        print("EDIT CUSTOMER ERROR:", repr(error))
        flash("Could not update the customer.", "error")
        return redirect(url_for("admin_customers"))
    finally:
        cursor.close()
        connection.close()


@app.route("/admin/customer/<int:account_id>/status", methods=["POST"])
def set_customer_status(account_id):
    """Quick drop-down in the table: Active / Suspended / Inactive."""

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    status = request.form.get("account_status", "").strip().upper()
    if status not in EDITABLE_STATUSES:
        flash("Invalid account status.", "error")
        return redirect(url_for("admin_customers"))

    connection = get_db_connection()
    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("admin_customers"))

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            UPDATE bank_accounts SET account_status = %s
            WHERE account_id = %s AND account_status <> 'PENDING'
            """,
            (status, account_id)
        )
        connection.commit()
        flash(f"Account status changed to {status}.", "success")
    except Exception as error:
        connection.rollback()
        print("SET STATUS ERROR:", repr(error))
        flash("Could not change the status.", "error")
    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("admin_customers"))


@app.route("/admin/reset-pin/<int:account_id>", methods=["POST"])
def reset_customer_pin(account_id):
    """PINs are stored scrambled (hashed) so nobody can read them - not even the admin.
    If a customer forgets the PIN, the admin makes a NEW random 4-digit PIN here."""

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()
    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("admin_customers"))

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT u.full_name FROM bank_accounts b
            JOIN users u ON u.user_id = b.user_id
            WHERE b.account_id = %s AND b.account_status <> 'PENDING'
            """,
            (account_id,)
        )
        row = cursor.fetchone()
        if not row:
            flash("Active customer not found.", "error")
            return redirect(url_for("admin_customers"))

        new_pin = f"{secrets.randbelow(10000):04d}"
        cursor.execute(
            "UPDATE bank_accounts SET pin_hash = %s WHERE account_id = %s",
            (generate_password_hash(new_pin), account_id)
        )
        connection.commit()
        popup("PIN Reset Done",
              f"New PIN for {row['full_name'].upper()} is {new_pin}. "
              "Tell the customer now — it is not stored anywhere and will not be shown again.", "🔐")

    except Exception as error:
        connection.rollback()
        print("RESET PIN ERROR:", repr(error))
        flash("Could not reset the PIN.", "error")
    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("admin_customers"))


@app.route("/admin/login-history")
def login_history():

    if not session.get("admin_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("admin_dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT u.full_name, u.email, l.login_status, l.login_time
            FROM login_activity l
            LEFT JOIN users u ON l.user_id = u.user_id
            ORDER BY l.activity_id DESC
            LIMIT 100
            """
        )
        return render_template("login_history.html", activities=cursor.fetchall())

    finally:
        cursor.close()
        connection.close()


# ==========================================================
#  CUSTOMER: LANGUAGE + DASHBOARD
# ==========================================================

@app.route("/language", methods=["GET", "POST"])
def language():

    if not session.get("user_id"):
        return redirect(url_for("login"))

    if request.method == "POST":
        selected_language = request.form.get("language")

        if selected_language in SUPPORTED_LANGUAGES:
            session["language"] = selected_language
            return redirect(url_for("dashboard"))

        flash("Please select a valid language.", "error")

    return render_template("language.html")


@app.route("/dashboard")
def dashboard():

    if not session.get("user_id"):
        return redirect(url_for("login"))

    # Coming back to the main menu locks everything again.
    clear_pin_verification()

    account = None
    connection = get_db_connection()

    if connection:
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                SELECT u.full_name, b.account_number, b.card_number
                FROM bank_accounts b
                JOIN users u ON u.user_id = b.user_id
                WHERE b.account_id = %s AND b.user_id = %s
                """,
                (session["account_id"], session["user_id"])
            )
            account = cursor.fetchone()
        finally:
            cursor.close()
            connection.close()

    return render_template("dashboard.html", account=account)


# ==========================================================
#  CHECK BALANCE   (PIN protected)
# ==========================================================

@app.route("/balance")
@require_atm_pin("balance")
def balance():

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT balance, account_number FROM bank_accounts
            WHERE account_id = %s AND user_id = %s
            """,
            (session["account_id"], session["user_id"])
        )
        account = cursor.fetchone()

        return render_template(
            "balance.html",
            balance=account["balance"],
            account_number=account["account_number"]
        )

    finally:
        cursor.close()
        connection.close()


# ==========================================================
#  DEPOSIT   (PIN protected)
# ==========================================================

@app.route("/deposit", methods=["GET", "POST"])
@require_atm_pin("deposit")
def deposit():

    if request.method == "POST":

        amount = parse_whole_rupees(request.form.get("amount"))
        n100 = parse_note_count(request.form.get("notes_100"))
        n200 = parse_note_count(request.form.get("notes_200"))
        n500 = parse_note_count(request.form.get("notes_500"))

        # ---- 1. is the amount itself sensible? ----
        if amount is None:
            popup("Invalid Amount",
                  "Please enter the deposit amount in whole rupees using digits only "
                  "(no decimals, spaces or letters).", "❌")
            return redirect(url_for("deposit"))

        if amount < NOTE_STEP:
            popup("Amount Too Small",
                  f"The minimum deposit is ₹{rupees(NOTE_STEP)}.", "⚠️")
            return redirect(url_for("deposit"))

        if amount > DEPOSIT_MAX:
            popup("Amount Too Large",
                  f"A single deposit can be at most ₹{rupees(DEPOSIT_MAX)}.", "⚠️")
            return redirect(url_for("deposit"))

        if amount % NOTE_STEP != 0:
            popup("Invalid Deposit Amount",
                  f"₹{rupees(amount)} cannot be made with ₹100, ₹200 and ₹500 notes. "
                  "Please enter a multiple of 100 — for example 500, 1,200 or 3,000.", "❌")
            return redirect(url_for("deposit"))

        # ---- 2. are the note counts valid? ----
        if None in (n100, n200, n500):
            popup("Invalid Note Count",
                  "Enter the number of notes as whole numbers (0 or more). "
                  f"Each kind of note can be at most {rupees(NOTE_COUNT_MAX)}.", "❌")
            return redirect(url_for("deposit"))

        # ---- 3. do the notes add up to the amount? (Deposit == Total_notes) ----
        total_notes = (n100 * 100) + (n200 * 200) + (n500 * 500)

        if total_notes == 0:
            popup("No Notes Entered",
                  "Please tell us how many ₹100, ₹200 and ₹500 notes you are depositing.", "⚠️")
            return redirect(url_for("deposit"))

        if amount != total_notes:
            gap = abs(amount - total_notes)
            popup("Amount Does Not Match Notes",
                  f"You entered ₹{rupees(amount)}, but your notes add up to ₹{rupees(total_notes)} "
                  f"(₹100×{n100} + ₹200×{n200} + ₹500×{n500}). "
                  f"The difference is ₹{rupees(gap)}. Please recount your notes and try again.", "🧮")
            return redirect(url_for("deposit"))

        deposit_amount = Decimal(amount).quantize(Decimal("0.01"))

        connection = get_db_connection()

        if connection is None:
            flash("Database connection failed.", "error")
            return redirect(url_for("deposit"))

        cursor = connection.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT balance FROM bank_accounts
                WHERE account_id = %s AND user_id = %s AND account_status = 'ACTIVE'
                FOR UPDATE
                """,
                (session["account_id"], session["user_id"])
            )
            account = cursor.fetchone()

            if not account:
                connection.rollback()
                flash("Account is unavailable.", "error")
                return redirect(url_for("dashboard"))

            new_balance = account["balance"] + deposit_amount

            cursor.execute(
                "UPDATE bank_accounts SET balance = %s WHERE account_id = %s",
                (new_balance, session["account_id"])
            )

            cursor.execute(
                """
                INSERT INTO transactions
                (account_id, transaction_type, amount, balance_after)
                VALUES (%s, 'DEPOSIT', %s, %s)
                """,
                (session["account_id"], deposit_amount, new_balance)
            )
            transaction_id = cursor.lastrowid

            connection.commit()

            clear_pin_verification()      # next transaction needs the PIN again
            flash(f"✅ Notes counted and verified — ₹{rupees(amount)} deposited successfully!", "success")
            return redirect(url_for("receipt", transaction_id=transaction_id))

        except Exception as error:
            connection.rollback()
            print("Deposit Error:", repr(error))
            flash("Deposit failed.", "error")

        finally:
            cursor.close()
            connection.close()

    return render_template("deposit.html")


# ==========================================================
#  WITHDRAW   (PIN protected + insufficient-balance popup)
# ==========================================================

@app.route("/withdraw", methods=["GET", "POST"])
@require_atm_pin("withdraw")
def withdraw():

    if request.method == "GET":
        return render_template("withdraw.html")

    amount = parse_whole_rupees(request.form.get("amount"))

    # ---- rule checks (nothing is touched in the database until all pass) ----
    if amount is None:
        popup("Invalid Amount",
              "Please enter the amount in whole rupees using digits only "
              "(no decimals, spaces or letters).", "❌")
        return redirect(url_for("withdraw"))

    if amount < WITHDRAW_MIN:
        popup("Amount Too Small",
              f"The minimum withdrawal is ₹{rupees(WITHDRAW_MIN)}.", "⚠️")
        return redirect(url_for("withdraw"))

    if amount > WITHDRAW_MAX:
        popup("Limit Exceeded",
              f"You can withdraw at most ₹{rupees(WITHDRAW_MAX)} in one transaction. "
              f"Please enter an amount between ₹{rupees(WITHDRAW_MIN)} and ₹{rupees(WITHDRAW_MAX)}.", "🚫")
        return redirect(url_for("withdraw"))

    if amount % NOTE_STEP != 0:
        popup("Invalid Amount",
              f"₹{rupees(amount)} cannot be dispensed. This ATM gives cash in ₹100, ₹200 and "
              "₹500 notes, so the amount must be a multiple of 100 — "
              "for example 500, 1,200 or 3,000.", "❌")
        return redirect(url_for("withdraw"))

    withdraw_amount = Decimal(amount).quantize(Decimal("0.01"))

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT balance FROM bank_accounts
            WHERE account_id = %s AND user_id = %s AND account_status = 'ACTIVE'
            FOR UPDATE
            """,
            (session["account_id"], session["user_id"])
        )
        account = cursor.fetchone()

        if not account:
            connection.rollback()
            flash("Account is unavailable.", "error")
            return redirect(url_for("dashboard"))

        if account["balance"] < withdraw_amount:
            connection.rollback()
            # big pop-up in the middle of the screen (balance is NOT shown here)
            flash("insufficient", "insufficient")
            return redirect(url_for("withdraw"))

        new_balance = account["balance"] - withdraw_amount

        cursor.execute(
            "UPDATE bank_accounts SET balance = %s WHERE account_id = %s",
            (new_balance, session["account_id"])
        )

        cursor.execute(
            """
            INSERT INTO transactions
            (account_id, transaction_type, amount, balance_after)
            VALUES (%s, 'WITHDRAWAL', %s, %s)
            """,
            (session["account_id"], withdraw_amount, new_balance)
        )
        transaction_id = cursor.lastrowid

        connection.commit()

        clear_pin_verification()
        flash(f"₹{rupees(amount)} withdrawn successfully! Please collect your cash.", "success")
        return redirect(url_for("receipt", transaction_id=transaction_id))

    except Exception as error:
        connection.rollback()
        print("Withdrawal Error:", repr(error))
        flash("Withdrawal failed.", "error")
        return redirect(url_for("withdraw"))

    finally:
        cursor.close()
        connection.close()


# ==========================================================
#  CHANGE PIN   (PIN protected)
# ==========================================================

@app.route("/change-pin", methods=["GET", "POST"])
@require_atm_pin("change_pin")
def change_pin():

    if request.method == "POST":

        old_pin = request.form.get("old_pin", "")
        new_pin = request.form.get("new_pin", "")
        confirm_pin = request.form.get("confirm_pin", "")

        if not all([old_pin, new_pin, confirm_pin]):
            flash("Please fill all PIN fields.", "error")
            return redirect(url_for("change_pin"))

        if not new_pin.isdigit() or len(new_pin) != 4:
            flash("New PIN must contain exactly 4 digits.", "error")
            return redirect(url_for("change_pin"))

        if new_pin != confirm_pin:
            flash("New PINs do not match.", "error")
            return redirect(url_for("change_pin"))

        connection = get_db_connection()

        if connection is None:
            flash("Database connection failed.", "error")
            return redirect(url_for("dashboard"))

        cursor = connection.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT pin_hash FROM bank_accounts
                WHERE account_id = %s AND user_id = %s
                FOR UPDATE
                """,
                (session["account_id"], session["user_id"])
            )
            account = cursor.fetchone()

            if not account or not check_password_hash(account["pin_hash"], old_pin):
                connection.rollback()
                flash("Incorrect old PIN.", "error")
                return redirect(url_for("change_pin"))

            cursor.execute(
                "UPDATE bank_accounts SET pin_hash = %s WHERE account_id = %s",
                (generate_password_hash(new_pin), session["account_id"])
            )
            connection.commit()

            clear_pin_verification()
            flash("ATM PIN changed successfully!", "success")
            return redirect(url_for("dashboard"))

        except Exception as error:
            connection.rollback()
            print("PIN Change Error:", error)
            flash("PIN change failed.", "error")

        finally:
            cursor.close()
            connection.close()

    return render_template("change_pin.html")


# ==========================================================
#  RECEIPT
# ==========================================================

@app.route("/receipt/<int:transaction_id>")
def receipt(transaction_id):

    if not session.get("user_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT t.transaction_id, t.transaction_type, t.amount,
                   t.balance_after, t.transaction_date,
                   b.account_number, u.full_name
            FROM transactions t
            JOIN bank_accounts b ON t.account_id = b.account_id
            JOIN users u ON b.user_id = u.user_id
            WHERE t.transaction_id = %s AND b.user_id = %s AND b.account_id = %s
            """,
            (transaction_id, session["user_id"], session["account_id"])
        )
        transaction = cursor.fetchone()

        if not transaction:
            flash("Receipt not found.", "error")
            return redirect(url_for("dashboard"))

        return render_template("receipt.html", transaction=transaction)

    finally:
        cursor.close()
        connection.close()


# ==========================================================
#  ACCOUNT STATEMENT   (PIN protected, oldest -> newest by default)
# ==========================================================

@app.route("/statement")
@require_atm_pin("statement")
def statement():

    order = "desc" if request.args.get("order") == "desc" else "asc"
    direction = "DESC" if order == "desc" else "ASC"

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            f"""
            SELECT transaction_id, transaction_type, amount,
                   balance_after, transaction_date
            FROM transactions
            WHERE account_id = %s
            ORDER BY transaction_date {direction}, transaction_id {direction}
            """,
            (session["account_id"],)
        )
        transactions = cursor.fetchall()

        return render_template("statement.html", transactions=transactions, order=order)

    except Exception as error:
        print("STATEMENT ERROR:", repr(error))
        flash("Unable to load account statement.", "error")
        return redirect(url_for("dashboard"))

    finally:
        cursor.close()
        connection.close()


# ==========================================================
#  CUSTOMER'S OWN LOGIN HISTORY
# ==========================================================

@app.route("/my-activity")
def my_activity():

    if not session.get("user_id"):
        return redirect(url_for("login"))

    connection = get_db_connection()

    if connection is None:
        flash("Database connection failed.", "error")
        return redirect(url_for("dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT login_status, login_time FROM login_activity
            WHERE user_id = %s
            ORDER BY activity_id DESC
            LIMIT 50
            """,
            (session["user_id"],)
        )
        return render_template("my_activity.html", activities=cursor.fetchall())

    finally:
        cursor.close()
        connection.close()


# ==========================================================
#  LOGOUT
# ==========================================================

@app.route("/logout")
def logout():

    if session.get("user_id"):
        connection = get_db_connection()

        if connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "INSERT INTO login_activity (user_id, login_status) VALUES (%s, 'LOGOUT')",
                    (session["user_id"],)
                )
                connection.commit()
            finally:
                cursor.close()
                connection.close()

    session.clear()
    flash("You have logged out successfully.", "success")
    return redirect(url_for("login"))


# ==========================================================
#  RUN
# ==========================================================

if __name__ == "__main__":
    app.run(debug=False)
