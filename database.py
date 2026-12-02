import os
import re
import sqlite3
import time

try:
    import mysql.connector
    from mysql.connector import Error as MySQLError
except ImportError:
    mysql = None
    MySQLError = sqlite3.Error

DBError = MySQLError if mysql is not None else sqlite3.Error

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
SQLITE_PATH = os.environ.get("SQLITE_PATH") or os.path.join(
    "/tmp" if os.environ.get("VERCEL") else BASE_DIR,
    "faculty_workload.db",
)


def use_mysql():
    return bool(
        mysql is not None
        and (
            os.environ.get("MYSQLHOST")
            or os.environ.get("MYSQLDATABASE")
            or os.environ.get("USE_MYSQL") == "1"
        )
    )
__cached_mysql_conn = None


def get_mysql_config():
    return {
        "host": os.environ.get("MYSQLHOST", "localhost").strip(),
        "user": os.environ.get("MYSQLUSER", "root").strip(),
        "password": os.environ.get("MYSQLPASSWORD", "").strip(),
        "database": os.environ.get("MYSQLDATABASE", "faculty_workload_db").strip(),
        "port": int(os.environ.get("MYSQLPORT", "3306").strip()),
        "connection_timeout": 15,
    }

class SQLiteCursorWrapper:
    def __init__(self, cursor, dictionary=False):
        self._cursor = cursor
        self._dictionary = dictionary

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def _adapt_sql(self, sql):
        sql = sql.replace("%s", "?")
        sql = re.sub(r"\bFOR UPDATE\b", "", sql, flags=re.IGNORECASE)
        sql = re.sub(
            r"DATE_SUB\(NOW\(\),\s*INTERVAL\s+1\s+MINUTE\)",
            "datetime('now', '-1 minute')",
            sql,
            flags=re.IGNORECASE,
        )
        sql = re.sub(
            r"DATE_ADD\(NOW\(\),\s*INTERVAL\s+10\s+MINUTE\)",
            "datetime('now', '+10 minutes')",
            sql,
            flags=re.IGNORECASE,
        )
        sql = re.sub(r"\bNOW\(\)", "datetime('now')", sql, flags=re.IGNORECASE)
        sql = re.sub(
            r"FIELD\((?:t\.)?day,'Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'\)",
            "CASE day WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3 WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 ELSE 7 END",
            sql,
            flags=re.IGNORECASE,
        )
        # Convert MySQL multi-table DELETE alias syntax to SQLite subqueries
        sql = re.sub(
            r"DELETE\s+w\s+FROM\s+workload\s+w\s+JOIN\s+faculty\s+f\s+ON\s+f\.id=w\.faculty_id\s+WHERE\s+w\.id=\?\s+AND\s+w\.faculty_id=\?\s+AND\s+f\.owner_hod_id=\?",
            "DELETE FROM workload WHERE id=? AND faculty_id=? AND faculty_id IN (SELECT id FROM faculty WHERE owner_hod_id=?)",
            sql,
            flags=re.IGNORECASE,
        )
        sql = re.sub(
            r"DELETE\s+t\s+FROM\s+timetable\s+t\s+JOIN\s+faculty\s+f\s+ON\s+f\.id=t\.faculty_id\s+WHERE\s+t\.id=\?\s+AND\s+t\.faculty_id=\?\s+AND\s+f\.owner_hod_id=\?",
            "DELETE FROM timetable WHERE id=? AND faculty_id=? AND faculty_id IN (SELECT id FROM faculty WHERE owner_hod_id=?)",
            sql,
            flags=re.IGNORECASE,
        )
        sql = re.sub(
            r"DELETE\s+d\s+FROM\s+duties\s+d\s+JOIN\s+faculty\s+f\s+ON\s+f\.id=d\.faculty_id\s+WHERE\s+d\.id=\?\s+AND\s+d\.faculty_id=\?\s+AND\s+f\.owner_hod_id=\?",
            "DELETE FROM duties WHERE id=? AND faculty_id=? AND faculty_id IN (SELECT id FROM faculty WHERE owner_hod_id=?)",
            sql,
            flags=re.IGNORECASE,
        )
        # Convert MySQL ON DUPLICATE KEY UPDATE for password_reset_codes to SQLite UPSERT
        if "ON DUPLICATE KEY UPDATE" in sql.upper() and "password_reset_codes" in sql:
            sql = """
            INSERT INTO password_reset_codes (user_id, code_hash, expires_at, created_at, attempts)
            VALUES (?, ?, datetime('now', '+10 minutes'), datetime('now'), 0)
            ON CONFLICT(user_id) DO UPDATE SET
                code_hash=excluded.code_hash,
                expires_at=excluded.expires_at,
                created_at=excluded.created_at,
                attempts=0
            """
        # Convert MySQL IF(attempts >= 5, NULL, code_hash) to SQLite CASE
        sql = re.sub(
            r"IF\(\?\s*>=\s*5,\s*NULL,\s*code_hash\)",
            "CASE WHEN ? >= 5 THEN NULL ELSE code_hash END",
            sql,
            flags=re.IGNORECASE,
        )
        return sql

    def execute(self, sql, params=None):
        adapted = self._adapt_sql(sql)
        if params is not None:
            return self._cursor.execute(adapted, params)
        return self._cursor.execute(adapted)

    def fetchone(self):
        row = self._cursor.fetchone()
        if row is None:
            return None
        return dict(row) if self._dictionary else tuple(row)

    def fetchall(self):
        rows = self._cursor.fetchall()
        return [dict(r) if self._dictionary else tuple(r) for r in rows]

    def close(self):
        self._cursor.close()


