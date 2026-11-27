"""Persistence helpers for settings, holidays, customers, subscriptions, entries, and documents."""

import datetime
import re

from ochawan.db import con

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")

VALID_CATEGORIES = ("subsc", "living", "billing")
VALID_ENTRY_CATEGORIES = ("subsc", "living", "billing", "oneoff", "barcode")
VALID_CYCLES = ("monthly", "semiannual", "yearly", "custom_months")
VALID_HOLIDAY_RULES = ("none", "prev", "next")
VALID_TAX_MODES = ("inclusive", "exclusive")
VALID_ACCOUNT_TYPES = ("bank", "barcode", "cash")

DEFAULT_SHOPS = ("Amazon", "スーパーマーケット", "コンビニ")
DEFAULT_PAYMENT_METHODS = ("PayPay", "楽天ペイ", "d払い", "au PAY", "クレジット決済", "現金")
DEFAULT_ACCOUNTS = ()

DEFAULT_COMPANY = {
    "company_name": "",
    "company_post": "",
    "company_add1": "",
    "company_add2": "",
    "company_telfax": "",
    "company_contact": "",
    "company_logo": "",
    "invoice_reg_no": "",
    "bank_account": "",
    "default_payment_terms": "翌月末日銀行振込",
    "default_valid_until": "発行日より30日間",
    "default_invoice_note": "振込手数料は貴社にてご負担願います。",
    "default_estimate_note": "",
    "fiscal_start_month": "1",
    "invoice_prefix": "INV-",
    "estimate_prefix": "EST-",
}


def valid_date(val):
    if not val or not DATE_RE.match(str(val)):
        return False
    try:
        datetime.date.fromisoformat(str(val))
        return True
    except ValueError:
        return False


def valid_month(val):
    if not val or not MONTH_RE.match(str(val)):
        return False
    y, m = int(val[:4]), int(val[5:7])
    return 1900 <= y <= 2100 and 1 <= m <= 12


def to_int(val, default=0):
    try:
        s = str(val).replace(",", "").strip()
        if not s:
            return default
        try:
            return int(s)
        except ValueError:
            return int(float(s))
    except (ValueError, TypeError, OverflowError):
        return default


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def get_setting(uid, key, default=""):
    cur = con.execute(
        "SELECT v FROM settings WHERE user_id = ? AND k = ?", (uid, key)
    )
    row = cur.fetchone()
    cur.close()
    if row is None:
        return default
    return row["v"]


def get_all_settings(uid):
    data = dict(DEFAULT_COMPANY)
    cur = con.execute("SELECT k, v FROM settings WHERE user_id = ?", (uid,))
    for row in cur.fetchall():
        data[row["k"]] = row["v"]
    cur.close()
    return data


def set_setting(uid, key, value, commit=True):
    val_str = str(value if value is not None else "")
    cur = con.execute(
        "SELECT 1 AS ok FROM settings WHERE user_id = ? AND k = ?", (uid, key)
    )
    exists = cur.fetchone() is not None
    cur.close()
    if exists:
        cur = con.execute(
            "UPDATE settings SET v = ? WHERE user_id = ? AND k = ?",
            (val_str, uid, key),
        )
    else:
        cur = con.execute(
            "INSERT INTO settings(user_id, k, v) VALUES(?, ?, ?)",
            (uid, key, val_str),
        )
    cur.close()
    if commit:
        con.commit()


def save_settings_bulk(uid, mapping):
    for k, v in mapping.items():
        set_setting(uid, k, v, commit=False)
    con.commit()


# ---------------------------------------------------------------------------
# Custom Holidays
# ---------------------------------------------------------------------------

def list_holidays(uid):
    cur = con.execute(
        "SELECT day, name FROM holidays WHERE user_id = ? ORDER BY day", (uid,)
    )
    rows = cur.fetchall()
    cur.close()
    return {r["day"]: r["name"] for r in rows}


