from getpass import getpass
from werkzeug.security import generate_password_hash
from database import get_db_connection

username = input("Enter existing Admin Username: ").strip()
email = input("Enter existing Admin Email: ").strip()

password = getpass("Enter New Admin Password: ")
confirm_password = getpass("Confirm New Admin Password: ")

if password != confirm_password:
    print("Error: Passwords do not match.")
    raise SystemExit

if len(password) != 8:
    print("Error: Password must be exactly 8 characters.")
    raise SystemExit

connection = get_db_connection()
cursor = connection.cursor()

try:
    hashed_password = generate_password_hash(password)

    cursor.execute(
        """
        UPDATE admins
        SET password_hash = %s
        WHERE username = %s AND email = %s
        """,
        (hashed_password, username, email)
    )

    if cursor.rowcount == 1:
        connection.commit()
        print("Admin password updated successfully!")
    else:
        connection.rollback()
        print("Admin username or email was not found.")

except Exception as error:
    connection.rollback()
    print("Error:", error)

finally:
    cursor.close()
    connection.close()