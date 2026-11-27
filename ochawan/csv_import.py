"""CSV parser and importer for Mizuho Bank, PayPay Bank, and PayPay App history."""

import calendar
import collections
import csv
import datetime
import hashlib
import io
import re
import unicodedata

from ochawan.db import con
from ochawan.store import VALID_ENTRY_CATEGORIES, to_int, valid_date

SOURCE_LABELS = {
    "mizuho": "みずほ銀行",
    "paypay_bank": "PayPay銀行",
    "paypay_app": "PayPay取引履歴",
}

SUBSC_KEYWORDS = (
    "GOOGLE",
    "OPENAI",
    "CHATGPT",
    "ANTHROPIC",
    "CLAUDE",
    "MICROSOFT",
    "ADOBE",
    "APPLE",
    "DMM",
    "ソースネクスト",
    "ヤフー",
    "YAHOO",
    "GITHUB",
    "NETFLIX",
    "SPOTIFY",
    "ATOK",
    "JUSTSYSTEM",
    "LOLIPOP",
    "GMO",
    "MUUMUU",
    "XSERVER",
    "NOTION",
    "DROPBOX",
    "ノート",
    "NOTE",
    "CURSOR",
    "PERPLEXITY",
)

LIVING_KEYWORDS = (
    "ドコモ",
    "DOCOMO",
    "PITAPA",
    "電力",
    "関西電",
    "ガス",
    "水道",
    "家賃",
    "保険",
    "ＮＴＴ",
    "NTT",
    "ソフトバンク",
    "KDDI",
    "NHK",
)

SHOP_ALIASES = (
    ("AMAZON", "Amazon"),
)

# Trailing PayPay Bank V-Debit auth code like 4A238001 / 3A239001
VDEBIT_CODE_RE = re.compile(r"\s+[0-9A-Z]{6,10}$")


def decode_csv_bytes(raw_bytes):
    for enc in ("utf-8-sig", "cp932", "utf-8"):
        try:
            return raw_bytes.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("cp932", errors="replace"), "cp932"


def _nfkc(text):
    return unicodedata.normalize("NFKC", str(text or "")).strip()


def _parse_amount(raw):
    s = str(raw or "").replace(",", "").replace("¥", "").replace("￥", "").strip()
    if not s or s == "-":
        return 0
    try:
        return abs(int(float(s)))
    except ValueError:
        return 0


def _normalize_shop(name):
    norm = _nfkc(name)
    upper = norm.upper()
    for kw, alias in SHOP_ALIASES:
        if kw in upper:
            return alias
    # Trim branch suffix like "デイリーヤマザキ - 奈良中央市場前"
    if " - " in norm:
        return norm.split(" - ", 1)[0].strip()[:80]
    return norm[:80]


def _guess_category(text, default_cat="oneoff"):
    upper = _nfkc(text).upper()
    for kw in LIVING_KEYWORDS:
        if kw.upper() in upper:
            return "living"
    for kw in SUBSC_KEYWORDS:
        if kw.upper() in upper:
            return "subsc"
    return default_cat


def _existing_external_ids(uid):
    cur = con.execute(
        "SELECT external_id FROM calendar_entries WHERE user_id = ? AND external_id != ''",
        (uid,),
    )
    ids = {r["external_id"] for r in cur.fetchall()}
    cur.close()
    return ids


def _parse_mizuho(rows):
    header_idx = -1
    for i, r in enumerate(rows):
        if len(r) >= 6 and r[0].strip() == "明細通番" and r[1].strip() == "日付":
            header_idx = i
            break
    if header_idx < 0:
        return None

    items = []
    for idx, r in enumerate(rows[header_idx + 1 :], header_idx + 1):
        if len(r) < 6:
            continue
        seq = r[0].strip()
        raw_date = r[1].strip().replace(".", "-").replace("/", "-")
        if not valid_date(raw_date):
            continue
        out_amt = _parse_amount(r[2])
        in_amt = _parse_amount(r[3])
        raw_desc = r[5].strip()
        desc = _nfkc(raw_desc)
        upper = desc.upper()

        ext_id = "mizuho:" + (seq or hashlib.sha1(("|".join(r)).encode("utf-8")).hexdigest()[:16])
        direction = "out" if out_amt > 0 else "in"
        amount = out_amt if out_amt > 0 else in_amt
        if amount <= 0:
            continue

        skip_reason = ""
        if direction == "in":
            skip_reason = "入金"
        elif "PAYPAY" in upper:
            skip_reason = "PayPay振替"

        cat = "billing" if direction == "in" else _guess_category(desc, "oneoff")
        items.append(
            {
                "external_id": ext_id,
                "date": raw_date,
                "title": desc[:160],
                "vendor": _normalize_shop(desc),
                "payment_method": "みずほ銀行",
                "category": cat,
                "amount": amount,
                "direction": direction,
                "skip_reason": skip_reason,
                "memo": "みずほ銀行: " + desc,
            }
        )
    return items