def upsert_holiday(uid, day_str, name):
    name = (name or "").strip()[:100]
    if not name:
        cur = con.execute(
            "DELETE FROM holidays WHERE user_id = ? AND day = ?", (uid, day_str)
        )
        cur.close()
        con.commit()
        return
    cur = con.execute(
        "SELECT 1 AS ok FROM holidays WHERE user_id = ? AND day = ?",
        (uid, day_str),
    )
    exists = cur.fetchone() is not None
    cur.close()
    if exists:
        cur = con.execute(
            "UPDATE holidays SET name = ? WHERE user_id = ? AND day = ?",
            (name, uid, day_str),
        )
    else:
        cur = con.execute(
            "INSERT INTO holidays(user_id, day, name) VALUES(?, ?, ?)",
            (uid, day_str, name),
        )
    cur.close()
    con.commit()


def clear_holidays_in_range(uid, start_iso, end_iso):
    cur = con.execute(
        "DELETE FROM holidays WHERE user_id = ? AND day >= ? AND day <= ?",
        (uid, start_iso, end_iso),
    )
    cur.close()
    con.commit()


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------

def list_customers(uid):
    cur = con.execute(
        "SELECT * FROM customers WHERE user_id = ? ORDER BY name ASC, id ASC", (uid,)
    )
    rows = cur.fetchall()
    cur.close()
    return rows


def get_customer(uid, customer_id):
    if not customer_id:
        return None
    cur = con.execute(
        "SELECT * FROM customers WHERE user_id = ? AND id = ?",
        (uid, int(customer_id)),
    )
    row = cur.fetchone()
    cur.close()
    return row


