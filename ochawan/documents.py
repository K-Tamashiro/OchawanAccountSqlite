"""Invoice, Estimate, and Receipt calculations, persistence, and M.xlsm-based A4 printable rendering."""

import calendar
import datetime
from decimal import Decimal, InvalidOperation, ROUND_DOWN

from ochawan.db import con
from ochawan.holidays import adjust_for_bank_holiday
from ochawan.http_utils import esc
from ochawan.store import (
    get_all_settings,
    get_customer,
    get_document,
    get_subscription,
    next_doc_number,
    to_int,
    upsert_subscription_override,
    valid_date,
)

DOC_STATUS_LABELS = {
    "draft": "下書き",
    "sent": "送付済",
    "accepted": "受注",
    "lost": "失注",
    "billed": "請求済",
    "paid": "入金済",
}

TAX_TYPE_LABELS = {
    "excl": "外税",
    "incl": "内税",
    "exempt": "非課税",
}


def _money(val):
    try:
        return "{:,.0f}".format(int(val or 0))
    except (ValueError, TypeError):
        return "0"


def _fmt_date_jp(iso):
    if not iso or len(iso) < 10:
        return iso or ""
    try:
        d = datetime.date.fromisoformat(iso[:10])
        return "%04d年%02d月%02d日" % (d.year, d.month, d.day)
    except ValueError:
        return iso


def _multiline_esc(text):
    return "<br>".join(esc(line) for line in str(text or "").splitlines())


def _parse_qty(raw):
    s = str(raw if raw is not None else "1").replace(",", "").strip()
    if not s:
        return Decimal("1"), "1"
    try:
        d = Decimal(s)
        if d < 0:
            d = Decimal("0")
        norm = format(d.normalize(), "f")
        if "." in norm:
            norm = norm.rstrip("0").rstrip(".")
        return d, norm or "0"
    except InvalidOperation:
        return Decimal("1"), "1"


def calculate_document_totals(items, tax_rate=10):
    """Calculate line amounts, inclusive/exclusive subtotals, tax, and grand total."""
    rate = Decimal(str(max(0, min(100, to_int(tax_rate, 10)))))
    normalized = []
    subtotal_incl = 0
    subtotal_excl = 0
    subtotal_exempt = 0

    for idx, raw in enumerate(items or [], 1):
        name = (raw.get("item_name") or "").strip()[:255]
        unit_price = to_int(raw.get("unit_price"), 0)
        qty_dec, qty_str = _parse_qty(raw.get("quantity", "1"))
        unit = (raw.get("unit") or "").strip()[:30]
        tax_type = (raw.get("tax_type") or "excl").strip()
        if tax_type not in ("excl", "incl", "exempt"):
            tax_type = "excl"

        if not name and unit_price == 0 and to_int(raw.get("amount"), 0) == 0:
            continue

        if raw.get("amount") not in (None, "") and unit_price == 0:
            amount = to_int(raw.get("amount"), 0)
        else:
            amount = int(
                (Decimal(unit_price) * qty_dec).to_integral_value(rounding=ROUND_DOWN)
            )

        if tax_type == "incl":
            subtotal_incl += amount
        elif tax_type == "exempt":
            subtotal_exempt += amount
        else:
            subtotal_excl += amount

        normalized.append(
            {
                "line_no": len(normalized) + 1,
                "item_name": name,
                "unit_price": unit_price,
                "quantity": qty_str,
                "unit": unit,
                "amount": amount,
                "tax_type": tax_type,
            }
        )

    ext_tax = int(
        (Decimal(subtotal_excl) * rate / Decimal(100)).to_integral_value(
            rounding=ROUND_DOWN
        )
    )
    incl_tax = (
        int(
            (Decimal(subtotal_incl) * rate / (Decimal(100) + rate)).to_integral_value(
                rounding=ROUND_DOWN
            )
        )
        if rate > 0
        else 0
    )
    total_amount = subtotal_incl + subtotal_excl + ext_tax + subtotal_exempt

    return {
        "items": normalized,
        "subtotal_incl": subtotal_incl,
        "subtotal_excl": subtotal_excl,
        "subtotal_exempt": subtotal_exempt,
        "tax_amount": ext_tax,
        "included_tax": incl_tax,
        "total_tax_display": ext_tax + incl_tax,
        "total_amount": total_amount,
    }


