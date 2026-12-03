
from database import get_db_connection
from werkzeug.security import generate_password_hash
from mysql.connector import IntegrityError
from getpass import getpass
import re


def create_admin():

    print("\n")
    print("=" * 45)
    print("       LUSINE ATM")
    print("       CREATE ADMIN ACCOUNT")
    print("=" * 45)

    # Get admin details
    username = input("Enter Admin Username: ").strip()
    email = input("Enter Admin Email: ").strip().lower()

    password = getpass("Enter Admin Password: ")
    confirm_password = getpass("Confirm Admin Password: ")

    # Validate required fields
    if not username or not email or not password or not confirm_password:
        print("\nERROR: All fields are required!")
        return

    # Validate username
    if len(username) < 4 or len(username) > 18 or username.isdigit():
        print("\nERROR: Admin name must be 4 to 18 characters and contain a letter!")
        return

    # Validate email
    email_pattern = r"^[\w.+-]+@[\w-]+\.[\w.-]+$"

    if not re.match(email_pattern, email):
        print("\nERROR: Please enter a valid email address!")
        return

    # Validate password
    if len(password) != 8:
        print("\nERROR: Password must be exactly 8 characters!")
        return

    if password != confirm_password:
        print("\nERROR: Passwords do not match!")
        return

    # Hash password securely
    password_hash = generate_password_hash(password)

    connection = get_db_connection()

    if connection is None:
        print("\nERROR: Database connection failed!")
        return

    cursor = None

    try:
        cursor = connection.cursor()

        # Check duplicate username or email
        cursor.execute(
            """
            SELECT admin_id
            FROM admins
            WHERE username = %s OR email = %s
            """,
            (username, email)
        )

        existing_admin = cursor.fetchone()

        if existing_admin:
            print("\nERROR: Username or email already exists!")
            return

        # The first admin is the MAIN admin. Everyone after that must be added
        # as a sub-admin from the Admin page (maximum 3).
        cursor.execute("SELECT COUNT(*) FROM admins WHERE role = 'MAIN'")
        if cursor.fetchone()[0] > 0:
            print("\nA main admin already exists.")
            print("Log in as the main admin and use  Admin Dashboard -> Sub-Admins  to add more.")
            return

        cursor.execute(
            """
            INSERT INTO admins
            (username, email, password_hash, role)
            VALUES (%s, %s, %s, 'MAIN')
            """,
            (username, email, password_hash)
        )

        connection.commit()

        print("\n" + "=" * 45)
        print("  ADMIN ACCOUNT CREATED SUCCESSFULLY!")
        print("=" * 45)
        print("Username:", username)
        print("Email:", email)
        print("Password: Securely stored")
        print("\nYou can now login to LUSINE ATM Admin Portal.")

    except IntegrityError as error:
        connection.rollback()
        print("\nERROR: Username or email already exists!")
        print("Details:", error)

    except Exception as error:
        connection.rollback()
        print("\nDATABASE ERROR:", error)

    finally:
        if cursor is not None:
            cursor.close()

        connection.close()


if __name__ == "__main__":
    create_admin()