def save_customer(uid, data):
    cid = to_int(data.get("id"), 0)
    name = (data.get("name") or "").strip()[:200]
    if not name:
        raise ValueError("取引先名を入力してください。")
    fields = (
        name,
        (data.get("department") or "").strip()[:120],
        (data.get("contact_name") or "").strip()[:120],
        (data.get("honorific") or "御中").strip()[:20] or "御中",
        (data.get("postal_code") or "").strip()[:20],
        (data.get("address1") or "").strip()[:255],
        (data.get("address2") or "").strip()[:255],
        (data.get("tel") or "").strip()[:60],
        (data.get("fax") or "").strip()[:60],
        (data.get("email") or "").strip()[:160],
        (data.get("payment_terms") or "").strip()[:160],
        (data.get("memo") or "").strip(),
    )
    if cid > 0 and get_customer(uid, cid):
        cur = con.execute(
            """UPDATE customers SET
                name=?, department=?, contact_name=?, honorific=?,
                postal_code=?, address1=?, address2=?, tel=?, fax=?,
                email=?, payment_terms=?, memo=?
               WHERE user_id=? AND id=?""",
            fields + (uid, cid),
        )
        cur.close()
        con.commit()
        return cid
    cur = con.execute(
        """INSERT INTO customers(
            user_id, name, department, contact_name, honorific,
            postal_code, address1, address2, tel, fax, email, payment_terms, memo
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uid,) + fields,
    )
    new_id = cur.lastrowid
    cur.close()
    con.commit()
    return new_id


def delete_customer(uid, customer_id):
    cur = con.execute(
        "DELETE FROM customers WHERE user_id = ? AND id = ?",
        (uid, int(customer_id)),
    )
    cur.close()
    con.commit()


# ---------------------------------------------------------------------------
# Subscriptions
# ---------------------------------------------------------------------------

def normalize_billing_months(raw):
    if not raw:
        return ""
    nums = []
    for part in re.split(r"[\s,、・/]+", str(raw)):
        part = part.strip()
        if part.isdigit():
            m = int(part)
            if 1 <= m <= 12 and m not in nums:
                nums.append(m)
    nums.sort()
    return ",".join(str(m) for m in nums)


def list_subscriptions(uid, include_inactive=True):
    sql = """SELECT s.*, c.name AS customer_name, a.name AS account_name
             FROM subscriptions s
             LEFT JOIN customers c ON c.id = s.customer_id AND c.user_id = s.user_id
             LEFT JOIN accounts a ON a.id = s.account_id AND a.user_id = s.user_id
             WHERE s.user_id = ?"""
    if not include_inactive:
        sql += " AND s.is_active = 1"
    sql += " ORDER BY s.category ASC, s.sort_order ASC, s.billing_day ASC, s.id ASC"
    cur = con.execute(sql, (uid,))
    rows = cur.fetchall()
    cur.close()
    return rows


def get_subscription(uid, sub_id):
    if not sub_id:
        return None
    cur = con.execute(
        """SELECT s.*, c.name AS customer_name, a.name AS account_name
           FROM subscriptions s
           LEFT JOIN customers c ON c.id = s.customer_id AND c.user_id = s.user_id
           LEFT JOIN accounts a ON a.id = s.account_id AND a.user_id = s.user_id
           WHERE s.user_id = ? AND s.id = ?""",
        (uid, int(sub_id)),
    )
    row = cur.fetchone()
    cur.close()
    return row


def save_subscription(uid, data):
    sid = to_int(data.get("id"), 0)
    category = (data.get("category") or "subsc").strip()
    if category not in VALID_CATEGORIES:
        category = "subsc"
    name = (data.get("name") or "").strip()[:160]
    if not name:
        raise ValueError("サブスク名を入力してください。")

    cycle = (data.get("cycle") or "monthly").strip()
    if cycle not in VALID_CYCLES:
        cycle = "monthly"

    billing_day = to_int(data.get("billing_day"), 1)
    if billing_day < 0:
        billing_day = 0
    elif billing_day > 31:
        billing_day = 31

    holiday_rule = (data.get("holiday_rule") or "none").strip()
    if holiday_rule not in VALID_HOLIDAY_RULES:
        holiday_rule = "none"

    billing_months = normalize_billing_months(data.get("billing_months", ""))
    start_date = (data.get("start_date") or "").strip()
    if start_date and not valid_date(start_date):
        raise ValueError("開始日の形式が不正です（YYYY-MM-DD）。")
    end_date = (data.get("end_date") or "").strip()
    if end_date and not valid_date(end_date):
        raise ValueError("終了日の形式が不正です（YYYY-MM-DD）。")

    tax_mode = (data.get("tax_mode") or "inclusive").strip()
    if tax_mode not in VALID_TAX_MODES:
        tax_mode = "inclusive"
    tax_rate = max(0, min(100, to_int(data.get("tax_rate"), 10)))

    customer_id = to_int(data.get("customer_id"), 0) or None
    if customer_id and not get_customer(uid, customer_id):
        customer_id = None

    account_id = to_int(data.get("account_id"), 0) or None
    if account_id and not get_account(uid, account_id):
        account_id = None

    amount = max(0, to_int(data.get("amount"), 0))
    is_variable = 1 if str(data.get("is_variable", "")).lower() in ("1", "true", "on", "yes") else 0
    is_active = 0 if str(data.get("is_active", "1")).lower() in ("0", "false", "off", "no") else 1
    sort_order = to_int(data.get("sort_order"), 0)
    vendor = (data.get("vendor") or "").strip()[:160]
    memo = (data.get("memo") or "").strip()

    fields = (
        category,
        name,
        vendor,
        customer_id,
        account_id,
        amount,
        tax_mode,
        tax_rate,
        cycle,
        billing_day,
        holiday_rule,
        billing_months,
        start_date,
        end_date,
        is_variable,
        is_active,
        sort_order,
        memo,
    )
    if sid > 0 and get_subscription(uid, sid):
        cur = con.execute(
            """UPDATE subscriptions SET
                category=?, name=?, vendor=?, customer_id=?, account_id=?, amount=?,
                tax_mode=?, tax_rate=?, cycle=?, billing_day=?, holiday_rule=?, billing_months=?,
                start_date=?, end_date=?, is_variable=?, is_active=?, sort_order=?, memo=?
               WHERE user_id=? AND id=?""",
            fields + (uid, sid),
        )
        cur.close()
        con.commit()
        return sid

    cur = con.execute(
        """INSERT INTO subscriptions(
            user_id, category, name, vendor, customer_id, account_id, amount,
            tax_mode, tax_rate, cycle, billing_day, holiday_rule, billing_months,
            start_date, end_date, is_variable, is_active, sort_order, memo
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uid,) + fields,
    )
    new_id = cur.lastrowid
    cur.close()
    con.commit()
    return new_id


def delete_subscription(uid, sub_id):
    cur = con.execute(
        "DELETE FROM calendar_entries WHERE user_id = ? AND subscription_id = ?",
        (uid, int(sub_id)),
    )
    cur.close()
    cur = con.execute(
        "DELETE FROM subscriptions WHERE user_id = ? AND id = ?",
        (uid, int(sub_id)),
    )
    cur.close()
    con.commit()


