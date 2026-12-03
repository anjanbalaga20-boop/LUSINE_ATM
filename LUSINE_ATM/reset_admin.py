from database import get_db_connection
from werkzeug.security import generate_password_hash, check_password_hash
from getpass import getpass

def reset_admin():
    print("===== RESET ADMIN DETAILS =====")

    admin_id = input("Enter Admin ID: ").strip()
    username = input("Enter New Username: ").strip()
    email = input("Enter New Email: ").strip().lower()
    password = getpass("Enter New Password: ")
    confirm = getpass("Confirm New Password: ")

    if not all([admin_id, username, email, password]):
        print("All fields are required!")
        return

    if password != confirm:
        print("Passwords do not match!")
        return

    if len(password) != 8:
        print("Password must be exactly 8 characters!")
        return

    connection = get_db_connection()
    if connection is None:
        print("Database connection failed!")
        return

    cursor = connection.cursor()

    try:
        cursor.execute(
            """
            UPDATE admins
            SET username = %s,
                email = %s,
                password_hash = %s
            WHERE admin_id = %s
            """,
            (
                username,
                email,
                generate_password_hash(password),
                admin_id
            )
        )

        if cursor.rowcount == 0:
            print("Admin ID not found!")
            connection.rollback()
        else:
            connection.commit()
            print("Admin details reset successfully!")

    except Exception as error:
        connection.rollback()
        print("Error:", error)

    finally:
        cursor.close()
        connection.close()


if __name__ == "__main__":
    reset_admin()
    