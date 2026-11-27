"""Main HTTP request router for お茶碗勘定 (Ochawan Account) Standalone SQLite3 Edition."""

import base64
import json
import urllib.parse

from ochawan.auth import (
    cookie_user,
    create_session,
    create_user,
    current_token,
    delete_session,
    has_any_user,
    session_cookie_header,
    verify_login,
)
from ochawan.calendar_logic import build_annual_calendar_data
from ochawan.csv_import import (
    commit_csv_import,
    convert_entries_to_subscription,
    list_import_batches,
    merge_duplicate_subscriptions,
    parse_csv_for_preview,
    promote_recurring_entries_to_subscriptions,
    reset_calendar_and_subscriptions,
    rollback_import_batch,
)
from ochawan.db import con
from ochawan.documents import (
    build_invoice_draft_from_subscription,
    convert_estimate_to_invoice,
    render_printable_document,
    save_document,
)
from ochawan.http_utils import html_response, json_response, redirect
from ochawan.layout import layout
from ochawan.pages import (
    render_accounts_page,
    render_calendar_page,
    render_customers_settings_page,
    render_document_editor_page,
    render_documents_page,
    render_import_page,
    render_login_page,
    render_setup_page,
)
from ochawan.sample_data import reset_sample_data, seed_sample_data
from ochawan.store import (
    clear_holidays_in_range,
    delete_account,
    delete_account_transfer,
    delete_customer,
    delete_document,
    delete_entry,
    delete_subscription,
    get_account,
    get_customer,
    get_document,
    save_account,
    save_account_transfer,
    save_customer,
    save_oneoff_entry,
    save_settings_bulk,
    save_subscription,
    set_setting,
    to_int,
    upsert_holiday,
    upsert_subscription_override,
    valid_date,
)

_SHUTTING_DOWN = False


def mark_shutting_down():
    global _SHUTTING_DOWN
    _SHUTTING_DOWN = True


def reset_shutting_down():
    global _SHUTTING_DOWN
    _SHUTTING_DOWN = False


def _handle_setup(method, p):
    if method == "POST":
        login = (p.get("login") or "").strip()
        pw = p.get("password") or ""
        pw2 = p.get("password_confirm") or ""
        if pw != pw2:
            return html_response(render_setup_page("パスワードと確認用パスワードが一致しません。"))
        try:
            uid = create_user(login, pw)
            seed_sample_data(uid)
            token = create_session(uid)
            return redirect("/", [session_cookie_header(token)])
        except ValueError as exc:
            return html_response(render_setup_page(str(exc)))
    return html_response(render_setup_page())


def _handle_login(method, p):
    if method == "POST":
        user = verify_login(p.get("login", ""), p.get("password", ""))
        if user:
            token = create_session(user["id"])
            return redirect("/", [session_cookie_header(token)])
        return html_response(render_login_page("ログインIDまたはパスワードが正しくありません。"))
    return html_response(render_login_page())