# ---------------------------------------------------------------------------
# Shops & Payment Methods Masters (auto-seeded and auto-registered on entry)
# ---------------------------------------------------------------------------

def list_shops(uid):
    cur = con.execute(
        "SELECT name FROM shops WHERE user_id = ? ORDER BY sort_order ASC, id ASC", (uid,)
    )
    rows = [r["name"] for r in cur.fetchall()]
    cur.close()
    if not rows:
        for idx, name in enumerate(DEFAULT_SHOPS, 1):
            c2 = con.execute(
                "INSERT INTO shops(user_id, name, sort_order) VALUES(?, ?, ?)",
                (uid, name, idx),
            )
            c2.close()
        con.commit()
        return list(DEFAULT_SHOPS)
    return rows


def ensure_shop(uid, name, commit=True):
    clean = (name or "").strip()[:160]
    if not clean:
        return
    # Ensure defaults are seeded before adding custom shops
    list_shops(uid)
    cur = con.execute(
        "SELECT 1 AS ok FROM shops WHERE user_id = ? AND name = ?", (uid, clean)
    )
    exists = cur.fetchone() is not None
    cur.close()
    if not exists:
        c2 = con.execute(
            "INSERT INTO shops(user_id, name, sort_order) VALUES(?, ?, 100)",
            (uid, clean),
        )
        c2.close()
        if commit:
            con.commit()


def list_payment_methods(uid):
    cur = con.execute(
        "SELECT name FROM payment_methods WHERE user_id = ? ORDER BY sort_order ASC, id ASC",
        (uid,),
    )
    rows = [r["name"] for r in cur.fetchall()]
    cur.close()
    if not rows:
        for idx, name in enumerate(DEFAULT_PAYMENT_METHODS, 1):
            c2 = con.execute(
                "INSERT INTO payment_methods(user_id, name, sort_order) VALUES(?, ?, ?)",
                (uid, name, idx),
            )
            c2.close()
        con.commit()
        return list(DEFAULT_PAYMENT_METHODS)
    return rows


def ensure_payment_method(uid, name, commit=True):
    clean = (name or "").strip()[:80]
    if not clean:
        return
    list_payment_methods(uid)
    cur = con.execute(
        "SELECT 1 AS ok FROM payment_methods WHERE user_id = ? AND name = ?",
        (uid, clean),
    )
    exists = cur.fetchone() is not None
    cur.close()
    if not exists:
        c2 = con.execute(
            "INSERT INTO payment_methods(user_id, name, sort_order) VALUES(?, ?, 100)",
            (uid, clean),
        )
        c2.close()
        if commit:
            con.commit()


# ---------------------------------------------------------------------------
# Calendar Entries (monthly overrides & shopping / barcode entries)
# ---------------------------------------------------------------------------

def list_entries_in_months(uid, start_month, end_month):
    cur = con.execute(
        """SELECT * FROM calendar_entries
           WHERE user_id = ? AND entry_month >= ? AND entry_month <= ?
           ORDER BY entry_date ASC, id ASC""",
        (uid, start_month, end_month),
    )
    rows = cur.fetchall()
    cur.close()
    return rows


def get_entry(uid, entry_id):
    if not entry_id:
        return None
    cur = con.execute(
        "SELECT * FROM calendar_entries WHERE user_id = ? AND id = ?",
        (uid, int(entry_id)),
    )
    row = cur.fetchone()
    cur.close()
    return row


