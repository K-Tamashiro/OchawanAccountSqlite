"""Fictional sample dataset seeding and safe sample-only reset for お茶碗勘定."""

import datetime

from ochawan.db import con
from ochawan.documents import save_document
from ochawan.store import (
    ensure_payment_method,
    ensure_shop,
    save_account,
    save_customer,
    save_oneoff_entry,
    save_settings_bulk,
    save_subscription,
    upsert_holiday,
)


def _mark_sample(table, row_id):
    if not row_id:
        return
    cur = con.execute(
        "UPDATE " + table + " SET is_sample = 1 WHERE id = ?",
        (int(row_id),),
    )
    cur.close()


def seed_sample_data(uid, today=None):
    """Populate fictional sample company, accounts, customers, subscriptions, entries, docs, and holidays."""
    today = today or datetime.date.today()
    year = today.year
    month = today.month
    prev_y, prev_m = (year - 1, 12) if month == 1 else (year, month - 1)
    ym_cur = "%04d-%02d" % (year, month)
    ym_prev = "%04d-%02d" % (prev_y, prev_m)
    balance_start = "%04d-01-01" % year

    # 1. Sample company settings (marked is_sample=1)
    sample_settings = {
        "company_name": "サンプルデザイン工房（山田 太郎）",
        "company_post": "〒100-0001",
        "company_add1": "東京都千代田区サンプル1-2-3",
        "company_add2": "サンプルビル 4F",
        "company_telfax": "TEL: 03-0000-1234",
        "company_logo": "",
        "invoice_reg_no": "T1234567890123",
        "bank_account": "サンプル銀行 本店営業部（支店番号：001） 普通 1234567 名義：ヤマダ タロウ",
        "invoice_prefix": "INV-",
        "estimate_prefix": "EST-",
        "default_payment_terms": "翌月末日銀行振込",
        "default_valid_until": "発行日より30日間",
        "default_invoice_note": "振込手数料は貴社にてご負担願います。",
        "default_estimate_note": "ご不明な点がございましたらお気軽にお問い合わせください。",
    }
    save_settings_bulk(uid, sample_settings)
    for k in sample_settings:
        cur = con.execute(
            "UPDATE settings SET is_sample = 1 WHERE user_id = ? AND k = ?",
            (uid, k),
        )
        cur.close()

    # 2. Sample accounts (personal bank, business bank, barcode wallet)
    acc_personal = save_account(
        uid,
        {
            "account_type": "bank",
            "name": "サンプル銀行（個人用）",
            "bank_name": "サンプル銀行",
            "branch_name": "本店営業部",
            "deposit_type": "普通",
            "account_number": "1234567",
            "account_holder": "ヤマダ タロウ",
            "initial_balance": 450000,
            "balance_start_date": balance_start,
            "sort_order": 1,
            "memo": "生活費・個人サブスク引落用（サンプル）",
        },
    )
    _mark_sample("accounts", acc_personal)

    acc_business = save_account(
        uid,
        {
            "account_type": "bank",
            "name": "サンプル信用金庫（事業用）",
            "bank_name": "サンプル信用金庫",
            "branch_name": "中央支店",
            "deposit_type": "普通",
            "account_number": "7654321",
            "account_holder": "サンプルデザインコウボウ",
            "initial_balance": 1200000,
            "balance_start_date": balance_start,
            "sort_order": 2,
            "memo": "売上入金・事業経費用（サンプル）",
        },
    )
    _mark_sample("accounts", acc_business)

    acc_pay = save_account(
        uid,
        {
            "account_type": "barcode",
            "name": "サンプルPay",
            "initial_balance": 25000,
            "balance_start_date": balance_start,
            "sort_order": 3,
            "memo": "日常のバーコード決済用（サンプル）",
        },
    )
    _mark_sample("accounts", acc_pay)

    # 3. Sample customers
    cust_a = save_customer(
        uid,
        {
            "name": "株式会社サンプルソリューションズ",
            "department": "開発推進部",
            "contact_name": "佐藤 花子",
            "honorific": "御中",
            "postal_code": "〒150-0001",
            "address1": "東京都渋谷区サンプル東2-3-4",
            "address2": "サンプルタワー 8F",
            "tel": "03-0000-5678",
            "payment_terms": "翌月末日振込",
            "memo": "月次保守契約（サンプル取引先）",
        },
    )
    _mark_sample("customers", cust_a)

    cust_b = save_customer(
        uid,
        {
            "name": "サンプル企画株式会社",
            "department": "広報チーム",
            "contact_name": "鈴木 一郎",
            "honorific": "御中",
            "postal_code": "〒530-0001",
            "address1": "大阪府大阪市北区サンプル町5-6",
            "tel": "06-0000-9012",
            "payment_terms": "翌月末日振込",
            "memo": "半期Web保守契約（サンプル取引先）",
        },
    )
    _mark_sample("customers", cust_b)

    # 4. Sample subscriptions across all 3 categories
    sample_subs = [
        # Subsc
        {
            "category": "subsc",
            "name": "AIアシスタント Pro（サンプル）",
            "vendor": "Sample AI Inc.",
            "account_id": acc_business,
            "amount": 3000,
            "cycle": "monthly",
            "billing_day": 10,
            "holiday_rule": "none",
            "memo": "開発・文章作成支援ツール",
        },
        {
            "category": "subsc",
            "name": "クラウドストレージ 2TB（サンプル）",
            "vendor": "Sample Cloud",
            "account_id": acc_personal,
            "amount": 1300,
            "cycle": "monthly",
            "billing_day": 15,
            "holiday_rule": "none",
            "memo": "バックアップ用ストレージ",
        },
        {
            "category": "subsc",
            "name": "オフィススイート年額（サンプル）",
            "vendor": "Sample Office",
            "account_id": acc_business,
            "amount": 14900,
            "cycle": "yearly",
            "billing_day": 20,
            "billing_months": str(month),
            "holiday_rule": "none",
            "memo": "年1回更新の業務用ライセンス",
        },
        # Living
        {
            "category": "living",
            "name": "家賃（サンプル）",
            "vendor": "サンプル不動産管理",
            "account_id": acc_personal,
            "amount": 85000,
            "cycle": "monthly",
            "billing_day": 27,
            "holiday_rule": "prev",
            "memo": "銀行休業時は前営業日引落",
        },
        {
            "category": "living",
            "name": "電気代（サンプル）",
            "vendor": "サンプル電力",
            "account_id": acc_personal,
            "amount": 9500,
            "cycle": "monthly",
            "billing_day": 20,
            "holiday_rule": "next",
            "is_variable": 1,
            "memo": "月ごとに実績金額を上書き可能",
        },
        {
            "category": "living",
            "name": "スマホ・通信費（サンプル）",
            "vendor": "サンプルモバイル",
            "account_id": acc_personal,
            "amount": 4980,
            "cycle": "monthly",
            "billing_day": 26,
            "holiday_rule": "next",
            "memo": "携帯電話＋自宅回線",
        },
        # Billing
        {
            "category": "billing",
            "name": "システム保守料（サンプル）",
            "vendor": "株式会社サンプルソリューションズ",
            "customer_id": cust_a,
            "account_id": acc_business,
            "amount": 55000,
            "tax_mode": "inclusive",
            "cycle": "monthly",
            "billing_day": 25,
            "holiday_rule": "prev",
            "memo": "毎月の定額保守（ワンクリックで請求書作成）",
        },
        {
            "category": "billing",
            "name": "Webサイト半期保守（サンプル）",
            "vendor": "サンプル企画株式会社",
            "customer_id": cust_b,
            "account_id": acc_business,
            "amount": 120000,
            "tax_mode": "exclusive",
            "cycle": "semiannual",
            "billing_day": 0,
            "billing_months": "4,10",
            "holiday_rule": "prev",
            "memo": "4月・10月の半年ごと保守費",
        },
    ]
    billing_sub_id = None
    for idx, sub_payload in enumerate(sample_subs, 1):
        sub_payload["sort_order"] = idx
        sid = save_subscription(uid, sub_payload)
        _mark_sample("subscriptions", sid)
        if sub_payload["category"] == "billing" and billing_sub_id is None:
            billing_sub_id = sid

    # 5. Sample shopping & barcode entries
    for shop_name in ("Amazon", "スーパーマーケット", "コンビニ"):
        ensure_shop(uid, shop_name)
    for pm_name in ("サンプルPay", "クレジット決済", "現金"):
        ensure_payment_method(uid, pm_name)

    sample_entries = [
        {
            "entry_date": "%s-05" % ym_cur,
            "category": "oneoff",
            "title": "USB-Cハブ（サンプル）",
            "vendor": "Amazon",
            "payment_method": "クレジット決済",
            "account_id": acc_business,
            "amount": 3480,
            "status": "paid",
            "memo": "デスク周辺備品",
        },
        {
            "entry_date": "%s-12" % ym_cur,
            "category": "barcode",
            "title": "ランチ・コーヒー（サンプル）",
            "vendor": "コンビニ",
            "payment_method": "サンプルPay",
            "account_id": acc_pay,
            "amount": 850,
            "status": "paid",
            "memo": "昼食",
        },
        {
            "entry_date": "%s-14" % ym_cur,
            "category": "barcode",
            "title": "食料品・日用品（サンプル）",
            "vendor": "スーパーマーケット",
            "payment_method": "サンプルPay",
            "account_id": acc_pay,
            "amount": 2640,
            "status": "paid",
            "memo": "週末まとめ買い",
        },
        {
            "entry_date": "%s-18" % ym_prev,
            "category": "oneoff",
            "title": "コピー用紙・文具（サンプル）",
            "vendor": "Amazon",
            "payment_method": "クレジット決済",
            "account_id": acc_business,
            "amount": 1980,
            "status": "paid",
            "memo": "事務消耗品",
        },
    ]
    for ent in sample_entries:
        eid = save_oneoff_entry(uid, ent)
        _mark_sample("calendar_entries", eid)

    # 6. Sample invoice & estimate documents
    inv_id = save_document(
        uid,
        {
            "doc_type": "invoice",
            "issue_date": "%s-25" % ym_cur,
            "customer_id": cust_a,
            "customer_name": "株式会社サンプルソリューションズ",
            "customer_department": "開発推進部",
            "customer_contact": "佐藤 花子",
            "customer_honorific": "御中",
            "customer_postal": "〒150-0001",
            "customer_address1": "東京都渋谷区サンプル東2-3-4",
            "customer_address2": "サンプルタワー 8F",
            "subject": "%d年%d月分 システム保守業務（サンプル）" % (year, month),
            "payment_terms": "翌月末日振込",
            "tax_rate": 10,
            "bank_account": sample_settings["bank_account"],
            "include_receipt": 1,
            "status": "billed",
            "source_subscription_id": billing_sub_id,
            "source_month": ym_cur,
            "notes": sample_settings["default_invoice_note"],
            "items": [
                {
                    "item_name": "システム運用・保守サポート（%d年%d月分）" % (year, month),
                    "unit_price": 50000,
                    "quantity": "1",
                    "unit": "式",
                    "tax_type": "excl",
                },
            ],
        },
    )
    _mark_sample("documents", inv_id)

    est_id = save_document(
        uid,
        {
            "doc_type": "estimate",
            "issue_date": today.isoformat(),
            "customer_id": cust_b,
            "customer_name": "サンプル企画株式会社",
            "customer_department": "広報チーム",
            "customer_contact": "鈴木 一郎",
            "customer_honorific": "御中",
            "customer_postal": "〒530-0001",
            "customer_address1": "大阪府大阪市北区サンプル町5-6",
            "subject": "コーポレートサイト改修のお見積り（サンプル）",
            "valid_until": "発行日より30日間",
            "payment_terms": "納品翌月末日振込",
            "tax_rate": 10,
            "status": "sent",
            "notes": "ご承認後、一覧画面からワンクリックで請求書へ変換できます。",
            "items": [
                {
                    "item_name": "トップページデザイン改修",
                    "unit_price": 80000,
                    "quantity": "1",
                    "unit": "式",
                    "tax_type": "excl",
                },
                {
                    "item_name": "スマートフォン表示調整・検証",
                    "unit_price": 40000,
                    "quantity": "1",
                    "unit": "式",
                    "tax_type": "excl",
                },
            ],
        },
    )
    _mark_sample("documents", est_id)

    # Also mark any auto-created calendar override from the sample invoice
    cur = con.execute(
        "UPDATE calendar_entries SET is_sample = 1 WHERE user_id = ? AND document_id = ?",
        (uid, inv_id),
    )
    cur.close()

    # 7. Sample custom holidays
    sample_holidays = {
        "%04d-08-13" % year: "夏期休暇（サンプル）",
        "%04d-08-14" % year: "夏期休暇（サンプル）",
        "%04d-12-29" % year: "年末年始（サンプル）",
        "%04d-12-30" % year: "年末年始（サンプル）",
    }
    for day_iso, hname in sample_holidays.items():
        upsert_holiday(uid, day_iso, hname)
        cur = con.execute(
            "UPDATE holidays SET is_sample = 1 WHERE user_id = ? AND day = ?",
            (uid, day_iso),
        )
        cur.close()

    con.commit()


