"""12-month annual calendar projection engine for subscriptions, living costs, billing, and one-off orders."""

import calendar
import datetime
from decimal import Decimal, ROUND_DOWN

from ochawan.holidays import adjust_for_bank_holiday, national_holidays
from ochawan.store import (
    get_all_settings,
    list_accounts,
    list_entries_in_months,
    list_holidays,
    list_payment_methods,
    list_shops,
    list_subscriptions,
    to_int,
)


def default_fiscal_year(today, start_month):
    if today.month >= start_month:
        return today.year
    return today.year - 1


def fiscal_months(fy, start_month):
    """Return list of 12 (year, month) tuples for the fiscal year."""
    months = []
    y = fy
    m = start_month
    for _ in range(12):
        months.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return months


def _parse_months_csv(raw):
    out = []
    for part in str(raw or "").split(","):
        part = part.strip()
        if part.isdigit():
            val = int(part)
            if 1 <= val <= 12 and val not in out:
                out.append(val)
    return out


def _subscription_occurs_in_month(sub, year, month):
    """Return True if subscription occurs in (year, month)."""
    if not sub.get("is_active", 1):
        return False

    ym_first = "%04d-%02d-01" % (year, month)
    last_day = calendar.monthrange(year, month)[1]
    ym_last = "%04d-%02d-%02d" % (year, month, last_day)

    start_date = (sub.get("start_date") or "").strip()
    end_date = (sub.get("end_date") or "").strip()
    if start_date and ym_last < start_date:
        return False
    if end_date and ym_first > end_date:
        return False

    cycle = sub.get("cycle") or "monthly"
    if cycle == "monthly":
        return True

    explicit_months = _parse_months_csv(sub.get("billing_months"))
    if cycle == "custom_months":
        return month in explicit_months

    if cycle == "semiannual":
        if explicit_months:
            allowed = set()
            for am in explicit_months:
                allowed.add(am)
                allowed.add(((am - 1 + 6) % 12) + 1)
            return month in allowed
        anchor_m = int(start_date[5:7]) if len(start_date) >= 7 else 1
        return (month - anchor_m) % 6 == 0

    if cycle == "yearly":
        if explicit_months:
            return month in explicit_months
        anchor_m = int(start_date[5:7]) if len(start_date) >= 7 else 1
        return month == anchor_m

    return False


def _resolved_billing_date(year, month, billing_day, holiday_rule="none", holiday_cache=None):
    last_day = calendar.monthrange(year, month)[1]
    day = last_day if billing_day == 0 else min(max(1, billing_day), last_day)
    base_dt = datetime.date(year, month, day)
    adj_dt = adjust_for_bank_holiday(base_dt, holiday_rule, holiday_cache)
    return base_dt.isoformat(), adj_dt.isoformat()


def _shift_ym(year, month, delta):
    total = year * 12 + (month - 1) + delta
    return total // 12, (total % 12) + 1


def _gross_amount(amount, tax_mode="inclusive", tax_rate=10):
    """Return tax-included amount. Exclusive tax is rounded down to whole yen like documents.py."""
    base = to_int(amount, 0)
    if (tax_mode or "inclusive") == "exclusive":
        rate = max(0, min(100, to_int(tax_rate, 10)))
        tax = int(
            (Decimal(base) * Decimal(rate) / Decimal(100)).to_integral_value(
                rounding=ROUND_DOWN
            )
        )
        return base + tax
    return base