def upsert_subscription_override(uid, data):
    sub_id = to_int(data.get("subscription_id"), 0)
    sub = get_subscription(uid, sub_id)
    if not sub:
        raise ValueError("対象のサブスクが見つかりません。")

    entry_month = (data.get("entry_month") or "").strip()
    entry_date = (data.get("entry_date") or "").strip()
    if not valid_date(entry_date):
        raise ValueError("日付が不正です。")
    if not valid_month(entry_month):
        entry_month = entry_date[:7]

    amount = max(0, to_int(data.get("amount"), sub["amount"]))
    status = (data.get("status") or "planned").strip()
    if status not in ("planned", "paid", "billed", "skipped"):
        status = "planned"
    memo = (data.get("memo") or "").strip()
    doc_id = to_int(data.get("document_id"), 0) or None

    cur = con.execute(
        """SELECT id, document_id, account_id FROM calendar_entries
           WHERE user_id = ? AND entry_type = 'override'
             AND subscription_id = ? AND entry_month = ?""",
        (uid, sub_id, entry_month),
    )
    existing = cur.fetchone()
    cur.close()

    if "account_id" in data:
        account_id = to_int(data.get("account_id"), 0) or None
        if account_id and not get_account(uid, account_id):
            account_id = None
    elif existing and existing.get("account_id"):
        account_id = existing["account_id"]
    else:
        account_id = sub.get("account_id")

    if existing:
        if doc_id is None and data.get("keep_document_id", True):
            doc_id = existing["document_id"]
        cur = con.execute(
            """UPDATE calendar_entries SET
                entry_date=?, amount=?, status=?, document_id=?, memo=?,
                category=?, title=?, vendor=?, account_id=?
               WHERE user_id=? AND id=?""",
            (
                entry_date,
                amount,
                status,
                doc_id,
                memo,
                sub["category"],
                sub["name"],
                sub["vendor"],
                account_id,
                uid,
                existing["id"],
            ),
        )
        cur.close()
        con.commit()
        return existing["id"]

    cur = con.execute(
        """INSERT INTO calendar_entries(
            user_id, entry_type, subscription_id, entry_month, entry_date,
            category, title, vendor, account_id, amount, status, document_id, memo
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            uid,
            "override",
            sub_id,
            entry_month,
            entry_date,
            sub["category"],
            sub["name"],
            sub["vendor"],
            account_id,
            amount,
            status,
            doc_id,
            memo,
        ),
    )
    new_id = cur.lastrowid
    cur.close()
    con.commit()
    return new_id


def save_oneoff_entry(uid, data):
    eid = to_int(data.get("id"), 0)
    entry_date = (data.get("entry_date") or "").strip()
    if not valid_date(entry_date):
        raise ValueError("日付を正しく入力してください。")
    entry_month = entry_date[:7]
    title = (data.get("title") or "").strip()[:200]
    if not title:
        raise ValueError("内容（品名など）を入力してください。")
    category = (data.get("category") or "oneoff").strip()
    if category not in VALID_ENTRY_CATEGORIES:
        category = "oneoff"
    vendor = (data.get("vendor") or "").strip()[:160]
    payment_method = (data.get("payment_method") or "").strip()[:80]
    account_id = to_int(data.get("account_id"), 0) or None
    if account_id and not get_account(uid, account_id):
        account_id = None
    amount = max(0, to_int(data.get("amount"), 0))
    status = (data.get("status") or "paid").strip()
    if status not in ("planned", "paid", "billed", "skipped"):
        status = "paid"
    memo = (data.get("memo") or "").strip()

    if vendor:
        ensure_shop(uid, vendor, commit=False)
    if payment_method:
        ensure_payment_method(uid, payment_method, commit=False)

    if eid > 0 and get_entry(uid, eid):
        cur = con.execute(
            """UPDATE calendar_entries SET
                entry_month=?, entry_date=?, category=?, title=?, vendor=?,
                payment_method=?, account_id=?, amount=?, status=?, memo=?
               WHERE user_id=? AND id=? AND entry_type='oneoff'""",
            (
                entry_month,
                entry_date,
                category,
                title,
                vendor,
                payment_method,
                account_id,
                amount,
                status,
                memo,
                uid,
                eid,
            ),
        )
        cur.close()
        con.commit()
        return eid

    cur = con.execute(
        """INSERT INTO calendar_entries(
            user_id, entry_type, subscription_id, entry_month, entry_date,
            category, title, vendor, payment_method, account_id, amount, status, document_id, memo
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            uid,
            "oneoff",
            None,
            entry_month,
            entry_date,
            category,
            title,
            vendor,
            payment_method,
            account_id,
            amount,
            status,
            None,
            memo,
        ),
    )
    new_id = cur.lastrowid
    cur.close()
    con.commit()
    return new_id