def sample_data_summary(uid):
    """Return counts of remaining sample records for the user."""
    tables = (
        "subscriptions",
        "calendar_entries",
        "documents",
        "customers",
        "accounts",
        "holidays",
        "settings",
    )
    counts = {}
    total = 0
    for tbl in tables:
        cur = con.execute(
            "SELECT COUNT(*) AS n FROM " + tbl + " WHERE user_id = ? AND is_sample = 1",
            (uid,),
        )
        row = cur.fetchone()
        cur.close()
        n = int(row["n"] if row else 0)
        counts[tbl] = n
        total += n
    counts["total"] = total
    return counts


def reset_sample_data(uid):
    """Delete ONLY sample data (is_sample=1). User accounts and manually created data stay intact."""
    deleted = {}

    # Delete line items belonging to sample documents first
    cur = con.execute(
        "DELETE FROM document_items WHERE document_id IN ("
        "SELECT id FROM documents WHERE user_id = ? AND is_sample = 1)",
        (uid,),
    )
    cur.close()

    for tbl in (
        "calendar_entries",
        "documents",
        "subscriptions",
        "account_transfers",
        "accounts",
        "customers",
        "holidays",
        "settings",
    ):
        cur = con.execute(
            "DELETE FROM " + tbl + " WHERE user_id = ? AND is_sample = 1",
            (uid,),
        )
        deleted[tbl] = cur.rowcount
        cur.close()

    con.commit()
    deleted["total"] = sum(deleted.values())
    return deleted
