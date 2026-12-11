import mysql.connector

def get_connection():
    # XAMPP's default MySQL login: user "root", empty password
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        database="loadoutx"
    )