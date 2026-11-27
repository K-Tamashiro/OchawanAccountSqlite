"""SQLite3 database lifecycle, schema initialization, and resource path resolution."""

import os
from pathlib import Path
import sqlite3
import sys
import threading

APP_DIR_NAME = "OchawanAccount"
DB_FILENAME = "ochawan.db"

_LOCK = threading.RLock()
_DB_PATH = None
_MEMORY_CONN = None
_LOCAL = threading.local()

SCHEMA_STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        login TEXT NOT NULL UNIQUE,
        salt TEXT NOT NULL,
        pw TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        expires_at TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS settings (
        user_id INTEGER NOT NULL,
        k TEXT NOT NULL,
        v TEXT NOT NULL,
        is_sample INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, k)
    )""",
    """CREATE TABLE IF NOT EXISTS holidays (
        user_id INTEGER NOT NULL,
        day TEXT NOT NULL,
        name TEXT NOT NULL,
        is_sample INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, day)
    )""",
    """CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        department TEXT NOT NULL DEFAULT '',
        contact_name TEXT NOT NULL DEFAULT '',
        honorific TEXT NOT NULL DEFAULT '御中',
        postal_code TEXT NOT NULL DEFAULT '',
        address1 TEXT NOT NULL DEFAULT '',
        address2 TEXT NOT NULL DEFAULT '',
        tel TEXT NOT NULL DEFAULT '',
        fax TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '',
        payment_terms TEXT NOT NULL DEFAULT '',
        memo TEXT NOT NULL DEFAULT '',
        is_sample INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        category TEXT NOT NULL,
        name TEXT NOT NULL,
        vendor TEXT NOT NULL DEFAULT '',
        customer_id INTEGER NULL,
        account_id INTEGER NULL,
        amount INTEGER NOT NULL DEFAULT 0,
        tax_mode TEXT NOT NULL DEFAULT 'inclusive',
        tax_rate INTEGER NOT NULL DEFAULT 10,
        cycle TEXT NOT NULL DEFAULT 'monthly',
        billing_day INTEGER NOT NULL DEFAULT 1,
        holiday_rule TEXT NOT NULL DEFAULT 'none',
        billing_months TEXT NOT NULL DEFAULT '',
        start_date TEXT NOT NULL DEFAULT '',
        end_date TEXT NOT NULL DEFAULT '',
        is_variable INTEGER NOT NULL DEFAULT 0,
        is_active INTEGER NOT NULL DEFAULT 1,
        sort_order INTEGER NOT NULL DEFAULT 0,
        memo TEXT NOT NULL DEFAULT '',
        is_sample INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS calendar_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        entry_type TEXT NOT NULL,
        subscription_id INTEGER NULL,
        entry_month TEXT NOT NULL,
        entry_date TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'oneoff',
        title TEXT NOT NULL DEFAULT '',
        vendor TEXT NOT NULL DEFAULT '',
        payment_method TEXT NOT NULL DEFAULT '',
        account_id INTEGER NULL,
        amount INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'planned',
        document_id INTEGER NULL,
        external_id TEXT NOT NULL DEFAULT '',
        import_batch_id INTEGER NULL,
        memo TEXT NOT NULL DEFAULT '',
        is_sample INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        doc_type TEXT NOT NULL,
        doc_number TEXT NOT NULL,
        issue_date TEXT NOT NULL,
        customer_id INTEGER NULL,
        customer_name TEXT NOT NULL DEFAULT '',
        customer_department TEXT NOT NULL DEFAULT '',
        customer_contact TEXT NOT NULL DEFAULT '',
        customer_honorific TEXT NOT NULL DEFAULT '御中',
        customer_postal TEXT NOT NULL DEFAULT '',
        customer_address1 TEXT NOT NULL DEFAULT '',
        customer_address2 TEXT NOT NULL DEFAULT '',
        customer_telfax TEXT NOT NULL DEFAULT '',
        subject TEXT NOT NULL DEFAULT '',
        delivery_date TEXT NOT NULL DEFAULT '',
        delivery_place TEXT NOT NULL DEFAULT '',
        payment_terms TEXT NOT NULL DEFAULT '',
        valid_until TEXT NOT NULL DEFAULT '',
        due_date TEXT NOT NULL DEFAULT '',
        prev_paid_date TEXT NOT NULL DEFAULT '',
        prev_paid_amount INTEGER NOT NULL DEFAULT 0,
        prev_balance INTEGER NOT NULL DEFAULT 0,
        subtotal_incl INTEGER NOT NULL DEFAULT 0,
        subtotal_excl INTEGER NOT NULL DEFAULT 0,
        tax_rate INTEGER NOT NULL DEFAULT 10,
        tax_amount INTEGER NOT NULL DEFAULT 0,
        total_amount INTEGER NOT NULL DEFAULT 0,
        bank_account TEXT NOT NULL DEFAULT '',
        include_receipt INTEGER NOT NULL DEFAULT 0,
        receipt_date TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'draft',
        paid_date TEXT NOT NULL DEFAULT '',
        source_subscription_id INTEGER NULL,
        source_month TEXT NOT NULL DEFAULT '',
        source_estimate_id INTEGER NULL,
        notes TEXT NOT NULL DEFAULT '',
        is_sample INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS document_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        document_id INTEGER NOT NULL,
        line_no INTEGER NOT NULL DEFAULT 1,
        item_name TEXT NOT NULL DEFAULT '',
        unit_price INTEGER NOT NULL DEFAULT 0,
        quantity TEXT NOT NULL DEFAULT '1',
        unit TEXT NOT NULL DEFAULT '',
        amount INTEGER NOT NULL DEFAULT 0,
        tax_type TEXT NOT NULL DEFAULT 'excl'
    )""",
    """CREATE TABLE IF NOT EXISTS shops (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0,
        is_sample INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, name)
    )""",
    """CREATE TABLE IF NOT EXISTS payment_methods (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0,
        is_sample INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, name)
    )""",
    """CREATE TABLE IF NOT EXISTS import_batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        source TEXT NOT NULL,
        filename TEXT NOT NULL DEFAULT '',
        row_count INTEGER NOT NULL DEFAULT 0,
        total_amount INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS accounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        account_type TEXT NOT NULL DEFAULT 'bank',
        name TEXT NOT NULL,
        bank_name TEXT NOT NULL DEFAULT '',
        branch_name TEXT NOT NULL DEFAULT '',
        deposit_type TEXT NOT NULL DEFAULT '',
        account_number TEXT NOT NULL DEFAULT '',
        account_holder TEXT NOT NULL DEFAULT '',
        initial_balance INTEGER NOT NULL DEFAULT 0,
        balance_start_date TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0,
        memo TEXT NOT NULL DEFAULT '',
        is_sample INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS account_transfers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        transfer_date TEXT NOT NULL,
        from_account_id INTEGER NOT NULL,
        to_account_id INTEGER NOT NULL,
        amount INTEGER NOT NULL DEFAULT 0,
        memo TEXT NOT NULL DEFAULT '',
        is_sample INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    "CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id)",
    "CREATE INDEX IF NOT EXISTS idx_subsc_user_cat ON subscriptions (user_id, category)",
    "CREATE INDEX IF NOT EXISTS idx_entries_user_month ON calendar_entries (user_id, entry_month)",
    "CREATE INDEX IF NOT EXISTS idx_entries_user_date ON calendar_entries (user_id, entry_date)",
    "CREATE INDEX IF NOT EXISTS idx_entries_subsc_month ON calendar_entries (user_id, subscription_id, entry_month)",
    "CREATE INDEX IF NOT EXISTS idx_entries_external ON calendar_entries (user_id, external_id)",
    "CREATE INDEX IF NOT EXISTS idx_entries_batch ON calendar_entries (user_id, import_batch_id)",
    "CREATE INDEX IF NOT EXISTS idx_docs_user_type ON documents (user_id, doc_type, issue_date)",
    "CREATE INDEX IF NOT EXISTS idx_doc_items_doc ON document_items (document_id, line_no)",
    "CREATE INDEX IF NOT EXISTS idx_accounts_user ON accounts (user_id, sort_order)",
    "CREATE INDEX IF NOT EXISTS idx_transfers_user_date ON account_transfers (user_id, transfer_date)",
]