def handle_request(method, query_params=None, post_params=None, cookie_header=""):
    """Handle one HTTP request and return a Response object."""
    q = query_params or {}
    p = post_params or {}
    method = (method or "GET").upper()
    a = (q.get("a") or "").strip()

    # 0. Lightweight status probe for browser-side shutdown/logout detection
    if a == "status":
        uid_now = None if _SHUTTING_DOWN else cookie_user(cookie_header)
        return json_response({"running": not _SHUTTING_DOWN, "logged_in": bool(uid_now)})

    # Ensure tables exist before checking user count
    con.ensure_schema()

    if not has_any_user():
        return _handle_setup(method, p)

    if a == "login":
        return _handle_login(method, p)

    if a == "logout":
        delete_session(current_token(cookie_header))
        return redirect("/", [session_cookie_header("", clear=True)])

    uid = cookie_user(cookie_header)
    if not uid:
        if a.startswith("api_"):
            return json_response({"ok": False, "error": "ログインが必要です。"}, status=401)
        return html_response(render_login_page())

    # -----------------------------------------------------------------------
    # JSON AJAX APIs (used by Annual Calendar UI)
    # -----------------------------------------------------------------------
    if a == "api_calendar":
        data = build_annual_calendar_data(uid, q.get("fy"), q.get("start_month"))
        return json_response({"ok": True, "calendar": data})

    if a == "api_fiscal_save" and method == "POST":
        sm = max(1, min(12, to_int(p.get("fiscal_start_month"), 1)))
        set_setting(uid, "fiscal_start_month", str(sm))
        data = build_annual_calendar_data(uid, p.get("fy"), sm)
        return json_response({"ok": True, "calendar": data})

    if a == "api_subsc_save" and method == "POST":
        try:
            sub_id = save_subscription(uid, p)
        except ValueError as exc:
            return json_response({"ok": False, "error": str(exc)}, status=400)
        data = build_annual_calendar_data(uid, p.get("fy"))
        return json_response({"ok": True, "id": sub_id, "calendar": data})

    if a == "api_subsc_delete" and method == "POST":
        sid = to_int(p.get("id"), 0)
        if sid > 0:
            delete_subscription(uid, sid)
        data = build_annual_calendar_data(uid, p.get("fy"))
        return json_response({"ok": True, "calendar": data})

    if a == "api_entry_override" and method == "POST":
        try:
            eid = upsert_subscription_override(uid, p)
        except ValueError as exc:
            return json_response({"ok": False, "error": str(exc)}, status=400)
        data = build_annual_calendar_data(uid, p.get("fy"))
        return json_response({"ok": True, "id": eid, "calendar": data})

    if a == "api_oneoff_save" and method == "POST":
        try:
            eid = save_oneoff_entry(uid, p)
        except ValueError as exc:
            return json_response({"ok": False, "error": str(exc)}, status=400)
        data = build_annual_calendar_data(uid, p.get("fy"))
        return json_response({"ok": True, "id": eid, "calendar": data})

    if a == "api_oneoff_to_subsc" and method == "POST":
        try:
            res = convert_entries_to_subscription(uid, p.get("id"), p.get("category", "subsc"))
        except ValueError as exc:
            return json_response({"ok": False, "error": str(exc)}, status=400)
        data = build_annual_calendar_data(uid, p.get("fy"))
        return json_response({"ok": True, "result": res, "calendar": data})

    if a == "api_entry_delete" and method == "POST":
        eid = to_int(p.get("id"), 0)
        if eid > 0:
            delete_entry(uid, eid)
        data = build_annual_calendar_data(uid, p.get("fy"))
        return json_response({"ok": True, "calendar": data})

    if a == "api_holiday_save" and method == "POST":
        day_str = (p.get("day") or "").strip()
        if not valid_date(day_str):
            return json_response({"ok": False, "error": "日付が不正です。"}, status=400)
        upsert_holiday(uid, day_str, p.get("name", ""))
        data = build_annual_calendar_data(uid, p.get("fy"))
        return json_response({"ok": True, "calendar": data})

    if a == "api_holiday_clear" and method == "POST":
        s_iso = (p.get("start") or "").strip()
        e_iso = (p.get("end") or "").strip()
        if valid_date(s_iso) and valid_date(e_iso):
            clear_holidays_in_range(uid, s_iso, e_iso)
        data = build_annual_calendar_data(uid, p.get("fy"))
        return json_response({"ok": True, "calendar": data})

    # -----------------------------------------------------------------------
    # CSV Import (Mizuho Bank, PayPay Bank, PayPay App)
    # -----------------------------------------------------------------------
    if a == "import":
        return html_response(render_import_page(uid, notice=q.get("msg", "")))

    if a == "api_csv_preview" and method == "POST":
        b64 = p.get("content_b64") or ""
        fname = (p.get("filename") or "").strip()
        try:
            raw = base64.b64decode(b64.encode("ascii"))
        except Exception:
            return json_response({"ok": False, "error": "CSVデータの読み込みに失敗しました。"}, status=400)
        try:
            preview = parse_csv_for_preview(uid, raw, filename=fname)
        except ValueError as exc:
            return json_response({"ok": False, "error": str(exc)}, status=400)
        return json_response({"ok": True, "preview": preview})

    if a == "api_csv_commit" and method == "POST":
        try:
            auto_promote = str(p.get("auto_promote", "1")).lower() not in ("0", "false", "no")
            res = commit_csv_import(
                uid,
                p.get("source", "csv"),
                p.get("filename", ""),
                p.get("items") or [],
                auto_promote=auto_promote,
            )
        except ValueError as exc:
            return json_response({"ok": False, "error": str(exc)}, status=400)
        return json_response({"ok": True, "result": res, "batches": list_import_batches(uid)})

    if a == "api_csv_promote" and method == "POST":
        merged = merge_duplicate_subscriptions(uid)
        promoted = promote_recurring_entries_to_subscriptions(uid)
        return json_response({"ok": True, "promoted": promoted, "merged": merged})

    if a == "api_reset_calendar" and method == "POST":
        res = reset_calendar_and_subscriptions(uid)
        return json_response({"ok": True, "result": res, "batches": list_import_batches(uid)})

    if a == "api_csv_rollback" and method == "POST":
        deleted = rollback_import_batch(uid, p.get("batch_id"))
        return json_response({"ok": True, "deleted": deleted, "batches": list_import_batches(uid)})

    # -----------------------------------------------------------------------
    # Documents (Invoices & Estimates)
    # -----------------------------------------------------------------------
    if a == "documents":
        return html_response(
            render_documents_page(
                uid,
                doc_type=q.get("type", ""),
                search=q.get("q", ""),
                status=q.get("status", ""),
                notice=q.get("msg", ""),
            )
        )

    if a == "doc_edit":
        doc_id = to_int(q.get("id"), 0)
        from_sub = to_int(q.get("from_sub"), 0)
        if doc_id > 0:
            doc = get_document(uid, doc_id)
            if not doc:
                return redirect("?a=documents&msg=" + urllib.parse.quote("対象の帳票が見つかりません。"))
            return html_response(render_document_editor_page(uid, doc=doc))
        if from_sub > 0:
            draft = build_invoice_draft_from_subscription(uid, from_sub, q.get("ym", ""))
            if draft:
                return html_response(render_document_editor_page(uid, doc=draft))
        return html_response(render_document_editor_page(uid, doc_type=q.get("type", "invoice")))

    if a == "doc_save" and method == "POST":
        items_raw = []
        try:
            items_raw = json.loads(p.get("items_json") or "[]")
        except ValueError:
            items_raw = []
        payload = dict(p)
        payload["items"] = items_raw
        try:
            doc_id = save_document(uid, payload)
        except ValueError as exc:
            return html_response(render_document_editor_page(uid, doc=payload, error_msg=str(exc)))
        if p.get("open_print") == "1":
            return redirect("?a=doc_print&id=" + str(doc_id))
        return redirect(
            "?a=documents&type="
            + urllib.parse.quote(payload.get("doc_type", "invoice"))
            + "&msg="
            + urllib.parse.quote("保存しました。")
        )

    if a == "doc_print":
        doc = get_document(uid, to_int(q.get("id"), 0))
        if not doc:
            return redirect("?a=documents")
        title = ("御見積書 " if doc["doc_type"] == "estimate" else "御請求書 ") + doc["doc_number"]
        body = render_printable_document(uid, doc)
        return html_response(layout(title, body, active_nav="documents", body_class="print-doc-page"))

    if a == "doc_convert" and method == "POST":
        try:
            new_id = convert_estimate_to_invoice(uid, to_int(p.get("id"), 0))
        except ValueError as exc:
            return redirect("?a=documents&msg=" + urllib.parse.quote(str(exc)))
        return redirect("?a=doc_edit&id=" + str(new_id))

    if a == "doc_status" and method == "POST":
        doc = get_document(uid, to_int(p.get("id"), 0))
        if doc:
            doc["status"] = p.get("status", "paid")
            save_document(uid, doc)
        return redirect("?a=documents&msg=" + urllib.parse.quote("ステータスを更新しました。"))

    if a == "doc_delete" and method == "POST":
        delete_document(uid, to_int(p.get("id"), 0))
        return redirect("?a=documents&msg=" + urllib.parse.quote("削除しました。"))

    # -----------------------------------------------------------------------
    # Accounts (Bank & Barcode Wallets, Balances, Account Transfers)
    # -----------------------------------------------------------------------
    if a == "accounts":
        edit_acc = get_account(uid, to_int(q.get("edit_aid"), 0)) if q.get("edit_aid") else None
        return html_response(render_accounts_page(uid, edit_account=edit_acc, notice=q.get("msg", "")))

    if a == "account_save" and method == "POST":
        try:
            save_account(uid, p)
        except ValueError as exc:
            return redirect("?a=accounts&msg=" + urllib.parse.quote(str(exc)))
        return redirect("?a=accounts&msg=" + urllib.parse.quote("口座を保存しました。"))

    if a == "account_delete" and method == "POST":
        delete_account(uid, to_int(p.get("id"), 0))
        return redirect("?a=accounts&msg=" + urllib.parse.quote("口座を削除しました。"))

    if a == "account_transfer_save" and method == "POST":
        try:
            save_account_transfer(uid, p)
        except ValueError as exc:
            return redirect("?a=accounts&msg=" + urllib.parse.quote(str(exc)))
        return redirect("?a=accounts&msg=" + urllib.parse.quote("口座間移動を登録しました。"))

    if a == "account_transfer_delete" and method == "POST":
        delete_account_transfer(uid, to_int(p.get("id"), 0))
        return redirect("?a=accounts&msg=" + urllib.parse.quote("移動履歴を削除しました。"))

    # -----------------------------------------------------------------------
    # Customers, Company Settings & Sample Data Reset
    # -----------------------------------------------------------------------
    if a == "customers":
        edit_c = get_customer(uid, to_int(q.get("edit_cid"), 0)) if q.get("edit_cid") else None
        return html_response(render_customers_settings_page(uid, edit_customer=edit_c, notice=q.get("msg", "")))

    if a == "customer_save" and method == "POST":
        try:
            save_customer(uid, p)
        except ValueError as exc:
            return redirect("?a=customers&msg=" + urllib.parse.quote(str(exc)))
        return redirect("?a=customers&msg=" + urllib.parse.quote("取引先を保存しました。"))

    if a == "customer_delete" and method == "POST":
        delete_customer(uid, to_int(p.get("id"), 0))
        return redirect("?a=customers&msg=" + urllib.parse.quote("取引先を削除しました。"))

    if a == "settings_save" and method == "POST":
        keys = (
            "company_name",
            "company_post",
            "company_add1",
            "company_add2",
            "company_telfax",
            "company_logo",
            "invoice_reg_no",
            "bank_account",
            "invoice_prefix",
            "estimate_prefix",
            "default_payment_terms",
            "default_valid_until",
            "default_invoice_note",
            "default_estimate_note",
        )
        save_settings_bulk(uid, {k: (p.get(k) or "").strip() for k in keys})
        # User saved own settings -> clear is_sample flag so sample reset won't wipe them
        cur = con.execute(
            "UPDATE settings SET is_sample = 0 WHERE user_id = ?",
            (uid,),
        )
        cur.close()
        con.commit()
        return redirect("?a=customers&msg=" + urllib.parse.quote("自社設定を保存しました。"))

    if a == "sample_reset" and method == "POST":
        res = reset_sample_data(uid)
        msg = "サンプルデータをリセットしました（削除件数: %d件）。ユーザーアカウントと手動登録データは保持されています。" % res["total"]
        return redirect("?a=customers&msg=" + urllib.parse.quote(msg))

    if a == "sample_reseed" and method == "POST":
        seed_sample_data(uid)
        return redirect("?a=customers&msg=" + urllib.parse.quote("サンプルデータを再投入しました。"))

    # -----------------------------------------------------------------------
    # Default: Main Annual Calendar Screen
    # -----------------------------------------------------------------------
    cal_data = build_annual_calendar_data(uid, q.get("fy"), q.get("start_month"))
    return html_response(render_calendar_page(uid, cal_data))