def delete_entry(uid, entry_id):
    cur = con.execute(
        "DELETE FROM calendar_entries WHERE user_id = ? AND id = ?",
        (uid, int(entry_id)),
    )
    cur.close()
    con.commit()


# ---------------------------------------------------------------------------
# Documents (Invoices & Estimates)
# ---------------------------------------------------------------------------

def next_doc_number(uid, doc_type, issue_date=None):
    settings = get_all_settings(uid)
    prefix = (
        settings.get("estimate_prefix", "EST-")
        if doc_type == "estimate"
        else settings.get("invoice_prefix", "INV-")
    )
    year = (issue_date or datetime.date.today().isoformat())[:4]
    like_pattern = prefix + year + "-%"
    cur = con.execute(
        "SELECT doc_number FROM documents WHERE user_id = ? AND doc_type = ? AND doc_number LIKE ?",
        (uid, doc_type, like_pattern),
    )
    max_seq = 0
    for row in cur.fetchall():
        m = re.search(r"(\d+)$", row["doc_number"] or "")
        if m:
            max_seq = max(max_seq, int(m.group(1)))
    cur.close()
    return "%s%s-%03d" % (prefix, year, max_seq + 1)


def list_documents(uid, doc_type="", search="", status=""):
    sql = "SELECT * FROM documents WHERE user_id = ?"
    params = [uid]
    if doc_type in ("invoice", "estimate"):
        sql += " AND doc_type = ?"
        params.append(doc_type)
    if status:
        sql += " AND status = ?"
        params.append(status)
    if search:
        kw = "%" + search.strip() + "%"
        sql += " AND (doc_number LIKE ? OR customer_name LIKE ? OR subject LIKE ? OR notes LIKE ?)"
        params.extend([kw, kw, kw, kw])
    sql += " ORDER BY issue_date DESC, id DESC"
    cur = con.execute(sql, tuple(params))
    rows = cur.fetchall()
    cur.close()
    return rows


def get_document(uid, doc_id):
    if not doc_id:
        return None
    cur = con.execute(
        "SELECT * FROM documents WHERE user_id = ? AND id = ?",
        (uid, int(doc_id)),
    )
    doc = cur.fetchone()
    cur.close()
    if not doc:
        return None
    cur = con.execute(
        "SELECT * FROM document_items WHERE document_id = ? ORDER BY line_no ASC, id ASC",
        (doc["id"],),
    )
    doc["items"] = cur.fetchall()
    cur.close()
    return doc


def delete_document(uid, doc_id):
    doc = get_document(uid, doc_id)
    if not doc:
        return
    cur = con.execute(
        "UPDATE calendar_entries SET document_id = NULL WHERE user_id = ? AND document_id = ?",
        (uid, doc["id"]),
    )
    cur.close()
    cur = con.execute("DELETE FROM document_items WHERE document_id = ?", (doc["id"],))
    cur.close()
    cur = con.execute(
        "DELETE FROM documents WHERE user_id = ? AND id = ?", (uid, doc["id"])
    )
    cur.close()
    con.commit()


# ---------------------------------------------------------------------------
# Accounts (Bank & Barcode Wallets) and Account-to-Account Transfers
# ---------------------------------------------------------------------------