def save_document(uid, data):
    """Create or update an estimate/invoice along with its line items."""
    doc_id = to_int(data.get("id"), 0)
    doc_type = (data.get("doc_type") or "invoice").strip()
    if doc_type not in ("invoice", "estimate"):
        doc_type = "invoice"

    issue_date = (data.get("issue_date") or "").strip()
    if not valid_date(issue_date):
        issue_date = datetime.date.today().isoformat()

    doc_number = (data.get("doc_number") or "").strip()[:64]
    if not doc_number:
        doc_number = next_doc_number(uid, doc_type, issue_date)

    customer_id = to_int(data.get("customer_id"), 0) or None
    cust = get_customer(uid, customer_id) if customer_id else None

    def _cust_field(key, cust_key, default=""):
        v = (data.get(key) or "").strip()
        if v:
            return v
        if cust:
            return (cust.get(cust_key) or "").strip() or default
        return default

    customer_name = _cust_field("customer_name", "name", "")
    if not customer_name:
        raise ValueError("取引先名を入力（または選択）してください。")

    customer_department = _cust_field("customer_department", "department", "")
    customer_contact = _cust_field("customer_contact", "contact_name", "")
    customer_honorific = _cust_field("customer_honorific", "honorific", "御中")
    customer_postal = _cust_field("customer_postal", "postal_code", "")
    customer_address1 = _cust_field("customer_address1", "address1", "")
    customer_address2 = _cust_field("customer_address2", "address2", "")
    customer_telfax = (data.get("customer_telfax") or "").strip()
    if not customer_telfax and cust:
        parts = []
        if cust.get("tel"):
            parts.append("TEL:" + cust["tel"])
        if cust.get("fax"):
            parts.append("FAX:" + cust["fax"])
        customer_telfax = " / ".join(parts)

    tax_rate = max(0, min(100, to_int(data.get("tax_rate"), 10)))
    raw_items = data.get("items") or []
    calc = calculate_document_totals(raw_items, tax_rate=tax_rate)

    settings = get_all_settings(uid)
    bank_account = (data.get("bank_account") or "").strip() or settings.get("bank_account", "")

    status = (data.get("status") or ("draft" if doc_type == "estimate" else "billed")).strip()
    if status not in DOC_STATUS_LABELS:
        status = "draft"

    paid_date = (data.get("paid_date") or "").strip()
    if paid_date and not valid_date(paid_date):
        paid_date = ""
    if status == "paid" and not paid_date:
        paid_date = datetime.date.today().isoformat()

    include_receipt = 1 if str(data.get("include_receipt", "")).lower() in ("1", "true", "on", "yes") else 0
    receipt_date = (data.get("receipt_date") or "").strip()

    source_sub_id = to_int(data.get("source_subscription_id"), 0) or None
    source_month = (data.get("source_month") or "").strip()[:7]
    source_est_id = to_int(data.get("source_estimate_id"), 0) or None

    fields = (
        doc_type,
        doc_number,
        issue_date,
        customer_id,
        customer_name[:200],
        customer_department[:120],
        customer_contact[:120],
        customer_honorific[:20],
        customer_postal[:20],
        customer_address1[:255],
        customer_address2[:255],
        customer_telfax[:120],
        (data.get("subject") or "").strip()[:255],
        (data.get("delivery_date") or "").strip()[:80],
        (data.get("delivery_place") or "").strip()[:160],
        (data.get("payment_terms") or "").strip()[:160],
        (data.get("valid_until") or "").strip()[:80],
        (data.get("due_date") or "").strip()[:20],
        (data.get("prev_paid_date") or "").strip()[:20],
        to_int(data.get("prev_paid_amount"), 0),
        to_int(data.get("prev_balance"), 0),
        calc["subtotal_incl"],
        calc["subtotal_excl"],
        tax_rate,
        calc["tax_amount"],
        calc["total_amount"],
        bank_account[:255],
        include_receipt,
        receipt_date[:20],
        status,
        paid_date,
        source_sub_id,
        source_month,
        source_est_id,
        (data.get("notes") or "").strip(),
    )

    if doc_id > 0 and get_document(uid, doc_id):
        cur = con.execute(
            """UPDATE documents SET
                doc_type=?, doc_number=?, issue_date=?, customer_id=?,
                customer_name=?, customer_department=?, customer_contact=?, customer_honorific=?,
                customer_postal=?, customer_address1=?, customer_address2=?, customer_telfax=?,
                subject=?, delivery_date=?, delivery_place=?, payment_terms=?, valid_until=?,
                due_date=?, prev_paid_date=?, prev_paid_amount=?, prev_balance=?,
                subtotal_incl=?, subtotal_excl=?, tax_rate=?, tax_amount=?, total_amount=?,
                bank_account=?, include_receipt=?, receipt_date=?, status=?, paid_date=?,
                source_subscription_id=?, source_month=?, source_estimate_id=?, notes=?
               WHERE user_id=? AND id=?""",
            fields + (uid, doc_id),
        )
        cur.close()
        cur = con.execute("DELETE FROM document_items WHERE document_id = ?", (doc_id,))
        cur.close()
    else:
        cur = con.execute(
            """INSERT INTO documents(
                user_id, doc_type, doc_number, issue_date, customer_id,
                customer_name, customer_department, customer_contact, customer_honorific,
                customer_postal, customer_address1, customer_address2, customer_telfax,
                subject, delivery_date, delivery_place, payment_terms, valid_until,
                due_date, prev_paid_date, prev_paid_amount, prev_balance,
                subtotal_incl, subtotal_excl, tax_rate, tax_amount, total_amount,
                bank_account, include_receipt, receipt_date, status, paid_date,
                source_subscription_id, source_month, source_estimate_id, notes
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (uid,) + fields,
        )
        doc_id = cur.lastrowid
        cur.close()

    for it in calc["items"]:
        cur = con.execute(
            """INSERT INTO document_items(
                document_id, line_no, item_name, unit_price, quantity, unit, amount, tax_type
            ) VALUES(?,?,?,?,?,?,?,?)""",
            (
                doc_id,
                it["line_no"],
                it["item_name"],
                it["unit_price"],
                it["quantity"],
                it["unit"],
                it["amount"],
                it["tax_type"],
            ),
        )
        cur.close()
    con.commit()

    # Sync back to calendar_entries if linked to a billing subscription
    if doc_type == "invoice" and source_sub_id and source_month:
        sub = get_subscription(uid, source_sub_id)
        if sub:
            cal_status = "paid" if status == "paid" else "billed"
            upsert_subscription_override(
                uid,
                {
                    "subscription_id": source_sub_id,
                    "entry_month": source_month,
                    "entry_date": issue_date,
                    "amount": calc["total_amount"],
                    "status": cal_status,
                    "document_id": doc_id,
                    "memo": (data.get("subject") or "").strip(),
                },
            )

    return doc_id


def build_invoice_draft_from_subscription(uid, sub_id, ym_str=""):
    """Build an unsaved invoice draft dict pre-populated from a billing subscription."""
    sub = get_subscription(uid, sub_id)
    if not sub:
        return None
    today = datetime.date.today()
    if ym_str and len(ym_str) == 7:
        y, m = int(ym_str[:4]), int(ym_str[5:7])
    else:
        y, m = today.year, today.month
        ym_str = "%04d-%02d" % (y, m)

    bday = to_int(sub.get("billing_day"), 1)
    last_dom = calendar.monthrange(y, m)[1]
    day_num = last_dom if bday == 0 else min(max(1, bday), last_dom)
    h_rule = sub.get("holiday_rule") or "none"
    issue_dt = adjust_for_bank_holiday(datetime.date(y, m, day_num), h_rule)
    issue_date = issue_dt.isoformat()

    # Default due date: end of next month (adjusted by same bank holiday rule if configured)
    ny = y + (1 if m == 12 else 0)
    nm = 1 if m == 12 else m + 1
    due_base = datetime.date(ny, nm, calendar.monthrange(ny, nm)[1])
    due_date = adjust_for_bank_holiday(due_base, h_rule).isoformat()

    cust = get_customer(uid, sub.get("customer_id")) if sub.get("customer_id") else None
    settings = get_all_settings(uid)

    cycle = sub.get("cycle") or "monthly"
    if cycle == "semiannual":
        period_label = "%d年%d月期（半期）" % (y, m)
    elif cycle == "yearly":
        period_label = "%d年度" % y
    else:
        period_label = "%d年%d月分" % (y, m)

    subject = "%s %s" % (period_label, sub["name"])
    tax_type = "incl" if sub.get("tax_mode") == "inclusive" else "excl"

    telfax_parts = []
    if cust:
        if cust.get("tel"):
            telfax_parts.append("TEL:" + cust["tel"])
        if cust.get("fax"):
            telfax_parts.append("FAX:" + cust["fax"])

    return {
        "id": 0,
        "doc_type": "invoice",
        "doc_number": next_doc_number(uid, "invoice", issue_date),
        "issue_date": issue_date,
        "customer_id": cust["id"] if cust else None,
        "customer_name": (cust["name"] if cust else (sub.get("vendor") or "")),
        "customer_department": cust["department"] if cust else "",
        "customer_contact": cust["contact_name"] if cust else "",
        "customer_honorific": cust["honorific"] if cust else "御中",
        "customer_postal": cust["postal_code"] if cust else "",
        "customer_address1": cust["address1"] if cust else "",
        "customer_address2": cust["address2"] if cust else "",
        "customer_telfax": " / ".join(telfax_parts),
        "subject": subject,
        "delivery_date": "",
        "delivery_place": "",
        "payment_terms": (cust["payment_terms"] if cust and cust.get("payment_terms") else settings.get("default_payment_terms", "")),
        "valid_until": "",
        "due_date": due_date,
        "prev_paid_date": "",
        "prev_paid_amount": 0,
        "prev_balance": 0,
        "tax_rate": to_int(sub.get("tax_rate"), 10),
        "bank_account": settings.get("bank_account", ""),
        "include_receipt": 0,
        "receipt_date": "",
        "status": "billed",
        "paid_date": "",
        "source_subscription_id": sub["id"],
        "source_month": ym_str,
        "source_estimate_id": None,
        "notes": settings.get("default_invoice_note", ""),
        "items": [
            {
                "line_no": 1,
                "item_name": subject,
                "unit_price": to_int(sub.get("amount"), 0),
                "quantity": "1",
                "unit": "式",
                "amount": to_int(sub.get("amount"), 0),
                "tax_type": tax_type,
            }
        ],
    }


def convert_estimate_to_invoice(uid, estimate_id):
    """Create a saved invoice copied from an estimate and return the new invoice ID."""
    est = get_document(uid, estimate_id)
    if not est or est["doc_type"] != "estimate":
        raise ValueError("変換元の見積書が見つかりません。")
    today = datetime.date.today()
    issue_date = today.isoformat()
    ny = today.year + (1 if today.month == 12 else 0)
    nm = 1 if today.month == 12 else today.month + 1
    due_date = "%04d-%02d-%02d" % (ny, nm, calendar.monthrange(ny, nm)[1])
    settings = get_all_settings(uid)

    payload = {
        "doc_type": "invoice",
        "doc_number": next_doc_number(uid, "invoice", issue_date),
        "issue_date": issue_date,
        "customer_id": est.get("customer_id"),
        "customer_name": est.get("customer_name", ""),
        "customer_department": est.get("customer_department", ""),
        "customer_contact": est.get("customer_contact", ""),
        "customer_honorific": est.get("customer_honorific", "御中"),
        "customer_postal": est.get("customer_postal", ""),
        "customer_address1": est.get("customer_address1", ""),
        "customer_address2": est.get("customer_address2", ""),
        "customer_telfax": est.get("customer_telfax", ""),
        "subject": est.get("subject", ""),
        "payment_terms": est.get("payment_terms", ""),
        "due_date": due_date,
        "tax_rate": est.get("tax_rate", 10),
        "bank_account": settings.get("bank_account", ""),
        "status": "billed",
        "source_estimate_id": est["id"],
        "notes": est.get("notes") or settings.get("default_invoice_note", ""),
        "items": est.get("items") or [],
    }
    return save_document(uid, payload)


def _safe_logo_src(raw):
    val = (raw or "").strip()
    if not val:
        return ""
    if val.startswith("images/") and ".." not in val:
        return val
    if val.startswith("data:image/"):
        return val
    return ""


def render_printable_document(uid, doc):
    """Render printable A4 Estimate or Invoice (+ optional Receipt) modeled on M.xlsm."""
    settings = get_all_settings(uid)
    logo_src = _safe_logo_src(settings.get("company_logo", ""))
    is_est = doc["doc_type"] == "estimate"
    title_text = "御 見 積 書" if is_est else "御 請 求 書"
    lead_text = (
        "下記の通り御見積申し上げます。"
        if is_est
        else "下記の通り、ご請求申し上げます。"
    )
    total_label = "御見積総額" if is_est else "ご請求合計"

    items = doc.get("items") or []
    calc = calculate_document_totals(items, doc.get("tax_rate", 10))
    tax_rate = to_int(doc.get("tax_rate"), 10)

    # Pad to at least 12 rows (up to 20 like M.xlsm) for crisp A4 sheet appearance
    min_rows = 12 if not doc.get("include_receipt") else 10
    rows_html = []
    for i in range(max(min_rows, len(items))):
        if i < len(items):
            it = items[i]
            t_lbl = TAX_TYPE_LABELS.get(it.get("tax_type", "excl"), "外税")
            rows_html.append(
                "<tr>"
                '<td class="doc-num-col">' + str(i + 1) + "</td>"
                "<td>" + esc(it.get("item_name", "")) + "</td>"
                '<td class="num">' + (_money(it.get("unit_price")) if it.get("unit_price") else "") + "</td>"
                '<td class="num">' + esc(it.get("quantity", "")) + "</td>"
                '<td class="center">' + esc(it.get("unit", "")) + "</td>"
                '<td class="num">' + _money(it.get("amount")) + "</td>"
                '<td class="center">' + esc(t_lbl) + "</td>"
                "</tr>"
            )
        else:
            rows_html.append(
                "<tr>"
                '<td class="doc-num-col">' + str(i + 1) + "</td>"
                "<td>&nbsp;</td><td></td><td></td><td></td><td></td><td></td>"
                "</tr>"
            )

    # Customer address block
    cust_lines = []
    if doc.get("customer_postal"):
        cust_lines.append(esc(doc["customer_postal"]))
    if doc.get("customer_address1"):
        cust_lines.append(esc(doc["customer_address1"]))
    if doc.get("customer_address2"):
        cust_lines.append(esc(doc["customer_address2"]))
    cust_sub = []
    if doc.get("customer_department"):
        cust_sub.append(esc(doc["customer_department"]))
    if doc.get("customer_contact"):
        cust_sub.append(esc(doc["customer_contact"]) + " 様")

    # Sender (own company) block
    sender_lines = []
    if settings.get("company_name"):
        sender_lines.append('<div class="doc-sender-name">' + esc(settings["company_name"]) + "</div>")
    if settings.get("company_post"):
        sender_lines.append("<div>" + esc(settings["company_post"]) + "</div>")
    if settings.get("company_add1"):
        sender_lines.append("<div>" + esc(settings["company_add1"]) + "</div>")
    if settings.get("company_add2"):
        sender_lines.append("<div>" + esc(settings["company_add2"]) + "</div>")
    if settings.get("company_telfax"):
        sender_lines.append("<div>" + esc(settings["company_telfax"]) + "</div>")
    if settings.get("invoice_reg_no"):
        sender_lines.append("<div>登録番号：" + esc(settings["invoice_reg_no"]) + "</div>")

    # Estimate metadata fields vs Invoice metadata fields
    if is_est:
        meta_rows = (
            '<table class="doc-meta-table">'
            "<tr><th>件名</th><td>" + esc(doc.get("subject", "")) + "</td></tr>"
            "<tr><th>納品日 / 納期</th><td>" + esc(doc.get("delivery_date", "")) + "</td></tr>"
            "<tr><th>受渡場所</th><td>" + esc(doc.get("delivery_place", "")) + "</td></tr>"
            "<tr><th>支払条件</th><td>" + esc(doc.get("payment_terms", "")) + "</td></tr>"
            "<tr><th>見積有効期限</th><td>" + esc(doc.get("valid_until", "")) + "</td></tr>"
            "</table>"
        )
        tax_note = "【内消費税 ￥" + _money(calc["total_tax_display"]) + "】"
    else:
        meta_rows = (
            '<table class="doc-meta-table">'
            "<tr><th>件名</th><td>" + esc(doc.get("subject", "")) + "</td></tr>"
            "<tr><th>お支払期限</th><td>" + esc(_fmt_date_jp(doc.get("due_date", ""))) + "</td></tr>"
            "<tr><th>支払条件</th><td>" + esc(doc.get("payment_terms", "")) + "</td></tr>"
            "</table>"
        )
        tax_note = "（税込）"

    # Invoice billing summary + bank block (M.xlsm rows 43-47)
    invoice_footer_html = ""
    if not is_est:
        prev_block = ""
        if doc.get("prev_paid_date") or doc.get("prev_paid_amount") or doc.get("prev_balance"):
            prev_block = (
                '<table class="doc-billing-summary">'
                "<tr><th>前回入金日</th><th>前回入金額</th><th>繰越残高</th><th>今回請求額</th><th>今回入金依頼日</th><th>今回ご請求合計</th></tr>"
                "<tr>"
                "<td>" + esc(_fmt_date_jp(doc.get("prev_paid_date", ""))) + "</td>"
                '<td class="num">￥' + _money(doc.get("prev_paid_amount")) + "</td>"
                '<td class="num">￥' + _money(doc.get("prev_balance")) + "</td>"
                '<td class="num">￥' + _money(doc.get("total_amount")) + "</td>"
                "<td>" + esc(_fmt_date_jp(doc.get("due_date", ""))) + "</td>"
                '<td class="num bold">￥' + _money(to_int(doc.get("prev_balance"), 0) + to_int(doc.get("total_amount"), 0)) + "</td>"
                "</tr></table>"
            )
        bank_text = (doc.get("bank_account") or settings.get("bank_account") or "").strip()
        bank_block = (
            '<div class="doc-bank-box"><strong>お振込先：</strong>' + esc(bank_text) + "</div>"
            if bank_text
            else ""
        )
        invoice_footer_html = prev_block + bank_block

    # Optional Receipt section at bottom of Invoice (M.xlsm rows 50-59)
    receipt_html = ""
    if not is_est and doc.get("include_receipt"):
        r_date = _fmt_date_jp(doc.get("receipt_date") or doc.get("paid_date") or doc.get("issue_date"))
        receipt_logo_html = (
            '<div class="doc-receipt-logo-wrap"><img src="'
            + esc(logo_src)
            + '" alt="'
            + esc(settings.get("company_name", "ロゴ"))
            + '" class="doc-receipt-logo"></div>'
            if logo_src
            else ""
        )
        receipt_html = (
            '<div class="doc-receipt-cut"><span>キリトリ線</span></div>'
            '<section class="doc-receipt-box">'
            '<div class="doc-receipt-head">'
            '<h2>領　収　書</h2>'
            '<div class="doc-receipt-no">№ ' + esc(doc.get("doc_number", "")) + "</div>"
            "</div>"
            '<div class="doc-receipt-recipient">' + esc(doc.get("customer_name", "")) + "　様</div>"
            '<div class="doc-receipt-amount"><span>★</span><span>￥' + _money(doc.get("total_amount")) + "－</span></div>"
            '<div class="doc-receipt-meta">'
            '<div class="doc-receipt-note-row">'
            '<div>但　' + esc(doc.get("subject", "")) + "</div>"
            '<div class="doc-receipt-date-line">' + esc(r_date) + "<br>上記正に領収いたしました。</div>"
            "</div>"
            '<div class="doc-receipt-bottom">'
            '<div class="doc-stamp-box">収入<br>印紙</div>'
            '<div class="doc-receipt-issuer">'
            + (
                '<div class="doc-receipt-addr">'
                + esc(settings.get("company_add1", "")) + " " + esc(settings.get("company_add2", ""))
                + "</div>"
                if (settings.get("company_add1") or settings.get("company_add2"))
                else ""
            )
            + (
                '<div class="doc-receipt-telfax">' + esc(settings.get("company_telfax", "")) + "</div>"
                if settings.get("company_telfax")
                else ""
            )
            + (
                receipt_logo_html
                if receipt_logo_html
                else "<strong>" + esc(settings.get("company_name", "")) + "</strong>"
            )
            + "</div></div></div></section>"
        )

    # Bottom-right logo under grand total (M.xlsm Estimate / Invoice without receipt)
    bottom_logo_html = ""
    if logo_src and (is_est or not doc.get("include_receipt")):
        bottom_logo_html = (
            '<div class="doc-bottom-logo-wrap"><img src="'
            + esc(logo_src)
            + '" alt="'
            + esc(settings.get("company_name", "ロゴ"))
            + '" class="doc-bottom-logo"></div>'
        )

    return (
        '<div class="print-toolbar no-print">'
        '<a href="?a=documents&type=' + esc(doc["doc_type"]) + '" class="btn secondary-btn">← 履歴一覧へ戻る</a>'
        '<a href="?a=doc_edit&id=' + str(doc["id"]) + '" class="btn secondary-btn">編集する</a>'
        '<button type="button" class="btn primary-btn" onclick="window.print()">印刷 / PDF保存</button>'
        "</div>"
        '<article class="doc-sheet">'
        '<div class="doc-top-meta">'
        '<span>№ ' + esc(doc.get("doc_number", "")) + "</span>"
        '<span>発行日：' + esc(_fmt_date_jp(doc.get("issue_date", ""))) + "</span>"
        "</div>"
        '<h1 class="doc-title">' + title_text + "</h1>"
        '<div class="doc-header-grid">'
        '<div class="doc-left-col">'
        + ('<div class="doc-cust-addr">' + "<br>".join(cust_lines) + "</div>" if cust_lines else "")
        + '<div class="doc-recipient">'
        + esc(doc.get("customer_name", ""))
        + ' <span class="doc-honorific">'
        + esc(doc.get("customer_honorific", "御中"))
        + "</span></div>"
        + ('<div class="doc-cust-sub">' + "　".join(cust_sub) + "</div>" if cust_sub else "")
        + '<p class="doc-lead">' + lead_text + "</p>"
        + meta_rows
        + '<div class="doc-total-banner">'
        '<span class="doc-total-label">' + total_label + "</span>"
        '<span class="doc-total-value">￥' + _money(doc.get("total_amount")) + "－</span>"
        '<span class="doc-total-tax">' + esc(tax_note) + "</span>"
        "</div>"
        "</div>"
        '<div class="doc-right-col">'
        + "".join(sender_lines)
        + '<div class="doc-stamps"><span></span><span></span><span></span></div>'
        "</div>"
        "</div>"
        '<table class="doc-items-table">'
        "<thead><tr>"
        '<th style="width:5%">No</th>'
        '<th style="width:45%">品名 / 内容</th>'
        '<th style="width:14%">単価</th>'
        '<th style="width:9%">数量</th>'
        '<th style="width:7%">単位</th>'
        '<th style="width:14%">金額</th>'
        '<th style="width:6%">税</th>'
        "</tr></thead>"
        "<tbody>" + "".join(rows_html) + "</tbody>"
        "</table>"
        '<div class="doc-bottom-grid">'
        '<div class="doc-notes-box"><strong>備考</strong><div class="doc-notes-body">'
        + _multiline_esc(doc.get("notes", ""))
        + "</div></div>"
        '<table class="doc-totals-table">'
        "<tr><th>内税合計</th><td>￥" + _money(calc["subtotal_incl"]) + "</td></tr>"
        "<tr><th>外税合計</th><td>￥" + _money(calc["subtotal_excl"]) + "</td></tr>"
        "<tr><th>消費税（" + str(tax_rate) + "%）</th><td>￥" + _money(calc["tax_amount"]) + "</td></tr>"
        '<tr class="grand"><th>総合計</th><td>￥' + _money(calc["total_amount"]) + "</td></tr>"
        "</table>"
        "</div>"
        + invoice_footer_html
        + bottom_logo_html
        + receipt_html
        + "</article>"
    )