def _parse_paypay_bank(rows):
    if not rows or len(rows[0]) < 10:
        return None
    if rows[0][0].strip() != "操作日(年)" or rows[0][7].strip() != "摘要":
        return None

    items = []
    for r in rows[1:]:
        if len(r) < 10:
            continue
        try:
            y, m, d = int(r[0]), int(r[1]), int(r[2])
            date_iso = "%04d-%02d-%02d" % (y, m, d)
        except ValueError:
            continue
        if not valid_date(date_iso):
            continue

        hh = r[3].strip().zfill(2)
        mm = r[4].strip().zfill(2)
        ss = r[5].strip().zfill(2)
        seq = r[6].strip()
        raw_desc = r[7].strip()
        out_amt = _parse_amount(r[8])
        in_amt = _parse_amount(r[9])
        memo_col = r[11].strip() if len(r) > 11 else ""

        direction = "out" if out_amt > 0 else "in"
        amount = out_amt if out_amt > 0 else in_amt
        if amount <= 0:
            continue

        ext_id = "ppbank:%s%s%s%s-%s" % (date_iso.replace("-", ""), hh, mm, ss, seq)
        desc = _nfkc(raw_desc)
        upper = desc.upper()

        is_vdebit = desc.startswith("Vデビット")
        clean_title = desc
        if is_vdebit:
            clean_title = re.sub(r"^Vデビット\s*", "", desc)
            clean_title = VDEBIT_CODE_RE.sub("", clean_title).strip()

        skip_reason = ""
        if direction == "in":
            skip_reason = "入金"
        elif "ATM出金" in upper or "ゆうちょATM" in upper or "E-NETATM" in upper:
            skip_reason = "ATM出金"
        elif upper.startswith("PAYPAY") or desc.startswith("振込 PayPay"):
            skip_reason = "PayPay振替"
        elif "決算お利息" in desc or "利息" in desc:
            skip_reason = "利息"
        elif desc.startswith("振込 ") or desc.startswith("振込\u3000"):
            skip_reason = "銀行振込"

        if is_vdebit:
            pay_method = "PayPay銀行Vデビット"
            cat = _guess_category(clean_title, "oneoff")
        else:
            pay_method = "PayPay銀行"
            cat = "billing" if direction == "in" else _guess_category(clean_title, "living")

        vendor = _normalize_shop(clean_title)
        memo_parts = ["PayPay銀行: " + desc]
        if memo_col:
            memo_parts.append(memo_col)

        items.append(
            {
                "external_id": ext_id,
                "date": date_iso,
                "title": (clean_title or desc)[:160],
                "vendor": vendor,
                "payment_method": pay_method,
                "category": cat,
                "amount": amount,
                "direction": direction,
                "skip_reason": skip_reason,
                "memo": " / ".join(memo_parts)[:240],
            }
        )
    return items


