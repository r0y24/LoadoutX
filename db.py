import os
import mysql.connector

def get_connection():
    # On Railway these environment variables are provided.
    # On your laptop they don't exist, so the XAMPP defaults are used.
    return mysql.connector.connect(
        host=os.environ.get("MYSQLHOST", "localhost"),
        port=int(os.environ.get("MYSQLPORT", 3306)),
        user=os.environ.get("MYSQLUSER", "root"),
        password=os.environ.get("MYSQLPASSWORD", ""),
        database=os.environ.get("MYSQLDATABASE", "loadoutx"),
    )