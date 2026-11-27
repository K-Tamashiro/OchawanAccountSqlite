"""Automated unit and end-to-end tests for お茶碗勘定 (Ochawan Account) SQLite3 Edition."""

import base64
import datetime
import json
import threading
import unittest
import urllib.parse
import urllib.request

from ochawan import application, db
from ochawan.holidays import national_holidays
from ochawan.sample_data import sample_data_summary
from ochawan.server import create_server
from ochawan.version import COOKIE_NAME


class OchawanStandaloneTest(unittest.TestCase):
    def setUp(self):
        db.configure(":memory:")
        application.reset_shutting_down()
        self.cookie = ""

    def tearDown(self):
        db.close_all()

    def _call(self, query="", method="GET", form_data=None, json_data=None, cookie=None):
        q = {
            k: v[-1]
            for k, v in urllib.parse.parse_qs(query, keep_blank_values=True).items()
        }
        p = json_data if json_data is not None else (form_data or {})
        ck = self.cookie if cookie is None else cookie
        resp = application.handle_request(method, q, p, ck)
        headers = {}
        for k, v in resp.headers:
            lk = k.lower()
            headers[lk] = v
            if lk == "set-cookie":
                pair = v.split(";", 1)[0]
                if pair.startswith(COOKIE_NAME + "="):
                    val = pair.split("=", 1)[1]
                    self.cookie = (COOKIE_NAME + "=" + val) if val else ""
        return resp.status, headers, resp.body.decode("utf-8", errors="replace")

    def _setup_account(self, login="admin", password="password123"):
        status, headers, _ = self._call(
            "a=setup",
            method="POST",
            form_data={
                "login": login,
                "password": password,
                "password_confirm": password,
            },
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("location"), "/")
        self.assertTrue(self.cookie.startswith(COOKIE_NAME + "="))

    def test_initial_setup_seeds_sample_data_and_safe_reset_preserves_user_data(self):
        # 1. First visit shows initial setup (no setup key needed)
        st, _, body = self._call()
        self.assertEqual(st, 200)
        self.assertIn("初期セットアップ", body)
        self.assertIn("お茶碗勘定", body)
        self.assertNotIn("初期設定キー", body)

        # Password mismatch fails cleanly
        st, _, body = self._call(
            "a=setup",
            method="POST",
            form_data={"login": "admin", "password": "password123", "password_confirm": "mismatch"},
        )
        self.assertEqual(st, 200)
        self.assertIn("一致しません", body)

        # 2. Successful setup auto-logs in and populates sample data
        self._setup_account()
        summary_before = sample_data_summary(1)
        self.assertGreater(summary_before["total"], 20)
        self.assertGreaterEqual(summary_before["subscriptions"], 6)
        self.assertGreaterEqual(summary_before["accounts"], 3)
        self.assertGreaterEqual(summary_before["customers"], 2)
        self.assertGreaterEqual(summary_before["documents"], 2)

        # 3. Main calendar page renders with branding & expandable mobile modal
        st, _, html = self._call()
        self.assertEqual(st, 200)
        self.assertIn("お茶碗勘定", html)
        self.assertIn("Ochawan Account", html)
        self.assertIn("images/ochawan.png", html)
        self.assertIn("day-quick-extra", html)

        # 4. User adds manual data (should survive sample reset)
        st, _, raw = self._call(
            "a=api_subsc_save",
            method="POST",
            json_data={
                "fy": 2026,
                "category": "subsc",
                "name": "手動登録ツール",
                "amount": 1500,
                "billing_day": 10,
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw)["ok"])

        st, _, raw = self._call(
            "a=api_oneoff_save",
            method="POST",
            json_data={
                "fy": 2026,
                "entry_date": "2026-05-01",
                "category": "oneoff",
                "title": "手動登録ノート",
                "amount": 600,
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw)["ok"])

        # Save user company settings -> clears is_sample on settings
        st, _, _ = self._call(
            "a=settings_save",
            method="POST",
            form_data={"company_name": "マイ工房"},
        )
        self.assertEqual(st, 303)

        # 5. Reset sample data
        st, _, _ = self._call("a=sample_reset", method="POST")
        self.assertEqual(st, 303)

        summary_after = sample_data_summary(1)
        self.assertEqual(summary_after["total"], 0)

        # Verify manual data and user account remain intact
        subs = db.con.execute("SELECT name FROM subscriptions WHERE user_id=1").fetchall()
        self.assertEqual([r["name"] for r in subs], ["手動登録ツール"])
        entries = db.con.execute("SELECT title FROM calendar_entries WHERE user_id=1").fetchall()
        self.assertEqual([r["title"] for r in entries], ["手動登録ノート"])
        comp = db.con.execute(
            "SELECT v FROM settings WHERE user_id=1 AND k='company_name'"
        ).fetchone()
        self.assertEqual(comp["v"], "マイ工房")
        users_cnt = db.con.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
        self.assertEqual(users_cnt, 1)

    def test_auth_logout_login_and_status_probe(self):
        self._setup_account("tester", "secret99")

        st, _, raw = self._call("a=status")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw), {"running": True, "logged_in": True})

        # Logout clears cookie and invalidates session
        st, _, _ = self._call("a=logout")
        self.assertEqual(st, 303)
        self.assertEqual(self.cookie, "")

        st, _, raw = self._call("a=status")
        self.assertEqual(json.loads(raw), {"running": True, "logged_in": False})

        # API without login returns 401
        st, _, _ = self._call("a=api_calendar")
        self.assertEqual(st, 401)

        # Login again
        st, _, _ = self._call(
            "a=login",
            method="POST",
            form_data={"login": "tester", "password": "secret99"},
        )
        self.assertEqual(st, 303)
        self.assertTrue(self.cookie.startswith(COOKIE_NAME + "="))

        # Shutdown flag reflected in status
        application.mark_shutting_down()
        st, _, raw = self._call("a=status")
        self.assertEqual(json.loads(raw), {"running": False, "logged_in": False})

    def test_calendar_accounts_documents_and_csv_import(self):
        self._setup_account()
        # Reset sample data to test cleanly from empty state
        self._call("a=sample_reset", method="POST")

        # Create bank account & transfer
        self._call(
            "a=account_save",
            method="POST",
            form_data={
                "account_type": "bank",
                "name": "テスト銀行",
                "initial_balance": "100000",
                "balance_start_date": "2026-01-01",
            },
        )
        acc_id = db.con.execute("SELECT id FROM accounts WHERE user_id=1").fetchone()["id"]

        # Create customer & billing subscription
        self._call(
            "a=customer_save",
            method="POST",
            form_data={"name": "テスト株式会社", "payment_terms": "翌月末日振込"},
        )
        cust_id = db.con.execute("SELECT id FROM customers WHERE user_id=1").fetchone()["id"]

        st, _, raw = self._call(
            "a=api_subsc_save",
            method="POST",
            json_data={
                "fy": 2026,
                "category": "billing",
                "name": "月次保守",
                "customer_id": cust_id,
                "account_id": acc_id,
                "amount": 50000,
                "cycle": "monthly",
                "billing_day": 25,
                "holiday_rule": "prev",
            },
        )
        self.assertEqual(st, 200)
        cal = json.loads(raw)["calendar"]
        self.assertEqual(cal["annual_totals"]["billing_total"], 50000 * 12)

        # Create estimate and convert to invoice
        items_json = json.dumps(
            [{"item_name": "Web構築", "unit_price": 100000, "quantity": "1", "unit": "式", "tax_type": "excl"}],
            ensure_ascii=False,
        )
        st, _, _ = self._call(
            "a=doc_save",
            method="POST",
            form_data={
                "doc_type": "estimate",
                "issue_date": "2026-05-10",
                "customer_id": str(cust_id),
                "customer_name": "テスト株式会社",
                "subject": "Web構築お見積り",
                "tax_rate": "10",
                "items_json": items_json,
            },
        )
        self.assertEqual(st, 303)
        est_id = db.con.execute("SELECT id FROM documents WHERE doc_type='estimate'").fetchone()["id"]

        st, headers, _ = self._call("a=doc_convert", method="POST", form_data={"id": str(est_id)})
        self.assertEqual(st, 303)
        self.assertIn("a=doc_edit&id=", headers.get("location", ""))

        # CSV preview & commit (PayPay Bank format)
        csv_text = (
            "操作日(年),操作日(月),操作日(日),操作時刻(時),操作時刻(分),操作時刻(秒),"
            "取引順番号,摘要,お支払金額,お預り金額,残高,メモ\n"
            "2026,05,10,12,00,00,1,OPENAI CHATGPT,3000,,97000,\n"
        )
        b64 = base64.b64encode(csv_text.encode("utf-8")).decode("ascii")
        st, _, raw = self._call(
            "a=api_csv_preview",
            method="POST",
            json_data={"filename": "test.csv", "content_b64": b64},
        )
        self.assertEqual(st, 200)
        prev = json.loads(raw)["preview"]
        self.assertEqual(len(prev["items"]), 1)
        self.assertEqual(prev["items"][0]["category"], "subsc")

        # National holidays sanity check
        hols = national_holidays(2026)
        self.assertIn(datetime.date(2026, 1, 1), hols)

    def test_builtin_http_server_serves_pages_and_static_assets(self):
        srv = create_server(host="127.0.0.1", port=0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            base = "http://127.0.0.1:%d" % port
            with urllib.request.urlopen(base + "/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                text = resp.read().decode("utf-8")
                self.assertIn("お茶碗勘定", text)
            with urllib.request.urlopen(base + "/favicon.ico", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertGreater(len(resp.read()), 1000)
            with urllib.request.urlopen(base + "/images/ochawan.png", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "image/png")
                self.assertGreater(len(resp.read()), 10000)
            with urllib.request.urlopen(base + "/?a=status", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(data["running"])
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
