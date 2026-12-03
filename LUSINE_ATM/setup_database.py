# ==========================================================
#  LUSINE ATM  -  one-time database setup
#  Creates the database, all tables and a first admin login
#  (safe to run again and again - it never deletes anything)
# ==========================================================
import sys

import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash

import os

from config import DB_HOST, DB_USER, DB_PASSWORD, DB_NAME, DB_PORT, DB_EXTRA
from database import upgrade_admins_table

DEFAULT_ADMIN_USER = "admin"
DEFAULT_ADMIN_MAIL = "admin@lusine.com"
OLD_DEFAULT_PASS = "Admin@123"          # the old 9-character password (too long for the new 8-character rule)
DEFAULT_ADMIN_PASS = os.getenv("ADMIN_PASSWORD", "Admin@12")   # admin passwords are EXACTLY 8 characters
if len(DEFAULT_ADMIN_PASS) != 8:
    DEFAULT_ADMIN_PASS = "Admin@12"

TABLES = [
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id INT AUTO_INCREMENT PRIMARY KEY,
        full_name VARCHAR(100) NOT NULL,
        date_of_birth DATE,
        gender VARCHAR(10) NULL,
        email VARCHAR(100) NOT NULL UNIQUE,
        mobile VARCHAR(15) NOT NULL UNIQUE,
        address VARCHAR(255),
        password_hash VARCHAR(255),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS bank_accounts (
        account_id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL UNIQUE,
        account_number VARCHAR(20) NOT NULL UNIQUE,
        card_number VARCHAR(20) NOT NULL UNIQUE,
        pin_hash VARCHAR(255) NOT NULL,
        balance DECIMAL(12,2) DEFAULT 0.00,
        account_status VARCHAR(20) DEFAULT 'ACTIVE',
        FOREIGN KEY (user_id) REFERENCES users(user_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS transactions (
        transaction_id INT AUTO_INCREMENT PRIMARY KEY,
        account_id INT NOT NULL,
        transaction_type ENUM('DEPOSIT', 'WITHDRAWAL') NOT NULL,
        amount DECIMAL(12,2) NOT NULL,
        balance_after DECIMAL(12,2) NOT NULL,
        transaction_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (account_id) REFERENCES bank_accounts(account_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS admins (
        admin_id INT AUTO_INCREMENT PRIMARY KEY,
        username VARCHAR(50) NOT NULL UNIQUE,
        email VARCHAR(100) NOT NULL UNIQUE,
        password_hash VARCHAR(255) NOT NULL,
        role VARCHAR(10) NOT NULL DEFAULT 'SUB',
        full_name VARCHAR(100) NULL,
        mobile VARCHAR(15) NULL,
        created_by INT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS login_activity (
        activity_id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT,
        login_status ENUM('SUCCESS', 'FAILED', 'LOGOUT') NOT NULL,
        login_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(user_id)
    )
    """,
]


def main():
    print("\n[1/3] Connecting to MySQL ...")
    try:
        connection = mysql.connector.connect(
            host=DB_HOST, user=DB_USER, password=DB_PASSWORD, port=DB_PORT, **DB_EXTRA
        )
    except mysql.connector.Error as error:
        print("\nERROR: Could not connect to MySQL.")
        print("  -> Is MySQL running?  (Win + R -> services.msc -> start MySQL)")
        print("  -> Is DB_PASSWORD in the .env file your MySQL password?")
        print("\nDetails:", error)
        return 1

    cursor = connection.cursor()

    try:
        print("[2/3] Preparing database '%s' and tables ..." % DB_NAME)
        try:
            cursor.execute("CREATE DATABASE IF NOT EXISTS `%s`" % DB_NAME)
        except mysql.connector.Error:
            pass  # hosting services create the database for you
        cursor.execute("USE `%s`" % DB_NAME)
        for statement in TABLES:
            cursor.execute(statement)
        connection.commit()

        # Older databases: add the new gender column (safe to run again)
        cursor.execute("SHOW COLUMNS FROM users LIKE 'gender'")
        if cursor.fetchone() is None:
            cursor.execute("ALTER TABLE users ADD COLUMN gender VARCHAR(10) NULL")
            connection.commit()
            print("  Added the new 'gender' column to the users table.")

        print("[3/3] Checking admin login ...")
        upgrade_admins_table(connection)     # older databases: add sub-admin columns
        cursor.execute("SELECT COUNT(*) FROM admins")
        if cursor.fetchone()[0] == 0:
            cursor.execute(
                "INSERT INTO admins (username, email, password_hash, role, full_name) "
                "VALUES (%s, %s, %s, 'MAIN', 'MAIN ADMIN')",
                (DEFAULT_ADMIN_USER, DEFAULT_ADMIN_MAIL,
                 generate_password_hash(DEFAULT_ADMIN_PASS)),
            )
            connection.commit()
            print("\n  ADMIN LOGIN CREATED")
            print("  Username : %s" % DEFAULT_ADMIN_USER)
            print("  Password : %s" % DEFAULT_ADMIN_PASS)
            print("  (log in on the normal login page: type the admin name in the card box)")
        else:
            # Older database: the main admin still has the old 9-character default password.
            # Move it to the new 8-character one so the admin can log in on the common login page.
            cursor.execute("SELECT admin_id, password_hash FROM admins WHERE role = 'MAIN' LIMIT 1")
            main = cursor.fetchone()
            if main and check_password_hash(main[1], OLD_DEFAULT_PASS):
                cursor.execute("UPDATE admins SET password_hash = %s WHERE admin_id = %s",
                               (generate_password_hash(DEFAULT_ADMIN_PASS), main[0]))
                connection.commit()
                print("  Main admin password changed to the new 8-character default: %s" % DEFAULT_ADMIN_PASS)
            else:
                print("  Admin login already exists - nothing changed.")

        print("\nDatabase is ready.\n")
        return 0

    except mysql.connector.Error as error:
        connection.rollback()
        print("\nDATABASE ERROR:", error)
        return 1

    finally:
        cursor.close()
        connection.close()


if __name__ == "__main__":
    sys.exit(main())