def _parse_paypay_app(rows):
    if not rows or len(rows[0]) < 13:
        return None
    if rows[0][0].strip() != "取引日" or rows[0][7].strip() != "取引内容":
        return None

    items = []
    for idx, r in enumerate(rows[1:], 1):
        if len(r) < 13:
            continue
        raw_dt = r[0].strip()
        date_iso = raw_dt[:10].replace("/", "-")
        if not valid_date(date_iso):
            continue

        out_amt = _parse_amount(r[1])
        in_amt = _parse_amount(r[2])
        tx_type = r[7].strip()
        merchant = _nfkc(r[8])
        tx_method = _nfkc(r[9])
        tx_no = r[12].strip()

        direction = "out" if out_amt > 0 else "in"
        amount = out_amt if out_amt > 0 else in_amt
        if amount <= 0:
            continue

        ext_id = "paypay:" + (
            ("%s:%s" % (tx_no, tx_type))
            if tx_no and tx_no != "-"
            else "%s-%d-%d" % (raw_dt, idx, amount)
        )

        skip_reason = ""
        if tx_type not in ("支払い", "請求書払い"):
            skip_reason = tx_type or "対象外"
        elif direction != "out":
            skip_reason = "入金"

        vendor = _normalize_shop(merchant)
        title = merchant if merchant and merchant != "-" else tx_type
        cat = "living" if tx_type == "請求書払い" else "barcode"

        memo = "PayPay(%s)" % tx_type
        if tx_method and tx_method != "-":
            memo += " " + tx_method
        if tx_no and tx_no != "-":
            memo += " #" + tx_no

        items.append(
            {
                "external_id": ext_id,
                "date": date_iso,
                "title": title[:160],
                "vendor": vendor,
                "payment_method": "PayPay",
                "category": cat,
                "amount": amount,
                "direction": direction,
                "skip_reason": skip_reason,
                "memo": memo[:240],
            }
        )
    return items


def parse_csv_for_preview(uid, raw_bytes, filename=""):
    """Auto-detect bank/PayPay CSV format and return preview payload with duplicate flags."""
    text, encoding = decode_csv_bytes(raw_bytes)
    rows = list(csv.reader(io.StringIO(text)))

    source = ""
    parsed = None
    for src_key, parser_fn in (
        ("paypay_app", _parse_paypay_app),
        ("paypay_bank", _parse_paypay_bank),
        ("mizuho", _parse_mizuho),
    ):
        res = parser_fn(rows)
        if res is not None:
            source = src_key
            parsed = res
            break

    if parsed is None:
        raise ValueError(
            "対応していないCSV形式です（みずほ銀行・PayPay銀行・PayPay取引履歴のCSVに対応しています）。"
        )

    existing = _existing_external_ids(uid)
    selected_count = 0
    selected_total = 0
    dup_count = 0
    excluded_count = 0

    for item in parsed:
        is_dup = item["external_id"] in existing
        item["already_imported"] = is_dup
        if is_dup:
            item["default_selected"] = False
            item["skip_reason"] = "取込済(重複)"
            dup_count += 1
        elif item["skip_reason"]:
            item["default_selected"] = False
            excluded_count += 1
        else:
            item["default_selected"] = True
            selected_count += 1
            selected_total += item["amount"]

    return {
        "source": source,
        "source_label": SOURCE_LABELS.get(source, source),
        "encoding": encoding,
        "filename": filename or "",
        "total_rows": len(parsed),
        "selected_count": selected_count,
        "selected_total": selected_total,
        "duplicate_count": dup_count,
        "excluded_count": excluded_count,
        "items": parsed,
    }


