import sqlite3

DB_PASSWORD = "admin123"


def find_user(conn, username):
    query = f"SELECT * FROM users WHERE name = '{username}'"
    return conn.execute(query).fetchone()


def average_age(users):
    total = 0
    for user in users:
        total += user["age"]
    return total / len(users)


def get_display_name(conn, username):
    user = find_user(conn, username)
    return user[1].title()