def ensure_default_accounts(uid):
    if get_setting(uid, "accounts_seeded", "") == "1":
        return
    cur = con.execute("SELECT COUNT(*) AS n FROM accounts WHERE user_id = ?", (uid,))
    row = cur.fetchone()
    cur.close()
    if not row or to_int(row.get("n"), 0) == 0:
        for item in DEFAULT_ACCOUNTS:
            c2 = con.execute(
                """INSERT INTO accounts(
                    user_id, account_type, name, bank_name, branch_name,
                    deposit_type, account_number, account_holder,
                    initial_balance, balance_start_date, sort_order, memo
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    uid,
                    item["account_type"],
                    item["name"],
                    item["bank_name"],
                    item["branch_name"],
                    item["deposit_type"],
                    item["account_number"],
                    item["account_holder"],
                    0,
                    "",
                    item["sort_order"],
                    "",
                ),
            )
            c2.close()
        con.commit()
    set_setting(uid, "accounts_seeded", "1")


def list_accounts(uid):
    ensure_default_accounts(uid)
    cur = con.execute(
        "SELECT * FROM accounts WHERE user_id = ? ORDER BY sort_order ASC, id ASC",
        (uid,),
    )
    rows = cur.fetchall()
    cur.close()
    return rows


def get_account(uid, account_id):
    if not account_id:
        return None
    cur = con.execute(
        "SELECT * FROM accounts WHERE user_id = ? AND id = ?",
        (uid, int(account_id)),
    )
    row = cur.fetchone()
    cur.close()
    return row


def save_account(uid, data):
    ensure_default_accounts(uid)
    aid = to_int(data.get("id"), 0)
    account_type = (data.get("account_type") or "bank").strip()
    if account_type not in VALID_ACCOUNT_TYPES:
        account_type = "bank"

    bank_name = (data.get("bank_name") or "").strip()[:100]
    branch_name = (data.get("branch_name") or "").strip()[:100]
    deposit_type = (data.get("deposit_type") or "").strip()[:20]
    account_number = (data.get("account_number") or "").strip()[:40]
    account_holder = (data.get("account_holder") or "").strip()[:120]
    name = (data.get("name") or "").strip()[:160]

    if account_type != "bank":
        bank_name = ""
        branch_name = ""
        deposit_type = ""
        account_number = ""
        account_holder = ""

    if not name:
        if account_type == "bank" and bank_name:
            suffix = " ".join(p for p in (account_number, account_holder) if p)
            name = ("%s (%s)" % (bank_name, suffix)) if suffix else bank_name
            name = name[:160]
        else:
            raise ValueError("口座名を入力してください。")

    initial_balance = to_int(data.get("initial_balance"), 0)
    balance_start_date = (data.get("balance_start_date") or "").strip()
    if balance_start_date and not valid_date(balance_start_date):
        raise ValueError("残高登録開始日の形式が不正です（YYYY-MM-DD）。")

    sort_order = to_int(data.get("sort_order"), 0)
    memo = (data.get("memo") or "").strip()

    fields = (
        account_type,
        name,
        bank_name,
        branch_name,
        deposit_type,
        account_number,
        account_holder,
        initial_balance,
        balance_start_date,
        sort_order,
        memo,
    )

    if aid > 0 and get_account(uid, aid):
        cur = con.execute(
            """UPDATE accounts SET
                account_type=?, name=?, bank_name=?, branch_name=?,
                deposit_type=?, account_number=?, account_holder=?,
                initial_balance=?, balance_start_date=?, sort_order=?, memo=?
               WHERE user_id=? AND id=?""",
            fields + (uid, aid),
        )
        cur.close()
        con.commit()
        return aid

    cur = con.execute(
        """INSERT INTO accounts(
            user_id, account_type, name, bank_name, branch_name,
            deposit_type, account_number, account_holder,
            initial_balance, balance_start_date, sort_order, memo
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uid,) + fields,
    )
    new_id = cur.lastrowid
    cur.close()
    con.commit()
    return new_id


def delete_account(uid, account_id):
    aid = to_int(account_id, 0)
    if aid <= 0:
        return
    cur = con.execute(
        "UPDATE subscriptions SET account_id = NULL WHERE user_id = ? AND account_id = ?",
        (uid, aid),
    )
    cur.close()
    cur = con.execute(
        "UPDATE calendar_entries SET account_id = NULL WHERE user_id = ? AND account_id = ?",
        (uid, aid),
    )
    cur.close()
    cur = con.execute(
        "DELETE FROM account_transfers WHERE user_id = ? AND (from_account_id = ? OR to_account_id = ?)",
        (uid, aid, aid),
    )
    cur.close()
    cur = con.execute(
        "DELETE FROM accounts WHERE user_id = ? AND id = ?",
        (uid, aid),
    )
    cur.close()
    con.commit()


def list_account_transfers(uid, limit=200):
    cur = con.execute(
        """SELECT t.*,
                  fa.name AS from_account_name, fa.account_type AS from_account_type,
                  ta.name AS to_account_name, ta.account_type AS to_account_type
           FROM account_transfers t
           LEFT JOIN accounts fa ON fa.id = t.from_account_id AND fa.user_id = t.user_id
           LEFT JOIN accounts ta ON ta.id = t.to_account_id AND ta.user_id = t.user_id
           WHERE t.user_id = ?
           ORDER BY t.transfer_date DESC, t.id DESC
           LIMIT ?""",
        (uid, int(limit)),
    )
    rows = cur.fetchall()
    cur.close()
    return rows