def commit_csv_import(uid, source, filename, items, auto_promote=True):
    """Insert selected preview items inside one transaction, skipping duplicates."""
    if not isinstance(items, list) or not items:
        raise ValueError("インポート対象の明細がありません。")

    existing = _existing_external_ids(uid)
    to_insert = []
    skipped = 0
    total_amount = 0

    for raw in items:
        ext_id = str(raw.get("external_id") or "").strip()[:120]
        if ext_id and ext_id in existing:
            skipped += 1
            continue
        date_iso = str(raw.get("date") or "").strip()
        if not valid_date(date_iso):
            skipped += 1
            continue
        amount = max(0, to_int(raw.get("amount"), 0))
        if amount <= 0:
            skipped += 1
            continue
        title = str(raw.get("title") or "").strip()[:200]
        if not title:
            skipped += 1
            continue
        cat = str(raw.get("category") or "oneoff").strip()
        if cat not in VALID_ENTRY_CATEGORIES:
            cat = "oneoff"
        vendor = str(raw.get("vendor") or "").strip()[:160]
        pay_method = str(raw.get("payment_method") or "").strip()[:80]
        memo = str(raw.get("memo") or "").strip()

        if ext_id:
            existing.add(ext_id)
        total_amount += amount
        to_insert.append(
            (date_iso[:7], date_iso, cat, title, vendor, pay_method, amount, ext_id, memo)
        )

    if not to_insert:
        return {
            "imported": 0,
            "skipped": skipped,
            "batch_id": None,
            "total_amount": 0,
            "promoted": [],
        }

    cur = con.execute(
        """INSERT INTO import_batches(user_id, source, filename, row_count, total_amount)
           VALUES(?, ?, ?, ?, ?)""",
        (uid, str(source or "csv")[:40], str(filename or "")[:255], len(to_insert), total_amount),
    )
    batch_id = cur.lastrowid
    cur.close()

    for ym, d_iso, cat, title, vendor, pay_method, amt, ext_id, memo in to_insert:
        c2 = con.execute(
            """INSERT INTO calendar_entries(
                user_id, entry_type, subscription_id, entry_month, entry_date,
                category, title, vendor, payment_method, amount, status,
                document_id, external_id, import_batch_id, memo
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                uid,
                "oneoff",
                None,
                ym,
                d_iso,
                cat,
                title,
                vendor,
                pay_method,
                amt,
                "paid",
                None,
                ext_id,
                batch_id,
                memo,
            ),
        )
        c2.close()

    con.commit()
    promoted = promote_recurring_entries_to_subscriptions(uid) if auto_promote else []
    return {
        "imported": len(to_insert),
        "skipped": skipped,
        "batch_id": batch_id,
        "total_amount": total_amount,
        "promoted": promoted,
    }


def promote_recurring_entries_to_subscriptions(uid):
    """Detect monthly recurring payments per payee and convert them to subscriptions.

    - Entries are grouped by payee name (not by exact amount), so FX-priced services and
      small price changes stay one subscription.
    - Payment dates shifted by a few days (weekends, month boundaries) count for the
      intended billing month.
    - Same-name subscriptions are merged first.
    """
    merged = merge_duplicate_subscriptions(uid, commit=False)

    cur = con.execute(
        """SELECT * FROM calendar_entries
           WHERE user_id = ?
             AND (entry_type = 'oneoff' OR (entry_type = 'override' AND external_id != ''))
             AND category != 'barcode' AND status != 'skipped'
           ORDER BY entry_date ASC, id ASC""",
        (uid,),
    )
    entries = cur.fetchall()
    cur.close()

    groups = collections.defaultdict(list)
    for e in entries:
        key = payee_key(e.get("title"))
        if not key or to_int(e.get("amount"), 0) <= 0:
            continue
        groups[key].append(e)

    # Latest imported date per payment method = "as of" date of the CSV data,
    # used to detect subscriptions that have stopped (cancelled) since.
    ref_dates = _import_reference_dates(uid)
    existing_subs = _subscriptions_by_payee(uid)

    promoted = []
    changed = bool(merged)
    for key, rows in groups.items():
        plan = _recurring_plan(rows)
        if plan is None:
            continue
        by_month, billing_day = plan
        rep_rows = list(by_month.values())
        latest = rep_rows[-1]
        title = (latest.get("title") or "").strip()
        amount = to_int(latest.get("amount"), 0)
        is_variable = 1 if len({to_int(r.get("amount"), 0) for r in rep_rows}) > 1 else 0
        earliest_date = rep_rows[0]["entry_date"]
        ref_date = ref_dates.get(latest.get("payment_method") or "") or ref_dates.get("", "")
        end_date = (
            latest["entry_date"] if _is_lapsed(latest["entry_date"], billing_day, ref_date) else ""
        )

        cat_counts = collections.Counter(r["category"] for r in rep_rows)
        top_cat = cat_counts.most_common(1)[0][0]
        sub_cat = "living" if top_cat == "living" else ("billing" if top_cat == "billing" else "subsc")

        pay_method = latest.get("payment_method") or ""
        memo_note = "CSV自動登録" + (" (" + pay_method + ")" if pay_method else "")

        existing = existing_subs.get(key)
        if existing:
            sub_id = existing["id"]
            sub_cat = existing["category"]
            # Keep auto-registered subscriptions in sync with newer CSV data
            if _is_auto_registered(existing):
                c_upd = con.execute(
                    """UPDATE subscriptions SET amount = ?, is_variable = ?, end_date = ?
                       WHERE user_id = ? AND id = ?""",
                    (
                        amount,
                        max(is_variable, to_int(existing.get("is_variable"), 0)),
                        end_date,
                        uid,
                        sub_id,
                    ),
                )
                c_upd.close()
                existing.update({"amount": amount, "end_date": end_date})
                changed = True
        else:
            sub_id = _insert_subscription(
                uid,
                sub_cat,
                title,
                latest.get("vendor") or "",
                amount,
                billing_day,
                earliest_date,
                end_date,
                is_variable,
                memo_note,
            )
            existing_subs[key] = {
                "id": sub_id,
                "name": title,
                "amount": amount,
                "category": sub_cat,
                "end_date": end_date,
                "memo": memo_note,
                "is_variable": is_variable,
            }

        linked_months = _link_rows_to_subscription(uid, sub_id, sub_cat, by_month)
        if linked_months > 0:
            changed = True
            promoted.append(
                {
                    "id": sub_id,
                    "name": title,
                    "amount": amount,
                    "billing_day": billing_day,
                    "category": sub_cat,
                    "months": linked_months,
                    "end_date": end_date,
                }
            )

    if changed:
        con.commit()
    return promoted


MIN_RECURRING_MONTHS = 3
LAPSE_GRACE_DAYS = 5
DAY_TOLERANCE = 3
AMOUNT_TOLERANCE = 0.25
MAX_ENTRIES_PER_MONTH = 2.0


def payee_key(name):
    """Normalized payee name: full/half width, case and spaces are ignored."""
    s = unicodedata.normalize("NFKC", str(name or "")).upper()
    return re.sub(r"[\s　・･]+", "", s)


def _is_auto_registered(sub):
    memo = sub.get("memo") or ""
    return memo.startswith("CSV自動登録") or memo.startswith("明細から登録")


def _usual_day(rows):
    days = [int(r["entry_date"][8:10]) for r in rows]
    return collections.Counter(days).most_common(1)[0][0]


def _billing_month(date_iso, usual_day):
    """Return (billing 'YYYY-MM', shift_days) when date_iso is within DAY_TOLERANCE days of the
    usual billing day (possibly in the neighbouring month), else (None, None)."""
    d = datetime.date.fromisoformat(date_iso)
    for k in sorted(range(-DAY_TOLERANCE, DAY_TOLERANCE + 1), key=lambda x: (abs(x), x)):
        c = d - datetime.timedelta(days=k)
        target = min(usual_day, calendar.monthrange(c.year, c.month)[1])
        if c.day == target:
            return "%04d-%02d" % (c.year, c.month), abs(k)
    return None, None


def _assign_billing_months(rows, usual_day):
    """Map billing month -> the entry closest to the usual day for that month."""
    best = {}
    for r in rows:
        ym, shift = _billing_month(r["entry_date"], usual_day)
        if ym is None:
            continue
        if ym not in best or shift < best[ym][0]:
            best[ym] = (shift, r)
    return collections.OrderedDict((ym, best[ym][1]) for ym in sorted(best))


def _recurring_plan(rows):
    """Return (OrderedDict billing_month -> entry, billing_day) for a monthly pattern, else None."""
    usual = _usual_day(rows)
    by_month = _assign_billing_months(rows, usual)
    run = _latest_consecutive_run(list(by_month.keys()))
    if not run:
        return None
    # Trim older months whose amount differs too much from the latest one (e.g. another plan)
    latest_amt = to_int(by_month[run[-1]]["amount"], 0)
    kept = []
    for ym in reversed(run):
        amt = to_int(by_month[ym]["amount"], 0)
        if latest_amt <= 0 or abs(amt - latest_amt) > latest_amt * AMOUNT_TOLERANCE:
            break
        kept.insert(0, ym)
    if len(kept) < MIN_RECURRING_MONTHS:
        return None
    # Frequent shopping at the same store is not a subscription
    kept_set = set(kept)
    in_period = [r for r in rows if r["entry_month"] in kept_set]
    if len(in_period) / float(len(kept)) > MAX_ENTRIES_PER_MONTH:
        return None
    return collections.OrderedDict((ym, by_month[ym]) for ym in kept), usual


def _subscriptions_by_payee(uid):
    cur = con.execute(
        "SELECT * FROM subscriptions WHERE user_id = ? AND cycle = 'monthly' ORDER BY id",
        (uid,),
    )
    subs = {}
    for r in cur.fetchall():
        subs.setdefault(payee_key(r["name"]), r)
    cur.close()
    return subs


def _insert_subscription(
    uid, category, name, vendor, amount, billing_day, start_date, end_date, is_variable, memo
):
    c_ins = con.execute(
        """INSERT INTO subscriptions(
            user_id, category, name, vendor, customer_id, amount,
            tax_mode, tax_rate, cycle, billing_day, holiday_rule, billing_months,
            start_date, end_date, is_variable, is_active, sort_order, memo
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            uid,
            category,
            name[:160],
            vendor[:160],
            None,
            amount,
            "inclusive",
            10,
            "monthly",
            billing_day,
            "none",
            "",
            start_date,
            end_date,
            is_variable,
            1,
            0,
            memo,
        ),
    )
    sub_id = c_ins.lastrowid
    c_ins.close()
    return sub_id