def build_annual_calendar_data(uid, fy_raw=None, start_month_raw=None):
    """Build complete 12-month calendar payload with per-month items, monthly totals, and annual totals."""
    settings = get_all_settings(uid)
    start_month = to_int(start_month_raw, to_int(settings.get("fiscal_start_month"), 1))
    start_month = max(1, min(12, start_month))

    today = datetime.date.today()
    fy = to_int(fy_raw, default_fiscal_year(today, start_month))
    fy = max(2020, min(2098, fy))

    ym_list = fiscal_months(fy, start_month)
    first_y, first_m = ym_list[0]
    last_y, last_m = ym_list[-1]
    last_dom = calendar.monthrange(last_y, last_m)[1]

    fy_start = "%04d-%02d-01" % (first_y, first_m)
    fy_end = "%04d-%02d-%02d" % (last_y, last_m, last_dom)
    start_ym = "%04d-%02d" % (first_y, first_m)
    end_ym = "%04d-%02d" % (last_y, last_m)
    target_yms = {"%04d-%02d" % (y, m) for y, m in ym_list}

    # Include adjacent months so bank-holiday shifts across month boundaries land in the target fiscal year
    prev_y, prev_m = _shift_ym(first_y, first_m, -1)
    next_y, next_m = _shift_ym(last_y, last_m, 1)
    scan_ym_list = [(prev_y, prev_m)] + ym_list + [(next_y, next_m)]
    scan_start_ym = "%04d-%02d" % (prev_y, prev_m)
    scan_end_ym = "%04d-%02d" % (next_y, next_m)

    # National + custom holidays covering displayed years (and adjacent boundary years)
    holiday_cache = {}
    official_holidays = {}
    for y in sorted({y for y, _ in ym_list}):
        hols_y = national_holidays(y)
        holiday_cache[y] = hols_y
        for d_obj, label in hols_y.items():
            official_holidays[d_obj.isoformat()] = label

    custom_holidays = list_holidays(uid)
    subs = list_subscriptions(uid, include_inactive=True)
    accounts = list_accounts(uid)
    account_name_map = {a["id"]: a["name"] for a in accounts}
    entries = list_entries_in_months(uid, scan_start_ym, scan_end_ym)

    overrides = {}
    oneoffs_by_month = {}
    for e in entries:
        if e["entry_type"] == "override" and e["subscription_id"]:
            overrides[(e["subscription_id"], e["entry_month"])] = e
        else:
            oneoffs_by_month.setdefault(e["entry_month"], []).append(e)

    items_by_month = {ym: [] for ym in target_yms}

    # 1. Expand active subscriptions (plus overrides) and place into their effective date's month
    for y, m in scan_ym_list:
        ym_str = "%04d-%02d" % (y, m)
        for sub in subs:
            ov = overrides.get((sub["id"], ym_str))
            occurs = _subscription_occurs_in_month(sub, y, m)
            if not occurs and ov is None:
                continue

            h_rule = sub.get("holiday_rule") or "none"
            scheduled_date, adjusted_date = _resolved_billing_date(
                y, m, to_int(sub.get("billing_day"), 1), h_rule, holiday_cache
            )
            # Check exact start_date / end_date boundary when no override exists
            if ov is None:
                sd = (sub.get("start_date") or "").strip()
                ed = (sub.get("end_date") or "").strip()
                if sd and scheduled_date < sd:
                    continue
                if ed and scheduled_date > ed:
                    continue

            eff_date = ov["entry_date"] if ov else adjusted_date
            eff_ym = eff_date[:7]
            if eff_ym not in target_yms:
                continue

            base_amount = to_int(sub.get("amount"), 0)
            tax_mode = sub.get("tax_mode") or "inclusive"
            tax_rate = to_int(sub.get("tax_rate"), 10)
            default_gross = _gross_amount(base_amount, tax_mode, tax_rate)
            eff_amount = ov["amount"] if ov else default_gross
            eff_status = ov["status"] if ov else "planned"
            eff_memo = ov["memo"] if ov else (sub.get("memo") or "")
            eff_doc_id = ov["document_id"] if ov else None
            eff_account_id = ov.get("account_id") if ov else sub.get("account_id")

            item = {
                "kind": "subscription",
                "subscription_id": sub["id"],
                "entry_id": ov["id"] if ov else None,
                "category": sub["category"],
                "name": sub["name"],
                "vendor": sub.get("vendor") or "",
                "payment_method": "",
                "account_id": eff_account_id,
                "account_name": account_name_map.get(eff_account_id, ""),
                "customer_id": sub.get("customer_id"),
                "customer_name": sub.get("customer_name") or "",
                "cycle": sub.get("cycle") or "monthly",
                "holiday_rule": h_rule,
                "tax_mode": tax_mode,
                "tax_rate": tax_rate,
                "scheduled_date": scheduled_date,
                "date": eff_date,
                "day": int(eff_date[8:10]),
                "month": ym_str,
                "amount": eff_amount,
                "default_amount": default_gross,
                "base_amount": base_amount,
                "is_variable": bool(sub.get("is_variable")),
                "is_overridden": ov is not None,
                "status": eff_status,
                "document_id": eff_doc_id,
                "memo": eff_memo,
            }
            items_by_month[eff_ym].append(item)

    # 2. Add shopping / barcode / one-off entries
    for ym_str in target_yms:
        for e in oneoffs_by_month.get(ym_str, []):
            e_acc_id = e.get("account_id")
            item = {
                "kind": "oneoff",
                "subscription_id": None,
                "entry_id": e["id"],
                "category": e.get("category") or "oneoff",
                "name": e.get("title") or "",
                "vendor": e.get("vendor") or "",
                "payment_method": e.get("payment_method") or "",
                "account_id": e_acc_id,
                "account_name": account_name_map.get(e_acc_id, ""),
                "customer_id": None,
                "customer_name": "",
                "cycle": "oneoff",
                "holiday_rule": "none",
                "scheduled_date": e["entry_date"],
                "date": e["entry_date"],
                "day": int(e["entry_date"][8:10]),
                "month": ym_str,
                "amount": to_int(e.get("amount"), 0),
                "default_amount": to_int(e.get("amount"), 0),
                "is_variable": False,
                "is_overridden": False,
                "status": e.get("status") or "paid",
                "document_id": e.get("document_id"),
                "memo": e.get("memo") or "",
            }
            items_by_month[ym_str].append(item)

    months_payload = []
    days_map = {}

    annual = {
        "subsc_total": 0,
        "living_total": 0,
        "oneoff_total": 0,
        "barcode_total": 0,
        "expense_total": 0,
        "billing_total": 0,
        "net_total": 0,
    }

    cat_rank = {"billing": 0, "living": 1, "subsc": 2, "oneoff": 3, "barcode": 4}

    for y, m in ym_list:
        ym_str = "%04d-%02d" % (y, m)
        month_items = items_by_month[ym_str]
        month_items.sort(
            key=lambda it: (cat_rank.get(it["category"], 9), it["date"], it["name"])
        )

        # Totals for this month (exclude skipped items)
        subsc_total = 0
        living_total = 0
        oneoff_total = 0
        barcode_total = 0
        billing_total = 0

        for it in month_items:
            days_map.setdefault(it["date"], []).append(it)
            if it["status"] == "skipped":
                continue
            amt = it["amount"]
            if it["category"] == "subsc":
                subsc_total += amt
            elif it["category"] == "living":
                living_total += amt
            elif it["category"] == "billing":
                billing_total += amt
            elif it["category"] == "barcode":
                barcode_total += amt
            else:
                oneoff_total += amt

        expense_total = subsc_total + living_total + oneoff_total + barcode_total
        net_total = billing_total - expense_total

        annual["subsc_total"] += subsc_total
        annual["living_total"] += living_total
        annual["oneoff_total"] += oneoff_total
        annual["barcode_total"] += barcode_total
        annual["expense_total"] += expense_total
        annual["billing_total"] += billing_total
        annual["net_total"] += net_total

        months_payload.append(
            {
                "year": y,
                "month": m,
                "ym": ym_str,
                "items": month_items,
                "totals": {
                    "subsc_total": subsc_total,
                    "living_total": living_total,
                    "oneoff_total": oneoff_total,
                    "barcode_total": barcode_total,
                    "expense_total": expense_total,
                    "billing_total": billing_total,
                    "net_total": net_total,
                },
            }
        )

    return {
        "fiscal_year": fy,
        "fiscal_start_month": start_month,
        "fy_start": fy_start,
        "fy_end": fy_end,
        "today": today.isoformat(),
        "official_holidays": official_holidays,
        "custom_holidays": custom_holidays,
        "months": months_payload,
        "days_map": days_map,
        "annual_totals": annual,
        "subscriptions": subs,
        "shops": list_shops(uid),
        "payment_methods": list_payment_methods(uid),
        "accounts": [
            {
                "id": a["id"],
                "account_type": a["account_type"],
                "name": a["name"],
                "balance_start_date": (a.get("balance_start_date") or "").strip(),
            }
            for a in accounts
        ],
    }