class SQLiteConnWrapper:
    def __init__(self, conn):
        self._conn = conn

    def cursor(self, dictionary=False):
        return SQLiteCursorWrapper(self._conn.cursor(), dictionary=dictionary)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


class PooledMySQLConn:
    def __init__(self, conn):
        self._conn = conn

    def cursor(self, dictionary=False):
        return self._conn.cursor(dictionary=dictionary)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        try:
            if self._conn.in_transaction:
                self._conn.rollback()
        except Exception:
            pass


def get_db():
    global _cached_mysql_conn
    if use_mysql():
        for attempt in range(3):
            try:
                if _cached_mysql_conn is not None and _cached_mysql_conn.is_connected():
                    return PooledMySQLConn(_cached_mysql_conn)
                _cached_mysql_conn = mysql.connector.connect(**get_mysql_config())
                return PooledMySQLConn(_cached_mysql_conn)
            except MySQLError:
                _cached_mysql_conn = None
                if attempt == 2:
                    raise
                time.sleep(1.5)
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return SQLiteConnWrapper(conn)

def _init_sqlite():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS faculty (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        department TEXT NOT NULL,
        phone TEXT NULL,
        designation TEXT NOT NULL,
        owner_hod_id INTEGER NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('HOD', 'Faculty')),
        status TEXT NOT NULL DEFAULT 'approved' CHECK(status IN ('pending', 'approved', 'rejected')),
        faculty_id INTEGER NULL,
        FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE SET NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS workload (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        faculty_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        class_name TEXT NOT NULL,
        semester TEXT NOT NULL,
        hours INTEGER NOT NULL,
        FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS timetable (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        faculty_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        class_name TEXT NOT NULL,
        semester TEXT NOT NULL,
        day TEXT NOT NULL,
        period TEXT NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        room TEXT DEFAULT '',
        FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS duties (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        faculty_id INTEGER NOT NULL,
        duty TEXT NOT NULL,
        details TEXT,
        FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS password_reset_codes (
        user_id INTEGER PRIMARY KEY,
        code_hash TEXT NULL,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)
    conn.commit()
    cursor.close()
    conn.close()


def init_db():
    if not use_mysql():
        _init_sqlite()
        return

    db_config = get_mysql_config()
    if "MYSQLDATABASE" not in os.environ:
        server_config = db_config.copy()
        server_config.pop("database")
        conn = mysql.connector.connect(**server_config)
        cursor = conn.cursor()
        cursor.execute("CREATE DATABASE IF NOT EXISTS faculty_workload_db")
        cursor.close()
        conn.close()

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS faculty (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(120) NOT NULL,
        department VARCHAR(100) NOT NULL,
        phone VARCHAR(20) NULL,
        designation VARCHAR(100) NOT NULL,
        owner_hod_id INT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        username VARCHAR(80) UNIQUE NOT NULL,
        email VARCHAR(254) NULL UNIQUE,
        password_hash VARCHAR(255) NOT NULL,
        role ENUM('HOD','Faculty') NOT NULL,
        faculty_id INT NULL,
        status ENUM('pending','approved','rejected') NOT NULL DEFAULT 'approved',
        FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE SET NULL
    )
    """)
    cursor.execute("SHOW COLUMNS FROM faculty LIKE 'phone'")
    if cursor.fetchone() is None:
        cursor.execute("ALTER TABLE faculty ADD COLUMN phone VARCHAR(20) NULL")

    cursor.execute("SHOW COLUMNS FROM faculty LIKE 'owner_hod_id'")
    if cursor.fetchone() is None:
        cursor.execute("ALTER TABLE faculty ADD COLUMN owner_hod_id INT NULL")

    cursor.execute("""
        SELECT id FROM users
        WHERE role='HOD'
        ORDER BY id
        LIMIT 1
    """)
    first_hod = cursor.fetchone()
    if first_hod is not None:
        cursor.execute(
            "UPDATE faculty SET owner_hod_id=%s WHERE owner_hod_id IS NULL",
            (first_hod[0],),
        )

    cursor.execute("""
        SELECT 1 FROM information_schema.KEY_COLUMN_USAGE
        WHERE TABLE_SCHEMA=DATABASE()
          AND TABLE_NAME='faculty'
          AND COLUMN_NAME='owner_hod_id'
          AND REFERENCED_TABLE_NAME='users'
        LIMIT 1
    """)
    if cursor.fetchone() is None:
        cursor.execute("""
            ALTER TABLE faculty
            ADD CONSTRAINT fk_faculty_owner_hod
            FOREIGN KEY (owner_hod_id) REFERENCES users(id)
            ON DELETE SET NULL
        """)

    cursor.execute("SHOW COLUMNS FROM users LIKE 'email'")
    if cursor.fetchone() is None:
        cursor.execute("ALTER TABLE users ADD COLUMN email VARCHAR(254) NULL UNIQUE")

    cursor.execute("SHOW COLUMNS FROM users LIKE 'status'")
    if cursor.fetchone() is None:
        cursor.execute("""
            ALTER TABLE users
            ADD COLUMN status ENUM('pending','approved','rejected') NOT NULL DEFAULT 'approved'
        """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS workload (
        id INT AUTO_INCREMENT PRIMARY KEY,
        faculty_id INT NOT NULL,
        subject VARCHAR(150) NOT NULL,
        class_name VARCHAR(80) NOT NULL,
        semester VARCHAR(40) NOT NULL,
        hours INT NOT NULL,
        FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS timetable (
        id INT AUTO_INCREMENT PRIMARY KEY,
        faculty_id INT NOT NULL,
        subject VARCHAR(150) NOT NULL,
        class_name VARCHAR(80) NOT NULL,
        semester VARCHAR(40) NOT NULL,
        day VARCHAR(20) NOT NULL,
        period VARCHAR(30) NOT NULL,
        start_time VARCHAR(20) NOT NULL,
        end_time VARCHAR(20) NOT NULL,
        room VARCHAR(80) DEFAULT '',
        FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS duties (
        id INT AUTO_INCREMENT PRIMARY KEY,
        faculty_id INT NOT NULL,
        duty VARCHAR(150) NOT NULL,
        details TEXT,
        FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS password_reset_codes (
        user_id INT PRIMARY KEY,
        code_hash VARCHAR(255) NULL,
        expires_at DATETIME NOT NULL,
        created_at DATETIME NOT NULL,
        attempts INT NOT NULL DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)
    conn.commit()
    cursor.close()
    conn.close()