def _link_rows_to_subscription(uid, sub_id, category, by_month):
    """Turn each billing month's one-off entry into that subscription's actual for the month."""
    cur = con.execute(
        """SELECT entry_month FROM calendar_entries
           WHERE user_id = ? AND entry_type = 'override' AND subscription_id = ?""",
        (uid, sub_id),
    )
    taken = {r["entry_month"] for r in cur.fetchall()}
    cur.close()
    linked = 0
    for ym, row in by_month.items():
        if ym in taken or row["entry_type"] != "oneoff":
            continue
        c_upd = con.execute(
            """UPDATE calendar_entries
               SET entry_type = 'override', subscription_id = ?, category = ?, entry_month = ?
               WHERE user_id = ? AND id = ?""",
            (sub_id, category, ym, uid, row["id"]),
        )
        c_upd.close()
        taken.add(ym)
        linked += 1
    return linked


def merge_duplicate_subscriptions(uid, commit=True):
    """Merge subscriptions that share the same payee name (and cycle / customer / billing side).

    The oldest subscription is kept and the others' monthly actuals are moved to it.
    When both already have an actual for the same month, the extra payment is kept
    as a one-off entry so no money disappears from the totals."""
    cur = con.execute("SELECT * FROM subscriptions WHERE user_id = ? ORDER BY id", (uid,))
    subs = cur.fetchall()
    cur.close()

    groups = collections.OrderedDict()
    for s in subs:
        key = (
            payee_key(s["name"]),
            s.get("cycle") or "monthly",
            s["category"] == "billing",
            to_int(s.get("customer_id"), 0),
        )
        groups.setdefault(key, []).append(s)

    merged = []
    for group in groups.values():
        if len(group) < 2:
            continue
        keeper = group[0]
        others = group[1:]

        cur = con.execute(
            """SELECT DISTINCT entry_month FROM calendar_entries
               WHERE user_id = ? AND entry_type = 'override' AND subscription_id = ?""",
            (uid, keeper["id"]),
        )
        keeper_months = {r["entry_month"] for r in cur.fetchall()}
        cur.close()

        latest_sub, latest_date = keeper, _last_actual_date(uid, keeper["id"])
        for o in others:
            o_last = _last_actual_date(uid, o["id"])
            if o_last > latest_date:
                latest_sub, latest_date = o, o_last
            cur = con.execute(
                """SELECT id, entry_month FROM calendar_entries
                   WHERE user_id = ? AND entry_type = 'override' AND subscription_id = ?
                   ORDER BY entry_date""",
                (uid, o["id"]),
            )
            ovs = cur.fetchall()
            cur.close()
            for ov in ovs:
                if ov["entry_month"] in keeper_months:
                    c = con.execute(
                        """UPDATE calendar_entries SET entry_type = 'oneoff', subscription_id = NULL
                           WHERE user_id = ? AND id = ?""",
                        (uid, ov["id"]),
                    )
                else:
                    c = con.execute(
                        """UPDATE calendar_entries SET subscription_id = ?, category = ?
                           WHERE user_id = ? AND id = ?""",
                        (keeper["id"], keeper["category"], uid, ov["id"]),
                    )
                    keeper_months.add(ov["entry_month"])
                c.close()
            c = con.execute(
                """UPDATE documents SET source_subscription_id = ?
                   WHERE user_id = ? AND source_subscription_id = ?""",
                (keeper["id"], uid, o["id"]),
            )
            c.close()
            c = con.execute(
                "DELETE FROM subscriptions WHERE user_id = ? AND id = ?", (uid, o["id"])
            )
            c.close()

        starts = [s.get("start_date") or "" for s in group]
        ends = [s.get("end_date") or "" for s in group]
        amounts = {to_int(s.get("amount"), 0) for s in group}
        c = con.execute(
            """UPDATE subscriptions SET amount = ?, billing_day = ?, holiday_rule = ?,
                   start_date = ?, end_date = ?, is_variable = ?, is_active = ?
               WHERE user_id = ? AND id = ?""",
            (
                to_int(latest_sub.get("amount"), 0),
                to_int(latest_sub.get("billing_day"), 1),
                latest_sub.get("holiday_rule") or "none",
                "" if "" in starts else min(starts),
                "" if "" in ends else max(ends),
                1
                if len(amounts) > 1 or any(to_int(s.get("is_variable"), 0) for s in group)
                else 0,
                1 if any(to_int(s.get("is_active"), 1) for s in group) else 0,
                uid,
                keeper["id"],
            ),
        )
        c.close()
        merged.append({"id": keeper["id"], "name": keeper["name"], "merged": len(others)})

    if merged and commit:
        con.commit()
    return merged