def save_account_transfer(uid, data):
    transfer_date = (data.get("transfer_date") or "").strip()
    if not valid_date(transfer_date):
        raise ValueError("移動日付を正しく入力してください。")
    from_id = to_int(data.get("from_account_id"), 0)
    to_id = to_int(data.get("to_account_id"), 0)
    if from_id <= 0 or to_id <= 0:
        raise ValueError("移動元口座と移動先口座を選択してください。")
    if from_id == to_id:
        raise ValueError("移動元と移動先には別の口座を選択してください。")
    if not get_account(uid, from_id) or not get_account(uid, to_id):
        raise ValueError("選択された口座が見つかりません。")
    amount = to_int(data.get("amount"), 0)
    if amount <= 0:
        raise ValueError("移動金額は1円以上で入力してください。")
    memo = (data.get("memo") or "").strip()

    cur = con.execute(
        """INSERT INTO account_transfers(
            user_id, transfer_date, from_account_id, to_account_id, amount, memo
        ) VALUES(?,?,?,?,?,?)""",
        (uid, transfer_date, from_id, to_id, amount, memo),
    )
    new_id = cur.lastrowid
    cur.close()
    con.commit()
    return new_id


def delete_account_transfer(uid, transfer_id):
    tid = to_int(transfer_id, 0)
    if tid <= 0:
        return
    cur = con.execute(
        "DELETE FROM account_transfers WHERE user_id = ? AND id = ?",
        (uid, tid),
    )
    cur.close()
    con.commit()


def list_accounts_with_balances(uid):
    """Return all user accounts annotated with computed balances from balance_start_date onward."""
    accounts = list_accounts(uid)
    by_id = {}
    for acc in accounts:
        item = dict(acc)
        item["initial_balance"] = to_int(acc.get("initial_balance"), 0)
        item["balance_start_date"] = (acc.get("balance_start_date") or "").strip()
        item["balance_active"] = bool(valid_date(item["balance_start_date"]))
        item["deposit_total"] = 0
        item["withdrawal_total"] = 0
        item["transfer_in"] = 0
        item["transfer_out"] = 0
        item["current_balance"] = item["initial_balance"]
        by_id[item["id"]] = item

    if by_id:
        cur = con.execute(
            """SELECT account_id, entry_date, category, amount
               FROM calendar_entries
               WHERE user_id = ? AND account_id IS NOT NULL AND status = 'paid'""",
            (uid,),
        )
        entries = cur.fetchall()
        cur.close()

        for e in entries:
            acc = by_id.get(e.get("account_id"))
            if not acc or not acc["balance_active"]:
                continue
            edate = (e.get("entry_date") or "").strip()
            if not edate or edate < acc["balance_start_date"]:
                continue
            amt = to_int(e.get("amount"), 0)
            if (e.get("category") or "") == "billing":
                acc["deposit_total"] += amt
            else:
                acc["withdrawal_total"] += amt

        cur = con.execute(
            """SELECT transfer_date, from_account_id, to_account_id, amount
               FROM account_transfers
               WHERE user_id = ?""",
            (uid,),
        )
        transfers = cur.fetchall()
        cur.close()

        for t in transfers:
            tdate = (t.get("transfer_date") or "").strip()
            amt = to_int(t.get("amount"), 0)
            fa = by_id.get(t.get("from_account_id"))
            if fa and fa["balance_active"] and tdate >= fa["balance_start_date"]:
                fa["transfer_out"] += amt
            ta = by_id.get(t.get("to_account_id"))
            if ta and ta["balance_active"] and tdate >= ta["balance_start_date"]:
                ta["transfer_in"] += amt

        for acc in by_id.values():
            if acc["balance_active"]:
                acc["current_balance"] = (
                    acc["initial_balance"]
                    + acc["deposit_total"]
                    - acc["withdrawal_total"]
                    + acc["transfer_in"]
                    - acc["transfer_out"]
                )

    return [by_id[a["id"]] for a in accounts]
