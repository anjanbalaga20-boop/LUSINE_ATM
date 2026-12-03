import mysql.connector

from config import DB_HOST, DB_USER, DB_PASSWORD, DB_NAME, DB_PORT, DB_EXTRA


def get_db_connection():

    try:
        connection = mysql.connector.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            database=DB_NAME,
            **DB_EXTRA
        )

        return connection

    except mysql.connector.Error as error:

        print("Database Connection Error:", error)

        return None


def upgrade_admins_table(connection):
    """
    Makes an OLD 'admins' table ready for sub-admins (safe to run again and again).
      role        MAIN  = the one main admin   |   SUB = a sub-admin made by the main admin
      full_name, mobile, created_by = details filled in when a sub-admin is added
    If no MAIN admin exists yet, the oldest admin becomes the MAIN admin.
    """
    cursor = connection.cursor()
    try:
        wanted = [
            ("role",       "VARCHAR(10) NOT NULL DEFAULT 'SUB'"),
            ("full_name",  "VARCHAR(100) NULL"),
            ("mobile",     "VARCHAR(15) NULL"),
            ("created_by", "INT NULL"),
        ]
        for column, definition in wanted:
            cursor.execute("SHOW COLUMNS FROM admins LIKE %s", (column,))
            if cursor.fetchone() is None:
                cursor.execute("ALTER TABLE admins ADD COLUMN %s %s" % (column, definition))
                connection.commit()
                print("Database updated: added admins.%s column." % column)

        cursor.execute("SELECT COUNT(*) FROM admins WHERE role = 'MAIN'")
        if cursor.fetchone()[0] == 0:
            cursor.execute("SELECT MIN(admin_id) FROM admins")
            first = cursor.fetchone()[0]
            if first is not None:
                cursor.execute("UPDATE admins SET role = 'MAIN' WHERE admin_id = %s", (first,))
                connection.commit()
                print("Database updated: admin #%s is now the MAIN admin." % first)
    finally:
        cursor.close()