def _last_actual_date(uid, sub_id):
    cur = con.execute(
        """SELECT MAX(entry_date) AS d FROM calendar_entries
           WHERE user_id = ? AND entry_type = 'override' AND subscription_id = ?""",
        (uid, sub_id),
    )
    row = cur.fetchone()
    cur.close()
    return (row and row["d"]) or ""


def _month_index(ym):
    return int(ym[:4]) * 12 + int(ym[5:7]) - 1


def _latest_consecutive_run(months):
    """Return the most recent run of consecutive 'YYYY-MM' months (sorted ascending)."""
    if not months:
        return []
    ordered = sorted(set(months))
    run = [ordered[-1]]
    for ym in reversed(ordered[:-1]):
        if _month_index(run[0]) - _month_index(ym) == 1:
            run.insert(0, ym)
        else:
            break
    return run


def _import_reference_dates(uid):
    """Latest imported entry date per payment method ('' key = latest overall)."""
    cur = con.execute(
        """SELECT payment_method, MAX(entry_date) AS last_date FROM calendar_entries
           WHERE user_id = ? AND external_id != ''
           GROUP BY payment_method""",
        (uid,),
    )
    refs = {}
    overall = ""
    for r in cur.fetchall():
        last = r["last_date"] or ""
        refs[r["payment_method"] or ""] = last
        overall = max(overall, last)
    cur.close()
    refs[""] = max(refs.get("", ""), overall)
    return refs