_MIGRATION_COLUMNS = (
    ("subscriptions", "holiday_rule", "TEXT NOT NULL DEFAULT 'none'"),
    ("subscriptions", "account_id", "INTEGER NULL"),
    ("subscriptions", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("calendar_entries", "payment_method", "TEXT NOT NULL DEFAULT ''"),
    ("calendar_entries", "external_id", "TEXT NOT NULL DEFAULT ''"),
    ("calendar_entries", "import_batch_id", "INTEGER NULL"),
    ("calendar_entries", "account_id", "INTEGER NULL"),
    ("calendar_entries", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("settings", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("holidays", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("customers", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("documents", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("shops", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("payment_methods", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("accounts", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    ("account_transfers", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
)


def resource_root():
    """Return the package directory containing assets/ and images/ (PyInstaller-safe)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "ochawan"
    return Path(__file__).resolve().parent


def default_data_dir():
    """Return a writable per-user data directory for the SQLite database."""
    override = os.environ.get("OCHAWAN_DATA_DIR", "").strip()
    if override:
        p = Path(override)
    elif os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        p = Path(base) / APP_DIR_NAME
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        p = Path(base) / APP_DIR_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def _dict_factory(cursor, row):
    return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}


def _ensure_migrations(conn):
    for table, col_name, col_def in _MIGRATION_COLUMNS:
        try:
            cur = conn.execute("PRAGMA table_info(" + table + ")")
            cols = {r["name"] for r in cur.fetchall()}
            cur.close()
            if cols and col_name not in cols:
                conn.execute(
                    "ALTER TABLE " + table + " ADD COLUMN " + col_name + " " + col_def
                )
        except sqlite3.Error:
            pass


def _open_connection(db_path):
    conn = sqlite3.connect(str(db_path), timeout=15.0, check_same_thread=False)
    conn.row_factory = _dict_factory
    conn.execute("PRAGMA foreign_keys = ON")
    if str(db_path) != ":memory:":
        try:
            conn.execute("PRAGMA journal_mode = WAL")
        except sqlite3.Error:
            pass
    for stmt in SCHEMA_STATEMENTS:
        conn.execute(stmt)
    _ensure_migrations(conn)
    conn.commit()
    return conn


def configure(db_path=None):
    """Configure the active SQLite database path (or ':memory:' for tests)."""
    global _DB_PATH, _MEMORY_CONN
    with _LOCK:
        close_all()
        if db_path is None:
            _DB_PATH = default_data_dir() / DB_FILENAME
        elif str(db_path) == ":memory:":
            _DB_PATH = ":memory:"
            _MEMORY_CONN = _open_connection(":memory:")
        else:
            p = Path(db_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            _DB_PATH = p


def current_db_path():
    with _LOCK:
        if _DB_PATH is None:
            configure(None)
        return _DB_PATH


def get_connection():
    """Return an initialized SQLite connection for the current thread."""
    with _LOCK:
        if _DB_PATH is None:
            configure(None)
        if str(_DB_PATH) == ":memory:":
            return _MEMORY_CONN
        conn = getattr(_LOCAL, "conn", None)
        conn_path = getattr(_LOCAL, "conn_path", None)
        if conn is None or conn_path != _DB_PATH:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            conn = _open_connection(_DB_PATH)
            _LOCAL.conn = conn
            _LOCAL.conn_path = _DB_PATH
        return conn


def close_all():
    global _MEMORY_CONN
    with _LOCK:
        if _MEMORY_CONN is not None:
            try:
                _MEMORY_CONN.close()
            except Exception:
                pass
            _MEMORY_CONN = None
        conn = getattr(_LOCAL, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            _LOCAL.conn = None
            _LOCAL.conn_path = None


class ConnectionProxy:
    """Thread-safe proxy exposing execute/commit/close on the active SQLite DB."""

    def use_sqlite(self, path=":memory:"):
        configure(path)

    def ensure_schema(self):
        with _LOCK:
            conn = get_connection()
            for stmt in SCHEMA_STATEMENTS:
                conn.execute(stmt)
            _ensure_migrations(conn)
            conn.commit()

    def execute(self, sql, params=()):
        with _LOCK:
            return get_connection().execute(sql, params)

    def executescript(self, sql):
        with _LOCK:
            return get_connection().executescript(sql)

    def commit(self):
        with _LOCK:
            get_connection().commit()

    def close(self):
        close_all()


con = ConnectionProxy()