def _is_lapsed(latest_date, billing_day, ref_date):
    """True when the payment expected after latest_date is missing from data covering ref_date."""
    if not valid_date(latest_date) or not valid_date(ref_date):
        return False
    last = datetime.date.fromisoformat(latest_date)
    ny, nm = (last.year + 1, 1) if last.month == 12 else (last.year, last.month + 1)
    day = min(max(1, billing_day), calendar.monthrange(ny, nm)[1])
    next_expected = datetime.date(ny, nm, day)
    return datetime.date.fromisoformat(ref_date) > next_expected + datetime.timedelta(
        days=LAPSE_GRACE_DAYS
    )


def reset_calendar_and_subscriptions(uid):
    """Delete all calendar entries, subscriptions, and import batches for uid (preserving accounts, customers, docs, settings, holidays)."""
    c1 = con.execute("DELETE FROM calendar_entries WHERE user_id = ?", (uid,))
    del_entries = c1.rowcount
    c1.close()
    c2 = con.execute("DELETE FROM subscriptions WHERE user_id = ?", (uid,))
    del_subs = c2.rowcount
    c2.close()
    c3 = con.execute("DELETE FROM import_batches WHERE user_id = ?", (uid,))
    del_batches = c3.rowcount
    c3.close()
    con.commit()
    return {
        "deleted_entries": del_entries,
        "deleted_subscriptions": del_subs,
        "deleted_batches": del_batches,
    }


def list_import_batches(uid):
    cur = con.execute(
        "SELECT * FROM import_batches WHERE user_id = ? ORDER BY id DESC LIMIT 50",
        (uid,),
    )
    rows = cur.fetchall()
    cur.close()
    return rows


def rollback_import_batch(uid, batch_id):
    bid = to_int(batch_id, 0)
    if bid <= 0:
        return 0
    cur = con.execute(
        "DELETE FROM calendar_entries WHERE user_id = ? AND import_batch_id = ?",
        (uid, bid),
    )
    deleted = cur.rowcount
    cur.close()
    cur = con.execute(
        "DELETE FROM import_batches WHERE user_id = ? AND id = ?",
        (uid, bid),
    )
    cur.close()
    con.commit()
    return deleted


def convert_entries_to_subscription(uid, entry_id, category="subsc"):
    """Turn a one-off entry, together with every one-off entry of the same payee, into a
    monthly subscription. Each billing month's entry becomes that month's actual (override)."""
    if category not in ("subsc", "living", "billing"):
        category = "subsc"
    cur = con.execute(
        "SELECT * FROM calendar_entries WHERE user_id = ? AND id = ? AND entry_type = 'oneoff'",
        (uid, to_int(entry_id, 0)),
    )
    base = cur.fetchone()
    cur.close()
    if not base:
        raise ValueError("対象の明細が見つかりません。")
    key = payee_key(base.get("title"))
    if not key:
        raise ValueError("品名が空の明細はサブスクに変換できません。")

    merge_duplicate_subscriptions(uid, commit=False)

    cur = con.execute(
        """SELECT * FROM calendar_entries
           WHERE user_id = ? AND entry_type = 'oneoff' AND status != 'skipped'
           ORDER BY entry_date ASC, id ASC""",
        (uid,),
    )
    rows = [r for r in cur.fetchall() if payee_key(r.get("title")) == key]
    cur.close()

    usual = _usual_day(rows)
    by_month = dict(_assign_billing_months(rows, usual))
    # Entries far from the usual day still belong to this payee: use their own month if free
    linked_ids = {r["id"] for r in by_month.values()}
    for r in rows:
        if r["id"] not in linked_ids and r["entry_month"] not in by_month:
            by_month[r["entry_month"]] = r
            linked_ids.add(r["id"])
    by_month = collections.OrderedDict((ym, by_month[ym]) for ym in sorted(by_month))

    rep_rows = list(by_month.values())
    latest = max(rep_rows, key=lambda r: r["entry_date"])
    title = (latest.get("title") or "").strip()
    amount = to_int(latest.get("amount"), 0)
    is_variable = 1 if len({to_int(r.get("amount"), 0) for r in rep_rows}) > 1 else 0
    start_date = min(r["entry_date"] for r in rep_rows)

    end_date = ""
    if latest.get("external_id"):
        refs = _import_reference_dates(uid)
        ref_date = refs.get(latest.get("payment_method") or "") or refs.get("", "")
        if _is_lapsed(latest["entry_date"], usual, ref_date):
            end_date = latest["entry_date"]

    existing = _subscriptions_by_payee(uid).get(key)
    if existing:
        sub_id = existing["id"]
        category = existing["category"]
    else:
        pay_method = latest.get("payment_method") or ""
        sub_id = _insert_subscription(
            uid,
            category,
            title,
            latest.get("vendor") or "",
            amount,
            usual,
            start_date,
            end_date,
            is_variable,
            "明細から登録" + (" (" + pay_method + ")" if pay_method else ""),
        )

    linked = _link_rows_to_subscription(uid, sub_id, category, by_month)
    con.commit()
    return {
        "id": sub_id,
        "name": existing["name"] if existing else title,
        "category": category,
        "amount": amount,
        "billing_day": usual,
        "months": linked,
        "end_date": end_date,
        "reused": bool(existing),
    }
