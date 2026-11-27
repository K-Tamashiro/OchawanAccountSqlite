"""HTML rendering for Calendar, Documents (Invoice/Estimate), Customers/Settings, and Auth pages."""

import datetime

from ochawan.documents import DOC_STATUS_LABELS, TAX_TYPE_LABELS
from ochawan.http_utils import esc, json_for_script
from ochawan.layout import _read_asset, layout
from ochawan.sample_data import sample_data_summary
from ochawan.store import get_all_settings, list_customers, list_documents, next_doc_number, to_int
from ochawan.version import APP_COPYRIGHT, APP_NAME, APP_NAME_EN

CATEGORY_LABELS = {
    "subsc": "サブスク",
    "living": "生活サブスク",
    "billing": "請求サブスク",
    "oneoff": "ショッピング",
    "barcode": "バーコード",
}

CYCLE_LABELS = {
    "monthly": "毎月",
    "semiannual": "半年ごと",
    "yearly": "年1回",
    "custom_months": "指定月",
}


def _money(val):
    try:
        return "{:,.0f}".format(int(val or 0))
    except (ValueError, TypeError):
        return "0"


def render_setup_page(error_msg=""):
    err = '<p class="notice is-error">' + esc(error_msg) + "</p>" if error_msg else ""
    body = (
        '<div class="card auth-card">'
        '<div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;">'
        '<img src="images/ochawan.png" alt="' + esc(APP_NAME) + '" width="44" height="44" style="border-radius:10px;">'
        "<div><h1>初期セットアップ</h1>"
        '<div class="muted small">' + esc(APP_NAME) + " (" + esc(APP_NAME_EN) + ")</div></div></div>"
        '<p class="muted small">初回起動です。ログイン用のIDとパスワードを作成してください。<br>'
        "作成すると、動作確認用の架空サンプルデータ（サブスク・生活費・請求・口座・見積/請求書）が自動投入されます。"
        "サンプルデータは「取引先・設定」画面からいつでも一括リセットできます。</p>"
        + err
        + '<form method="post" action="?a=setup" class="stack-form">'
        '<label class="field"><span>ログインID *</span>'
        '<input type="text" name="login" required maxlength="60" placeholder="例：admin" autocomplete="username"></label>'
        '<label class="field"><span>パスワード（6文字以上）*</span>'
        '<input type="password" name="password" required minlength="6" autocomplete="new-password"></label>'
        '<label class="field"><span>パスワード（確認）*</span>'
        '<input type="password" name="password_confirm" required minlength="6" autocomplete="new-password"></label>'
        '<div class="form-actions"><button type="submit" class="btn primary-btn">アカウントを作成して開始</button></div>'
        "</form>"
        '<p class="muted xs" style="margin-top:12px;">' + esc(APP_COPYRIGHT) + "</p>"
        "</div>"
    )
    return layout("初期セットアップ", body, show_nav=False)


def render_login_page(error_msg=""):
    err = '<p class="notice is-error">' + esc(error_msg) + "</p>" if error_msg else ""
    body = (
        '<div class="card auth-card">'
        '<div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;">'
        '<img src="images/ochawan.png" alt="' + esc(APP_NAME) + '" width="40" height="40" style="border-radius:9px;">'
        "<div><h1>ログイン</h1>"
        '<div class="muted small">' + esc(APP_NAME) + " (" + esc(APP_NAME_EN) + ")</div></div></div>"
        + err
        + '<form method="post" action="?a=login" class="stack-form" autocomplete="on">'
        '<label class="field"><span>ログインID</span>'
        '<input type="text" name="login" required autocomplete="username"></label>'
        '<label class="field"><span>パスワード</span>'
        '<input type="password" name="password" required autocomplete="current-password"></label>'
        '<div class="form-actions"><button type="submit" class="btn primary-btn">ログイン</button></div>'
        "</form></div>"
    )
    return layout("ログイン", body, show_nav=False)


def render_calendar_page(uid, cal_data):
    customers = list_customers(uid)
    start_month = cal_data["fiscal_start_month"]

    month_options = "".join(
        '<option value="' + str(m) + '"' + (" selected" if m == start_month else "") + ">"
        + str(m) + "月</option>"
        for m in range(1, 13)
    )
    customer_options = '<option value="">（未指定）</option>' + "".join(
        '<option value="' + str(c["id"]) + '">' + esc(c["name"]) + "</option>"
        for c in customers
    )

    state_payload = {
        "calendar": cal_data,
        "customers": [
            {"id": c["id"], "name": c["name"], "payment_terms": c.get("payment_terms", "")}
            for c in customers
        ],
    }

    body = (
        '<script id="app-state" type="application/json">'
        + json_for_script(state_payload)
        + "</script>"
        # Top control & annual summary bar
        '<section class="card calendar-hero">'
        '<div class="cal-toolbar">'
        '<div class="cal-fy-nav">'
        '<button type="button" id="btn-prev-fy" class="btn secondary-btn small-btn">◀ 前年度</button>'
        '<strong id="cal-fy-title" class="cal-fy-title"></strong>'
        '<button type="button" id="btn-next-fy" class="btn secondary-btn small-btn">次年度 ▶</button>'
        '<button type="button" id="btn-jump-today" class="btn secondary-btn small-btn">今日</button>'
        '<button type="button" id="btn-toggle-months" class="btn secondary-btn small-btn">すべて折りたたむ</button>'
        "</div>"
        '<div class="cal-fiscal-config">'
        '<label class="inline-field"><span>年度開始</span>'
        '<select id="fiscal-start-month">' + month_options + "</select></label>"
        '<button type="button" id="btn-save-fiscal" class="btn secondary-btn small-btn">開始月を保存</button>'
        "</div>"
        '<div class="cal-quick-actions">'
        '<button type="button" id="btn-open-oneoff" class="btn accent-oneoff small-btn">＋ ショッピング・バーコード</button>'
        '<a href="?a=doc_edit&type=invoice" class="btn accent-billing small-btn">＋ 請求書</a>'
        '<a href="?a=doc_edit&type=estimate" class="btn secondary-btn small-btn">＋ 見積書</a>'
        "</div>"
        "</div>"
        # Annual summary KPI strip
        '<div id="annual-summary" class="annual-summary-grid"></div>'
        # Filter & legend bar
        '<div class="cal-meta-bar">'
        '<div class="cal-filters" role="group" aria-label="カテゴリー絞り込み">'
        '<button type="button" class="filter-chip is-active" data-filter="all">すべて</button>'
        '<button type="button" class="filter-chip cat-billing" data-filter="billing">請求サブスク</button>'
        '<button type="button" class="filter-chip cat-living" data-filter="living">生活サブスク</button>'
        '<button type="button" class="filter-chip cat-subsc" data-filter="subsc">サブスク</button>'
        '<button type="button" class="filter-chip cat-oneoff" data-filter="oneoff">ショッピング</button>'
        '<button type="button" class="filter-chip cat-barcode" data-filter="barcode">バーコード</button>'
        "</div>"
        '<div class="cal-legend">'
        '<span><i class="legend-swatch is-today"></i>当日</span>'
        '<span><i class="legend-swatch is-national"></i>祝日</span>'
        '<span><i class="legend-swatch is-custom-hol"></i>指定休日</span>'
        '<span><i class="legend-dot dot-billing"></i>請求</span>'
        '<span><i class="legend-dot dot-living"></i>生活</span>'
        '<span><i class="legend-dot dot-subsc"></i>サブスク</span>'
        '<span><i class="legend-dot dot-oneoff"></i>ショッピング</span>'
        '<span><i class="legend-dot dot-barcode"></i>バーコード</span>'
        "</div>"
        "</div>"
        # Shared datalists for Shop & Payment Method auto-complete
        '<datalist id="shop-datalist"></datalist>'
        '<datalist id="paymethod-datalist"></datalist>'
        # Main 2-column Calendar-First Workspace
        '<div class="calendar-workspace">'
        # Left: 12-month Annual Calendar (PROTAGONIST)
        '<div class="calendar-stage">'
        '<div id="annual-calendar" class="annual-calendar-grid"></div>'
        "</div>"
        # Right: 3-Category Subscription List + Shopping/Barcode + Holidays (SUPPORTING)
        '<aside class="side-panel">'
        '<div class="side-tabs" role="tablist">'
        '<button type="button" class="side-tab is-active" data-side-tab="subsc">サブスクリスト</button>'
        '<button type="button" class="side-tab" data-side-tab="oneoff">ショッピング</button>'
        '<button type="button" class="side-tab" data-side-tab="holiday">休日設定</button>'
        "</div>"
        # Pane 1: 3-Category Subscription List & Editor
        '<div id="side-pane-subsc" class="side-pane">'
        '<div class="cat-tabs">'
        '<button type="button" class="cat-tab is-active" data-cat-tab="subsc">サブスク <b id="cnt-subsc">0</b></button>'
        '<button type="button" class="cat-tab" data-cat-tab="living">生活 <b id="cnt-living">0</b></button>'
        '<button type="button" class="cat-tab" data-cat-tab="billing">請求 <b id="cnt-billing">0</b></button>'
        "</div>"
        '<div class="side-list-toolbar">'
        '<span id="cat-desc" class="muted small"></span>'
        '<button type="button" id="btn-new-subsc" class="btn primary-btn xs-btn">＋ 新規追加</button>'
        "</div>"
        '<ul id="subscription-list" class="subsc-list"></ul>'
        # Inline Subscription Form (collapsible / auto-opened on New/Edit)
        '<form id="subsc-form" class="side-form" hidden>'
        '<div class="side-form-head">'
        '<strong id="subsc-form-title">新規登録</strong>'
        '<button type="button" id="btn-cancel-subsc" class="btn ghost-btn xs-btn">閉じる</button>'
        "</div>"
        '<input type="hidden" name="id" value="">'
        '<div class="form-row-2">'
        '<label class="field"><span>カテゴリー</span>'
        '<select name="category">'
        '<option value="subsc">サブスク（AI・ソフト等）</option>'
        '<option value="living">生活サブスク（光熱・家賃・保険等）</option>'
        '<option value="billing">請求サブスク（顧客への請求・保守費）</option>'
        "</select></label>"
        '<label class="field"><span>名称 *</span>'
        '<input type="text" name="name" required placeholder="例：ChatGPT / 電気代 / 半期保守費"></label>'
        "</div>"
        '<div class="form-row-2">'
        '<label class="field"><span>標準金額（円）</span>'
        '<input type="number" name="amount" min="0" step="1" value="0"></label>'
        '<label class="field"><span>課税区分</span>'
        '<select name="tax_mode">'
        '<option value="inclusive">税込（内税）</option>'
        '<option value="exclusive">税抜（外税10%）</option>'
        "</select></label>"
        "</div>"
        '<div class="form-row-2">'
        '<label class="field"><span>周期</span>'
        '<select name="cycle">'
        '<option value="monthly">毎月</option>'
        '<option value="semiannual">半年ごと（年2回・半期保守等）</option>'
        '<option value="yearly">年1回</option>'
        '<option value="custom_months">指定月（複数指定）</option>'
        "</select></label>"
        '<label class="field"><span>基準日（0=月末）</span>'
        '<input type="number" name="billing_day" min="0" max="31" value="25"></label>'
        "</div>"
        '<label class="field"><span>銀行休業日の調整（土日・祝日・年末年始）</span>'
        '<select name="holiday_rule">'
        '<option value="none">調整なし（指定日のまま）</option>'
        '<option value="prev">前倒し（前営業日）</option>'
        '<option value="next">翌営業日（次回最短営業日）</option>'
        "</select></label>"
        '<label class="field" id="wrap-billing-months" hidden><span>対象月（カンマ区切り 例: 3,9 や 6,12）</span>'
        '<input type="text" name="billing_months" placeholder="例: 3,9"></label>'
        '<label class="field" id="wrap-customer-id" hidden><span>請求先（顧客マスタ）</span>'
        '<select name="customer_id">' + customer_options + "</select></label>"
        '<label class="field"><span>支払先 / 取引先メモ</span>'
        '<input type="text" name="vendor" placeholder="例：OpenAI / 関西電力 / ○○株式会社"></label>'
        '<label class="field"><span id="label-subsc-account">決済口座（任意）</span>'
        '<select name="account_id"></select></label>'
        '<div class="form-row-2">'
        '<label class="field"><span>開始日（任意）</span><input type="date" name="start_date"></label>'
        '<label class="field"><span>終了日（任意）</span><input type="date" name="end_date"></label>'
        "</div>"
        '<div class="check-row">'
        '<label class="check-pill"><input type="checkbox" name="is_variable" value="1"><span>変動費（月ごとに金額調整）</span></label>'
        '<label class="check-pill"><input type="checkbox" name="is_active" value="1" checked><span>有効</span></label>'
        "</div>"
        '<label class="field"><span>備考</span><textarea name="memo" rows="2"></textarea></label>'
        '<div class="side-form-actions">'
        '<button type="submit" class="btn primary-btn">保存</button>'
        '<button type="button" id="btn-delete-subsc" class="btn danger-btn" hidden>削除</button>'
        "</div>"
        "</form>"
        "</div>"
        # Pane 2: Shopping & Barcode Expenses (auto-learning shop & payment method masters)
        '<div id="side-pane-oneoff" class="side-pane" hidden>'
        '<form id="oneoff-form" class="side-form">'
        '<div class="side-form-head">'
        '<strong id="oneoff-form-title">ショッピング・バーコード登録</strong>'
        '<button type="button" id="btn-reset-oneoff" class="btn ghost-btn xs-btn">クリア</button>'
        "</div>"
        '<input type="hidden" name="id" value="">'
        '<div class="form-row-2">'
        '<label class="field"><span>日付 *</span><input type="date" name="entry_date" required></label>'
        '<label class="field"><span>金額（円）*</span><input type="number" name="amount" min="0" step="1" required placeholder="0"></label>'
        "</div>"
        '<div class="form-row-2">'
        '<label class="field"><span>カテゴリー</span>'
        '<select name="category">'
        '<option value="oneoff">ショッピング</option>'
        '<option value="barcode">バーコード</option>'
        '<option value="living">生活費（単発）</option>'
        '<option value="subsc">サブスク（単発）</option>'
        '<option value="billing">臨時請求（売上）</option>'
        "</select></label>"
        '<label class="field"><span>品名・内容 *</span>'
        '<input type="text" name="title" required placeholder="例：USB-Cハブ / 食料品"></label>'
        "</div>"
        '<label class="field"><span>ショップ（新規入力で次回から候補に追加）</span>'
        '<input type="text" name="vendor" list="shop-datalist" value="Amazon" placeholder="ショップを選択または入力"></label>'
        '<div class="quick-chips" data-chip-target="oneoff-vendor"></div>'
        '<label class="field"><span>決済方法（新規入力で次回から候補に追加）</span>'
        '<input type="text" name="payment_method" list="paymethod-datalist" placeholder="PayPay / クレジット決済 等"></label>'
        '<div class="quick-chips" data-chip-target="oneoff-paymethod"></div>'
        '<label class="field"><span id="label-oneoff-account">決済口座（残高連動）</span>'
        '<select name="account_id"></select></label>'
        '<label class="field"><span>メモ</span><input type="text" name="memo" placeholder="注文番号や用途など"></label>'
        '<div class="side-form-actions">'
        '<button type="submit" class="btn accent-oneoff">登録 / 更新</button>'
        '<button type="button" id="btn-delete-oneoff" class="btn danger-btn" hidden>削除</button>'
        "</div>"
        '<div id="to-subsc-row" class="to-subsc-row" hidden>'
        '<p class="muted small">毎月の支払いなら、同じ品名の明細をまとめて定期サブスクに変換できます（今後の月も予定として表示されます）。</p>'
        '<div class="side-form-actions">'
        '<select id="to-subsc-cat" aria-label="変換先カテゴリー">'
        '<option value="subsc">サブスク</option>'
        '<option value="living">生活サブスク</option>'
        '<option value="billing">請求サブスク</option>'
        "</select>"
        '<button type="button" id="btn-to-subsc" class="btn secondary-btn">サブスクに変換</button>'
        "</div></div>"
        "</form>"
        '<div class="side-subhead"><strong>当年度のショッピング・バーコード</strong><span id="cnt-oneoff" class="count-badge">0件</span></div>'
        '<ul id="oneoff-list" class="subsc-list"></ul>'
        "</div>"
        # Pane 3: Holiday Editor (Reused from TimeCard)
        '<div id="side-pane-holiday" class="side-pane" hidden>'
        '<p class="muted small">先に休日名を選択・入力してからカレンダーの日付をクリックすると即登録されます（登録済みの日を再クリックで解除）。</p>'
        '<div class="holiday-presets">'
        '<button type="button" class="preset-chip" data-preset="GW">GW</button>'
        '<button type="button" class="preset-chip" data-preset="夏期休暇">夏期休暇</button>'
        '<button type="button" class="preset-chip" data-preset="年末年始">年末年始</button>'
        '<button type="button" class="preset-chip" data-preset="創立記念日">創立記念日</button>'
        '<button type="button" class="preset-chip" data-preset="フリー">フリー</button>'
        "</div>"
        '<form id="holiday-form" class="side-form">'
        '<label class="field"><span>休日名</span>'
        '<input type="text" id="holiday-name-input" name="name" placeholder="例：GW、夏期休暇、年末年始"></label>'
        '<label class="field"><span>日付</span>'
        '<input type="date" id="holiday-day-input" name="day"></label>'
        '<div class="side-form-actions">'
        '<button type="submit" class="btn primary-btn">休日を登録</button>'
        '<button type="button" id="btn-delete-holiday" class="btn danger-btn">解除</button>'
        "</div>"
        "</form>"
        '<div class="side-subhead">'
        '<strong>登録済み休日</strong>'
        '<span class="inline-actions">'
        '<span id="cnt-holiday" class="count-badge">0件</span>'
        '<button type="button" id="btn-clear-holidays" class="btn danger-btn xs-btn">年度クリア</button>'
        "</span></div>"
        '<ul id="holiday-list" class="subsc-list"></ul>'
        "</div>"
        '<p id="side-status" class="status-msg"></p>'
        "</aside>"
        "</div>"
        "</section>"
        # Day Detail & Quick Override/Order Dialog
        '<dialog id="day-dialog" class="modal-dialog">'
        '<div class="modal-card">'
        '<div class="modal-head">'
        '<div><h2 id="day-dialog-title">日付詳細</h2><div id="day-dialog-sub" class="muted small"></div></div>'
        '<button type="button" id="btn-close-day-dialog" class="btn ghost-btn small-btn">✕ 閉じる</button>'
        "</div>"
        '<div id="day-dialog-body" class="modal-body">'
        '<div id="day-dialog-items" class="day-items-list"></div>'
        # Variable override quick form (shown when clicking an item to adjust)
        '<form id="override-form" class="modal-subform" hidden>'
        '<h3 id="override-form-title">月別実績・ステータス編集</h3>'
        '<input type="hidden" name="subscription_id" value="">'
        '<input type="hidden" name="entry_month" value="">'
        '<div class="form-row-3">'
        '<label class="field"><span>実績日付</span><input type="date" name="entry_date" required></label>'
        '<label class="field"><span>実績金額（円）</span><input type="number" name="amount" min="0" step="1" required></label>'
        '<label class="field"><span>ステータス</span>'
        '<select name="status">'
        '<option value="planned">予定</option>'
        '<option value="paid">支払済 / 入金済</option>'
        '<option value="billed">請求済</option>'
        '<option value="skipped">今月スキップ</option>'
        "</select></label>"
        "</div>"
        '<div class="form-row-2">'
        '<label class="field"><span id="label-override-account">決済口座</span><select name="account_id"></select></label>'
        '<label class="field"><span>メモ</span><input type="text" name="memo" placeholder="明細メモや検針値など"></label>'
        "</div>"
        '<div class="side-form-actions">'
        '<button type="submit" class="btn primary-btn">この月の実績を保存</button>'
        '<button type="button" id="btn-cancel-override" class="btn secondary-btn">キャンセル</button>'
        "</div>"
        "</form>"
        # Quick add shopping / barcode on this or a specified date
        '<div class="modal-divider"></div>'
        '<details id="day-quick-details" class="modal-expand-section" open>'
        '<summary class="modal-expand-head">'
        '<span id="day-quick-title">ショッピング・バーコードを追加</span>'
        '<span class="expand-chevron" aria-hidden="true"></span>'
        "</summary>"
        '<form id="day-quick-oneoff" class="modal-subform">'
        '<div class="day-quick-row-main">'
        '<label class="field"><span>日付 *</span><input type="date" name="entry_date" required></label>'
        '<label class="field"><span>カテゴリー</span>'
        '<select name="category">'
        '<option value="oneoff">ショッピング</option>'
        '<option value="barcode">バーコード</option>'
        '<option value="living">生活費（単発）</option>'
        '<option value="subsc">サブスク（単発）</option>'
        '<option value="billing">臨時請求（売上）</option>'
        "</select></label>"
        '<label class="field"><span>品名・内容 *</span><input type="text" name="title" required placeholder="例：消耗品 / 食料品"></label>'
        '<label class="field"><span>金額（円）*</span><input type="number" name="amount" min="0" step="1" required></label>'
        "</div>"
        '<details id="day-quick-extra" class="modal-expand-sub" open>'
        '<summary class="modal-expand-sub-head">'
        '<span>ショップ・決済・口座・メモ</span>'
        '<span class="expand-meta">'
        '<span id="day-quick-extra-summary" class="expand-summary-badge">Amazon</span>'
        '<span class="expand-chevron" aria-hidden="true"></span>'
        "</span>"
        "</summary>"
        '<div class="modal-expand-sub-body">'
        '<div class="form-row-2">'
        '<div class="field-chip-group">'
        '<label class="field"><span>ショップ（新規入力で自動登録）</span><input type="text" name="vendor" list="shop-datalist" value="Amazon"></label>'
        '<div class="quick-chips" data-chip-target="day-vendor"></div>'
        "</div>"
        '<div class="field-chip-group">'
        '<label class="field"><span>決済方法（新規入力で自動登録）</span><input type="text" name="payment_method" list="paymethod-datalist" placeholder="PayPay / クレジット決済 等"></label>'
        '<div class="quick-chips" data-chip-target="day-paymethod"></div>'
        "</div>"
        "</div>"
        '<div class="form-row-2">'
        '<label class="field"><span id="label-day-quick-account">決済口座（残高連動）</span><select name="account_id"></select></label>'
        '<label class="field"><span>メモ</span><input type="text" name="memo"></label>'
        "</div>"
        "</div>"
        "</details>"
        '<div class="side-form-actions">'
        '<button type="submit" class="btn accent-oneoff">追加登録</button>'
        "</div>"
        "</form>"
        "</details>"
        "</div>"
        "</div>"
        "</dialog>"
    )

    script = _read_asset("app.js")
    return layout("年間カレンダー", body, active_nav="calendar", extra_script=script)


def render_documents_page(uid, doc_type="", search="", status="", notice=""):
    docs = list_documents(uid, doc_type=doc_type, search=search, status=status)
    all_docs = list_documents(uid)

    inv_total = sum(d["total_amount"] for d in all_docs if d["doc_type"] == "invoice")
    inv_paid = sum(d["total_amount"] for d in all_docs if d["doc_type"] == "invoice" and d["status"] == "paid")
    inv_unpaid = sum(d["total_amount"] for d in all_docs if d["doc_type"] == "invoice" and d["status"] != "paid")
    est_count = sum(1 for d in all_docs if d["doc_type"] == "estimate")

    notice_html = '<p class="notice">' + esc(notice) + "</p>" if notice else ""

    rows_html = []
    for d in docs:
        is_est = d["doc_type"] == "estimate"
        badge_cls = "doc-badge is-est" if is_est else "doc-badge is-inv"
        badge_lbl = "見積書" if is_est else "請求書"
        st_lbl = DOC_STATUS_LABELS.get(d["status"], d["status"])
        st_cls = "status-pill is-" + esc(d["status"])

        actions = (
            '<a href="?a=doc_edit&id=' + str(d["id"]) + '" class="btn secondary-btn xs-btn">編集</a> '
            '<a href="?a=doc_print&id=' + str(d["id"]) + '" class="btn primary-btn xs-btn" target="_blank">印刷</a> '
        )
        if is_est:
            actions += (
                '<form method="post" action="?a=doc_convert" class="inline-form">'
                '<input type="hidden" name="id" value="' + str(d["id"]) + '">'
                '<button type="submit" class="btn accent-billing xs-btn">請求書化</button></form> '
            )
        elif d["status"] != "paid":
            actions += (
                '<form method="post" action="?a=doc_status" class="inline-form">'
                '<input type="hidden" name="id" value="' + str(d["id"]) + '">'
                '<input type="hidden" name="status" value="paid">'
                '<button type="submit" class="btn accent-billing xs-btn">入金済</button></form> '
            )
        actions += (
            '<form method="post" action="?a=doc_delete" class="inline-form" onsubmit="return confirm(\'この帳票を削除しますか？\')">'
            '<input type="hidden" name="id" value="' + str(d["id"]) + '">'
            '<button type="submit" class="btn danger-btn xs-btn">削除</button></form>'
        )

        rows_html.append(
            "<tr>"
            '<td><span class="' + badge_cls + '">' + badge_lbl + "</span></td>"
            '<td class="nowrap mono">' + esc(d["doc_number"]) + "</td>"
            '<td class="nowrap mono">' + esc(d["issue_date"]) + "</td>"
            "<td>" + esc(d["customer_name"]) + "</td>"
            "<td>" + esc(d["subject"]) + "</td>"
            '<td class="num nowrap mono">￥' + _money(d["total_amount"]) + "</td>"
            '<td><span class="' + st_cls + '">' + esc(st_lbl) + "</span>"
            + ('<div class="muted xs">' + esc(d["paid_date"]) + "</div>" if d.get("paid_date") else "")
            + "</td>"
            '<td class="nowrap actions-cell">' + actions + "</td>"
            "</tr>"
        )

    if not rows_html:
        rows_html.append('<tr><td colspan="8" class="muted center-cell">該当する帳票履歴はありません。</td></tr>')

    body = (
        '<section class="card">'
        '<div class="section-head">'
        "<div><h1>請求書・見積書 履歴管理</h1>"
        '<p class="muted small">見積作成・請求書発行・A4印刷（PDF保存）・入金ステータス管理を行います。</p></div>'
        '<div class="head-actions">'
        '<a href="?a=doc_edit&type=invoice" class="btn accent-billing">＋ 請求書を作成</a>'
        '<a href="?a=doc_edit&type=estimate" class="btn primary-btn">＋ 見積書を作成</a>'
        "</div></div>"
        + notice_html
        + '<div class="kpi-strip">'
        '<div class="kpi-card"><span>請求累計</span><strong>￥' + _money(inv_total) + "</strong></div>"
        '<div class="kpi-card is-billing"><span>入金済</span><strong>￥' + _money(inv_paid) + "</strong></div>"
        '<div class="kpi-card is-living"><span>未入金（請求中）</span><strong>￥' + _money(inv_unpaid) + "</strong></div>"
        '<div class="kpi-card is-subsc"><span>見積件数</span><strong>' + str(est_count) + " 件</strong></div>"
        "</div>"
        '<form method="get" action="/" class="filter-bar">'
        '<input type="hidden" name="a" value="documents">'
        '<select name="type">'
        '<option value=""' + (" selected" if not doc_type else "") + ">すべて（請求・見積）</option>"
        '<option value="invoice"' + (" selected" if doc_type == "invoice" else "") + ">請求書のみ</option>"
        '<option value="estimate"' + (" selected" if doc_type == "estimate" else "") + ">見積書のみ</option>"
        "</select>"
        '<select name="status">'
        '<option value="">全ステータス</option>'
        + "".join(
            '<option value="' + k + '"' + (" selected" if status == k else "") + ">" + esc(v) + "</option>"
            for k, v in DOC_STATUS_LABELS.items()
        )
        + "</select>"
        '<input type="search" name="q" value="' + esc(search) + '" placeholder="番号・取引先・件名で検索...">'
        '<button type="submit" class="btn secondary-btn">絞り込み</button>'
        "</form>"
        '<div class="table-wrap">'
        '<table class="data-table">'
        "<thead><tr><th>種別</th><th>番号</th><th>発行日</th><th>取引先</th><th>件名</th><th class=\"num\">税込合計</th><th>状態</th><th>操作</th></tr></thead>"
        "<tbody>" + "".join(rows_html) + "</tbody>"
        "</table></div></section>"
    )
    return layout("請求・見積履歴", body, active_nav="documents")


def render_document_editor_page(uid, doc=None, doc_type="invoice", error_msg=""):
    settings = get_all_settings(uid)
    customers = list_customers(uid)
    today_iso = datetime.date.today().isoformat()

    if doc is None:
        if doc_type not in ("invoice", "estimate"):
            doc_type = "invoice"
        doc = {
            "id": 0,
            "doc_type": doc_type,
            "doc_number": next_doc_number(uid, doc_type, today_iso),
            "issue_date": today_iso,
            "customer_id": None,
            "customer_name": "",
            "customer_department": "",
            "customer_contact": "",
            "customer_honorific": "御中",
            "customer_postal": "",
            "customer_address1": "",
            "customer_address2": "",
            "customer_telfax": "",
            "subject": "",
            "delivery_date": "",
            "delivery_place": "",
            "payment_terms": settings.get("default_payment_terms", ""),
            "valid_until": settings.get("default_valid_until", "") if doc_type == "estimate" else "",
            "due_date": "",
            "prev_paid_date": "",
            "prev_paid_amount": 0,
            "prev_balance": 0,
            "tax_rate": 10,
            "bank_account": settings.get("bank_account", ""),
            "include_receipt": 0,
            "receipt_date": "",
            "status": "draft" if doc_type == "estimate" else "billed",
            "paid_date": "",
            "source_subscription_id": None,
            "source_month": "",
            "source_estimate_id": None,
            "notes": settings.get("default_estimate_note", "") if doc_type == "estimate" else settings.get("default_invoice_note", ""),
            "items": [{"item_name": "", "unit_price": 0, "quantity": "1", "unit": "式", "amount": 0, "tax_type": "excl"}],
        }

    is_est = doc["doc_type"] == "estimate"
    page_title = ("見積書編集" if doc.get("id") else "新規見積書作成") if is_est else ("請求書編集" if doc.get("id") else "新規請求書作成")

    cust_json = json_for_script(customers)
    items_json = json_for_script(doc.get("items") or [])

    cust_opts = '<option value="">（マスタから選択／手入力も可）</option>' + "".join(
        '<option value="' + str(c["id"]) + '"' + (" selected" if str(doc.get("customer_id") or "") == str(c["id"]) else "") + ">"
        + esc(c["name"]) + "</option>"
        for c in customers
    )

    status_opts = (
        [("draft", "下書き"), ("sent", "送付済"), ("accepted", "受注"), ("lost", "失注")]
        if is_est
        else [("draft", "下書き"), ("billed", "請求済"), ("paid", "入金済")]
    )
    status_html = "".join(
        '<option value="' + k + '"' + (" selected" if doc.get("status") == k else "") + ">" + esc(v) + "</option>"
        for k, v in status_opts
    )

    err_html = '<p class="notice is-error">' + esc(error_msg) + "</p>" if error_msg else ""

    extra_fields = (
        '<div class="form-row-4">'
        '<label class="field"><span>納品日 / 納期</span><input type="text" name="delivery_date" value="' + esc(doc.get("delivery_date", "")) + '"></label>'
        '<label class="field"><span>受渡場所</span><input type="text" name="delivery_place" value="' + esc(doc.get("delivery_place", "")) + '"></label>'
        '<label class="field"><span>支払条件</span><input type="text" name="payment_terms" value="' + esc(doc.get("payment_terms", "")) + '"></label>'
        '<label class="field"><span>見積有効期限</span><input type="text" name="valid_until" value="' + esc(doc.get("valid_until", "")) + '"></label>'
        "</div>"
        if is_est
        else (
            '<div class="form-row-4">'
            '<label class="field"><span>お支払期限（入金依頼日）</span><input type="date" name="due_date" value="' + esc(doc.get("due_date", "")) + '"></label>'
            '<label class="field"><span>支払条件</span><input type="text" name="payment_terms" value="' + esc(doc.get("payment_terms", "")) + '"></label>'
            '<label class="field"><span>入金日（入金済時）</span><input type="date" name="paid_date" value="' + esc(doc.get("paid_date", "")) + '"></label>'
            '<label class="field"><span>領収書日付（任意）</span><input type="date" name="receipt_date" value="' + esc(doc.get("receipt_date", "")) + '"></label>'
            "</div>"
            '<div class="form-row-2">'
            '<label class="field"><span>お振込先口座</span><input type="text" name="bank_account" value="' + esc(doc.get("bank_account", "")) + '"></label>'
            '<div class="field-check-align"><label class="check-pill">'
            '<input type="checkbox" name="include_receipt" value="1"' + (" checked" if doc.get("include_receipt") else "") + ">"
            "<span>請求書下部に「領収書」欄を印刷する</span></label></div>"
            "</div>"
            '<details class="collapse-box"><summary>前回入金・繰越残高（任意・M.xlsm準拠）</summary>'
            '<div class="form-row-3">'
            '<label class="field"><span>前回入金日</span><input type="date" name="prev_paid_date" value="' + esc(doc.get("prev_paid_date", "")) + '"></label>'
            '<label class="field"><span>前回入金額</span><input type="number" name="prev_paid_amount" value="' + str(to_int(doc.get("prev_paid_amount"), 0)) + '"></label>'
            '<label class="field"><span>繰越残高</span><input type="number" name="prev_balance" value="' + str(to_int(doc.get("prev_balance"), 0)) + '"></label>'
            "</div></details>"
        )
    )

    body = (
        '<script id="doc-customers" type="application/json">' + cust_json + "</script>"
        '<script id="doc-initial-items" type="application/json">' + items_json + "</script>"
        '<section class="card">'
        '<div class="section-head">'
        "<h1>" + esc(page_title) + "</h1>"
        '<div class="head-actions">'
        '<a href="?a=documents&type=' + esc(doc["doc_type"]) + '" class="btn secondary-btn">← 履歴一覧へ</a>'
        + ('<a href="?a=doc_print&id=' + str(doc["id"]) + '" class="btn primary-btn" target="_blank">A4印刷プレビュー</a>' if doc.get("id") else "")
        + "</div></div>"
        + err_html
        + '<form method="post" action="?a=doc_save" id="doc-editor-form" class="stack-form">'
        '<input type="hidden" name="id" value="' + str(to_int(doc.get("id"), 0)) + '">'
        '<input type="hidden" name="doc_type" value="' + esc(doc["doc_type"]) + '">'
        '<input type="hidden" name="source_subscription_id" value="' + esc(doc.get("source_subscription_id") or "") + '">'
        '<input type="hidden" name="source_month" value="' + esc(doc.get("source_month") or "") + '">'
        '<input type="hidden" name="source_estimate_id" value="' + esc(doc.get("source_estimate_id") or "") + '">'
        '<input type="hidden" name="items_json" id="items-json-input" value="[]">'
        '<div class="form-row-4">'
        '<label class="field"><span>管理番号 *</span><input type="text" name="doc_number" required value="' + esc(doc.get("doc_number", "")) + '"></label>'
        '<label class="field"><span>発行日 *</span><input type="date" name="issue_date" required value="' + esc(doc.get("issue_date", today_iso)) + '"></label>'
        '<label class="field"><span>消費税率（%）</span><input type="number" id="doc-tax-rate" name="tax_rate" min="0" max="100" value="' + str(to_int(doc.get("tax_rate"), 10)) + '"></label>'
        '<label class="field"><span>ステータス</span><select name="status">' + status_html + "</select></label>"
        "</div>"
        '<div class="form-row-3">'
        '<label class="field"><span>取引先マスタから選択</span><select name="customer_id" id="doc-customer-select">' + cust_opts + "</select></label>"
        '<label class="field"><span>取引先名 *</span><input type="text" name="customer_name" required value="' + esc(doc.get("customer_name", "")) + '"></label>'
        '<label class="field"><span>敬称</span><select name="customer_honorific">'
        '<option value="御中"' + (" selected" if doc.get("customer_honorific", "御中") == "御中" else "") + ">御中</option>"
        '<option value="様"' + (" selected" if doc.get("customer_honorific") == "様" else "") + ">様</option>"
        "</select></label>"
        "</div>"
        '<div class="form-row-4">'
        '<label class="field"><span>部署</span><input type="text" name="customer_department" value="' + esc(doc.get("customer_department", "")) + '"></label>'
        '<label class="field"><span>ご担当者様</span><input type="text" name="customer_contact" value="' + esc(doc.get("customer_contact", "")) + '"></label>'
        '<label class="field"><span>郵便番号</span><input type="text" name="customer_postal" value="' + esc(doc.get("customer_postal", "")) + '"></label>'
        '<label class="field"><span>TEL / FAX</span><input type="text" name="customer_telfax" value="' + esc(doc.get("customer_telfax", "")) + '"></label>'
        "</div>"
        '<div class="form-row-2">'
        '<label class="field"><span>住所1</span><input type="text" name="customer_address1" value="' + esc(doc.get("customer_address1", "")) + '"></label>'
        '<label class="field"><span>住所2</span><input type="text" name="customer_address2" value="' + esc(doc.get("customer_address2", "")) + '"></label>'
        "</div>"
        '<label class="field"><span>件名 *</span><input type="text" name="subject" required value="' + esc(doc.get("subject", "")) + '" placeholder="例：2026年度 上半期保守費"></label>'
        + extra_fields
        + '<div class="items-editor-box">'
        '<div class="side-subhead"><strong>明細行（最大20行）</strong>'
        '<button type="button" id="btn-add-line" class="btn secondary-btn small-btn">＋ 行を追加</button></div>'
        '<div class="table-wrap">'
        '<table class="data-table items-edit-table">'
        "<thead><tr><th style=\"width:4%\">#</th><th style=\"width:38%\">品名 / 内容</th><th style=\"width:14%\">単価</th><th style=\"width:10%\">数量</th><th style=\"width:9%\">単位</th><th style=\"width:13%\">金額</th><th style=\"width:8%\">税区分</th><th style=\"width:4%\"></th></tr></thead>"
        '<tbody id="doc-items-tbody"></tbody>'
        "</table></div>"
        '<div class="doc-live-totals">'
        '<div><span>内税合計</span><strong id="live-incl">￥0</strong></div>'
        '<div><span>外税合計</span><strong id="live-excl">￥0</strong></div>'
        '<div><span>消費税</span><strong id="live-tax">￥0</strong></div>'
        '<div class="is-grand"><span>総合計（税込）</span><strong id="live-total">￥0</strong></div>'
        "</div>"
        "</div>"
        '<label class="field"><span>備考</span><textarea name="notes" rows="3">' + esc(doc.get("notes", "")) + "</textarea></label>"
        '<div class="form-actions">'
        '<button type="submit" class="btn primary-btn">保存する</button>'
        '<button type="submit" name="open_print" value="1" class="btn accent-billing">保存してA4印刷を開く</button>'
        "</div>"
        "</form></section>"
    )

    doc_editor_js = r"""
(function(){
  const custEl = document.getElementById('doc-customers');
  const itemsEl = document.getElementById('doc-initial-items');
  const tbody = document.getElementById('doc-items-tbody');
  const form = document.getElementById('doc-editor-form');
  if (!tbody || !form) return;
  const customers = JSON.parse(custEl ? custEl.textContent : '[]');
  const custMap = {};
  customers.forEach(c => { custMap[String(c.id)] = c; });
  const initItems = JSON.parse(itemsEl ? itemsEl.textContent : '[]');

  const custSelect = document.getElementById('doc-customer-select');
  if (custSelect) {
    custSelect.addEventListener('change', function(){
      const c = custMap[this.value];
      if (!c) return;
      form.elements.customer_name.value = c.name || '';
      form.elements.customer_department.value = c.department || '';
      form.elements.customer_contact.value = c.contact_name || '';
      form.elements.customer_honorific.value = c.honorific || '御中';
      form.elements.customer_postal.value = c.postal_code || '';
      form.elements.customer_address1.value = c.address1 || '';
      form.elements.customer_address2.value = c.address2 || '';
      const tf = [];
      if (c.tel) tf.push('TEL:' + c.tel);
      if (c.fax) tf.push('FAX:' + c.fax);
      form.elements.customer_telfax.value = tf.join(' / ');
      if (c.payment_terms && form.elements.payment_terms) {
        form.elements.payment_terms.value = c.payment_terms;
      }
    });
  }

  function yen(n){ return '￥' + Math.trunc(n || 0).toLocaleString('ja-JP'); }

  function recalc(){
    let incl = 0, excl = 0, exempt = 0;
    const rate = Math.max(0, Math.min(100, parseInt(document.getElementById('doc-tax-rate').value || '10', 10) || 0));
    const rows = Array.from(tbody.querySelectorAll('tr'));
    const out = [];
    rows.forEach((tr, idx) => {
      tr.querySelector('.row-no').textContent = String(idx + 1);
      const name = tr.querySelector('.f-name').value;
      const up = parseInt(tr.querySelector('.f-price').value || '0', 10) || 0;
      const qtyRaw = tr.querySelector('.f-qty').value || '1';
      const qty = parseFloat(qtyRaw) || 0;
      const unit = tr.querySelector('.f-unit').value;
      const taxType = tr.querySelector('.f-tax').value;
      const amt = Math.floor(up * qty);
      tr.querySelector('.f-amount').textContent = amt.toLocaleString('ja-JP');
      if (name.trim() || up !== 0) {
        if (taxType === 'incl') incl += amt;
        else if (taxType === 'exempt') exempt += amt;
        else excl += amt;
        out.push({ item_name: name, unit_price: up, quantity: qtyRaw, unit: unit, amount: amt, tax_type: taxType });
      }
    });
    const tax = Math.floor(excl * rate / 100);
    const total = incl + excl + tax + exempt;
    document.getElementById('live-incl').textContent = yen(incl);
    document.getElementById('live-excl').textContent = yen(excl);
    document.getElementById('live-tax').textContent = yen(tax);
    document.getElementById('live-total').textContent = yen(total);
    document.getElementById('items-json-input').value = JSON.stringify(out);
  }

  function addRow(item){
    if (tbody.querySelectorAll('tr').length >= 20) return;
    const it = item || { item_name: '', unit_price: 0, quantity: '1', unit: '式', tax_type: 'excl' };
    const tr = document.createElement('tr');
    tr.innerHTML =
      '<td class="row-no center"></td>' +
      '<td><input type="text" class="f-name" placeholder="品名・内容"></td>' +
      '<td><input type="number" class="f-price" step="1"></td>' +
      '<td><input type="text" class="f-qty" value="1"></td>' +
      '<td><input type="text" class="f-unit" placeholder="式"></td>' +
      '<td class="num mono f-amount">0</td>' +
      '<td><select class="f-tax"><option value="excl">外税</option><option value="incl">内税</option><option value="exempt">非課税</option></select></td>' +
      '<td><button type="button" class="btn danger-btn xs-btn f-del">×</button></td>';
    tr.querySelector('.f-name').value = it.item_name || '';
    tr.querySelector('.f-price').value = it.unit_price || 0;
    tr.querySelector('.f-qty').value = it.quantity != null ? String(it.quantity) : '1';
    tr.querySelector('.f-unit').value = it.unit || '';
    tr.querySelector('.f-tax').value = it.tax_type || 'excl';
    tr.querySelectorAll('input,select').forEach(el => {
      el.addEventListener('input', recalc);
      el.addEventListener('change', recalc);
    });
    tr.querySelector('.f-del').addEventListener('click', function(){
      tr.remove();
      if (tbody.querySelectorAll('tr').length === 0) addRow();
      recalc();
    });
    tbody.appendChild(tr);
    recalc();
  }

  (initItems.length ? initItems : [{}]).forEach(addRow);
  document.getElementById('btn-add-line').addEventListener('click', () => addRow());
  document.getElementById('doc-tax-rate').addEventListener('input', recalc);
  form.addEventListener('submit', recalc);
})();
"""
    return layout(page_title, body, active_nav="documents", extra_script=doc_editor_js)


def _render_sample_data_card(uid):
    summary = sample_data_summary(uid)
    total = summary.get("total", 0)
    if total > 0:
        detail = (
            "定期項目 " + str(summary.get("subscriptions", 0)) + "件"
            " / カレンダー明細 " + str(summary.get("calendar_entries", 0)) + "件"
            " / 帳票 " + str(summary.get("documents", 0)) + "件"
            " / 取引先 " + str(summary.get("customers", 0)) + "件"
            " / 口座 " + str(summary.get("accounts", 0)) + "件"
            " / 指定休日 " + str(summary.get("holidays", 0)) + "件"
            " / 自社設定 " + str(summary.get("settings", 0)) + "件"
        )
        action_html = (
            '<p class="muted small">現在、動作確認用の架空サンプルデータ（合計 '
            + str(total)
            + "件："
            + esc(detail)
            + "）が登録されています。<br>"
            "本格的にご自身のデータを使い始める際は、下のボタンで<strong>サンプルデータのみ安全に削除</strong>できます"
            "（ログインアカウントと手動で登録・保存したデータは消えません）。</p>"
            '<form method="post" action="?a=sample_reset" onsubmit="return confirm(\'サンプルデータのみを一括削除しますか？（手動登録データとアカウントは保持されます）\')">'
            '<button type="submit" class="btn danger-btn">サンプルデータを一括リセット</button>'
            "</form>"
        )
    else:
        action_html = (
            '<p class="muted small">現在サンプルデータは登録されていません。動作を試したい場合は再投入できます。</p>'
            '<form method="post" action="?a=sample_reseed" onsubmit="return confirm(\'動作確認用の架空サンプルデータを再投入しますか？\')">'
            '<button type="submit" class="btn secondary-btn">サンプルデータを再投入</button>'
            "</form>"
        )
    return (
        '<section class="card">'
        "<h2>サンプルデータの管理</h2>"
        + action_html
        + "</section>"
    )


def render_customers_settings_page(uid, edit_customer=None, notice=""):
    customers = list_customers(uid)
    settings = get_all_settings(uid)
    ec = edit_customer or {}

    notice_html = '<p class="notice">' + esc(notice) + "</p>" if notice else ""

    cust_rows = []
    for c in customers:
        cust_rows.append(
            "<tr>"
            "<td><strong>" + esc(c["name"]) + "</strong>"
            + ('<div class="muted xs">' + esc(c["department"]) + " " + esc(c["contact_name"]) + "</div>" if (c.get("department") or c.get("contact_name")) else "")
            + "</td>"
            "<td>" + esc(c.get("postal_code", "")) + " " + esc(c.get("address1", "")) + " " + esc(c.get("address2", "")) + "</td>"
            "<td>" + esc(c.get("tel", "")) + (" / " + esc(c["fax"]) if c.get("fax") else "") + "</td>"
            "<td>" + esc(c.get("payment_terms", "")) + "</td>"
            '<td class="nowrap actions-cell">'
            '<a href="?a=customers&edit_cid=' + str(c["id"]) + '" class="btn secondary-btn xs-btn">編集</a> '
            '<form method="post" action="?a=customer_delete" class="inline-form" onsubmit="return confirm(\'この取引先を削除しますか？\')">'
            '<input type="hidden" name="id" value="' + str(c["id"]) + '">'
            '<button type="submit" class="btn danger-btn xs-btn">削除</button></form>'
            "</td></tr>"
        )
    if not cust_rows:
        cust_rows.append('<tr><td colspan="5" class="muted center-cell">取引先がまだ登録されていません。</td></tr>')

    body = (
        notice_html
        + '<section class="card">'
        '<div class="section-head"><div><h1>取引先マスタ</h1>'
        '<p class="muted small">請求サブスク・請求書・見積書で共通利用する取引先情報を管理します。</p></div></div>'
        '<form method="post" action="?a=customer_save" class="stack-form sub-panel">'
        '<input type="hidden" name="id" value="' + str(to_int(ec.get("id"), 0)) + '">'
        '<div class="side-subhead"><strong>' + ("取引先を編集" if ec.get("id") else "新規取引先を登録") + "</strong>"
        + ('<a href="?a=customers" class="btn ghost-btn xs-btn">新規作成に戻る</a>' if ec.get("id") else "")
        + "</div>"
        '<div class="form-row-4">'
        '<label class="field"><span>会社名・屋号 *</span><input type="text" name="name" required value="' + esc(ec.get("name", "")) + '"></label>'
        '<label class="field"><span>部署</span><input type="text" name="department" value="' + esc(ec.get("department", "")) + '"></label>'
        '<label class="field"><span>担当者名</span><input type="text" name="contact_name" value="' + esc(ec.get("contact_name", "")) + '"></label>'
        '<label class="field"><span>敬称</span><select name="honorific">'
        '<option value="御中"' + (" selected" if ec.get("honorific", "御中") == "御中" else "") + ">御中</option>"
        '<option value="様"' + (" selected" if ec.get("honorific") == "様" else "") + ">様</option>"
        "</select></label>"
        "</div>"
        '<div class="form-row-3">'
        '<label class="field"><span>郵便番号</span><input type="text" name="postal_code" value="' + esc(ec.get("postal_code", "")) + '" placeholder="〒000-0000"></label>'
        '<label class="field"><span>住所1</span><input type="text" name="address1" value="' + esc(ec.get("address1", "")) + '"></label>'
        '<label class="field"><span>住所2</span><input type="text" name="address2" value="' + esc(ec.get("address2", "")) + '"></label>'
        "</div>"
        '<div class="form-row-4">'
        '<label class="field"><span>TEL</span><input type="text" name="tel" value="' + esc(ec.get("tel", "")) + '"></label>'
        '<label class="field"><span>FAX</span><input type="text" name="fax" value="' + esc(ec.get("fax", "")) + '"></label>'
        '<label class="field"><span>メール</span><input type="email" name="email" value="' + esc(ec.get("email", "")) + '"></label>'
        '<label class="field"><span>デフォルト支払条件</span><input type="text" name="payment_terms" value="' + esc(ec.get("payment_terms", "")) + '" placeholder="翌月末日振込"></label>'
        "</div>"
        '<label class="field"><span>備考</span><input type="text" name="memo" value="' + esc(ec.get("memo", "")) + '"></label>'
        '<div class="form-actions"><button type="submit" class="btn primary-btn">' + ("取引先を更新" if ec.get("id") else "取引先を登録") + "</button></div>"
        "</form>"
        '<div class="table-wrap"><table class="data-table">'
        "<thead><tr><th>取引先名</th><th>住所</th><th>TEL / FAX</th><th>支払条件</th><th>操作</th></tr></thead>"
        "<tbody>" + "".join(cust_rows) + "</tbody></table></div>"
        "</section>"
        # Own company settings
        '<section class="card">'
        "<h2>自社情報・帳票デフォルト設定</h2>"
        '<p class="muted small">見積書・請求書・領収書に印字される自社情報と振込先口座を設定します。</p>'
        '<form method="post" action="?a=settings_save" class="stack-form">'
        '<div class="form-row-3">'
        '<label class="field"><span>自社名 / 屋号</span><input type="text" name="company_name" value="' + esc(settings.get("company_name", "")) + '"></label>'
        '<label class="field"><span>郵便番号</span><input type="text" name="company_post" value="' + esc(settings.get("company_post", "")) + '"></label>'
        '<label class="field"><span>インボイス登録番号</span><input type="text" name="invoice_reg_no" value="' + esc(settings.get("invoice_reg_no", "")) + '" placeholder="T0000000000000"></label>'
        "</div>"
        '<div class="form-row-3">'
        '<label class="field"><span>住所1</span><input type="text" name="company_add1" value="' + esc(settings.get("company_add1", "")) + '"></label>'
        '<label class="field"><span>住所2</span><input type="text" name="company_add2" value="' + esc(settings.get("company_add2", "")) + '"></label>'
        '<label class="field"><span>TEL / FAX</span><input type="text" name="company_telfax" value="' + esc(settings.get("company_telfax", "")) + '" placeholder="TEL:075-xxx-xxxx"></label>'
        "</div>"
        '<label class="field"><span>振込先口座</span><input type="text" name="bank_account" value="' + esc(settings.get("bank_account", "")) + '" placeholder="○○銀行 ○○支店 普通 1234567 名義：..."></label>'
        '<div class="form-row-4">'
        '<label class="field"><span>請求番号プレフィックス</span><input type="text" name="invoice_prefix" value="' + esc(settings.get("invoice_prefix", "INV-")) + '"></label>'
        '<label class="field"><span>見積番号プレフィックス</span><input type="text" name="estimate_prefix" value="' + esc(settings.get("estimate_prefix", "EST-")) + '"></label>'
        '<label class="field"><span>デフォルト支払条件</span><input type="text" name="default_payment_terms" value="' + esc(settings.get("default_payment_terms", "")) + '"></label>'
        '<label class="field"><span>デフォルト見積有効期限</span><input type="text" name="default_valid_until" value="' + esc(settings.get("default_valid_until", "")) + '"></label>'
        "</div>"
        '<div class="form-row-2">'
        '<label class="field"><span>請求書デフォルト備考</span><textarea name="default_invoice_note" rows="2">' + esc(settings.get("default_invoice_note", "")) + "</textarea></label>"
        '<label class="field"><span>見積書デフォルト備考</span><textarea name="default_estimate_note" rows="2">' + esc(settings.get("default_estimate_note", "")) + "</textarea></label>"
        "</div>"
        '<div class="logo-setting-box">'
        '<input type="hidden" name="company_logo" id="company-logo-input" value="' + esc(settings.get("company_logo", "")) + '">'
        '<div class="logo-setting-controls">'
        '<label class="field"><span>請求書・領収書・見積書ロゴ画像</span>'
        '<select id="company-logo-preset">'
        '<option value=""' + (" selected" if not settings.get("company_logo", "") else "") + ">ロゴを表示しない</option>"
        + ('<option value="__custom__" selected>アップロード済みカスタム画像</option>' if (settings.get("company_logo", "").startswith("data:image/")) else "")
        + "</select></label>"
        '<label class="field"><span>別のロゴ画像を選択（PNG / JPG / SVG）</span>'
        '<input type="file" id="company-logo-file" accept="image/*"></label>'
        "</div>"
        '<div class="logo-preview-box">'
        '<img id="company-logo-preview" class="logo-preview-img" src="' + esc(settings.get("company_logo", "")) + '" alt="ロゴプレビュー"' + ("" if settings.get("company_logo", "") else " hidden") + ">"
        '<span id="company-logo-empty" class="muted small"' + (" hidden" if settings.get("company_logo", "") else "") + ">ロゴ未設定</span>"
        "</div>"
        "</div>"
        '<div class="form-actions"><button type="submit" class="btn primary-btn">自社設定を保存</button></div>'
        "</form></section>"
        + _render_sample_data_card(uid)
    )
    settings_js = r"""
(function(){
  const input = document.getElementById('company-logo-input');
  const preset = document.getElementById('company-logo-preset');
  const fileEl = document.getElementById('company-logo-file');
  const preview = document.getElementById('company-logo-preview');
  const emptyEl = document.getElementById('company-logo-empty');
  if (!input || !preset) return;

  function syncPreview(val){
    input.value = val || '';
    if (val){
      preview.src = val;
      preview.hidden = false;
      emptyEl.hidden = true;
    } else {
      preview.hidden = true;
      emptyEl.hidden = false;
    }
  }

  preset.addEventListener('change', function(){
    if (preset.value !== '__custom__'){
      syncPreview(preset.value);
    }
  });

  if (fileEl){
    fileEl.addEventListener('change', function(){
      const f = fileEl.files && fileEl.files[0];
      if (!f) return;
      if (f.size > 2 * 1024 * 1024){
        alert('画像サイズは2MB以下にしてください。');
        fileEl.value = '';
        return;
      }
      const reader = new FileReader();
      reader.onload = function(){
        const dataUrl = String(reader.result || '');
        if (!preset.querySelector('option[value="__custom__"]')){
          const opt = document.createElement('option');
          opt.value = '__custom__';
          opt.textContent = '選択した画像（' + f.name + '）';
          preset.appendChild(opt);
        }
        preset.value = '__custom__';
        syncPreview(dataUrl);
      };
      reader.readAsDataURL(f);
    });
  }
})();
"""
    return layout("取引先・設定", body, active_nav="customers", extra_script=settings_js)


def render_accounts_page(uid, edit_account=None, notice=""):
    from ochawan.store import list_account_transfers, list_accounts_with_balances

    accounts = list_accounts_with_balances(uid)
    transfers = list_account_transfers(uid, limit=200)
    ea = edit_account or {}
    ea_type = ea.get("account_type") or "bank"
    today_iso = datetime.date.today().isoformat()
    notice_html = '<p class="notice">' + esc(notice) + "</p>" if notice else ""

    bank_total = sum(a["current_balance"] for a in accounts if a["account_type"] == "bank" and a["balance_active"])
    barcode_total = sum(a["current_balance"] for a in accounts if a["account_type"] == "barcode" and a["balance_active"])
    cash_total = sum(a["current_balance"] for a in accounts if a["account_type"] == "cash" and a["balance_active"])
    grand_total = bank_total + barcode_total + cash_total

    balance_cards = []
    for a in accounts:
        atype = a["account_type"]
        is_bank = atype == "bank"
        if is_bank:
            type_badge = '<span class="acc-type-badge is-bank">銀行</span>'
        elif atype == "cash":
            type_badge = '<span class="acc-type-badge is-cash">現金</span>'
        else:
            type_badge = '<span class="acc-type-badge is-barcode">バーコード</span>'
        detail_parts = []
        if is_bank:
            for part in (a.get("bank_name"), a.get("branch_name"), a.get("deposit_type"), a.get("account_number"), a.get("account_holder")):
                if part:
                    detail_parts.append(part)
        detail_html = '<div class="acc-card-detail">' + esc(" ".join(detail_parts)) + "</div>" if detail_parts else ""
        bal_cls = "acc-card-balance is-neg" if a["current_balance"] < 0 else "acc-card-balance"
        if a["balance_active"]:
            net_tr = a["transfer_in"] - a["transfer_out"]
            tr_str = ("+¥" + _money(net_tr)) if net_tr >= 0 else ("-¥" + _money(abs(net_tr)))
            meta_html = (
                '<div class="acc-card-meta">'
                "<span>開始日: " + esc(a["balance_start_date"]) + "</span>"
                "<span>初期: ¥" + _money(a["initial_balance"]) + "</span>"
                "<span>入金: +¥" + _money(a["deposit_total"]) + "</span>"
                "<span>出金: -¥" + _money(a["withdrawal_total"]) + "</span>"
                "<span>移動: " + tr_str + "</span>"
                "</div>"
            )
            bal_html = '<div class="' + bal_cls + '">¥' + _money(a["current_balance"]) + "</div>"
        else:
            meta_html = '<div class="acc-card-meta is-inactive">残高登録開始日が未設定（開始日を設定するとカレンダーの決済口座に表示されます）</div>'
            bal_html = '<div class="acc-card-balance is-unset">未開始</div>'

        balance_cards.append(
            '<div class="acc-balance-card' + (" is-editing" if ea.get("id") == a["id"] else "") + '">'
            '<div class="acc-card-head">'
            '<div class="acc-card-title-wrap">' + type_badge + '<strong>' + esc(a["name"]) + "</strong></div>"
            '<a href="?a=accounts&edit_aid=' + str(a["id"]) + '#account-edit-form" class="btn secondary-btn xs-btn">設定・編集</a>'
            "</div>"
            + detail_html
            + bal_html
            + meta_html
            + "</div>"
        )

    if not balance_cards:
        balance_cards.append('<p class="muted small">口座がまだ登録されていません。</p>')

    acc_opts = ['<option value="">-- 口座を選択 --</option>']
    for a in accounts:
        if a["account_type"] == "bank":
            tag = "[銀行] "
        elif a["account_type"] == "cash":
            tag = "[現金] "
        else:
            tag = "[バーコード] "
        acc_opts.append('<option value="' + str(a["id"]) + '">' + esc(tag + a["name"]) + "</option>")
    acc_opts_html = "".join(acc_opts)

    transfer_rows = []
    for t in transfers:
        transfer_rows.append(
            "<tr>"
            '<td class="mono nowrap">' + esc(t.get("transfer_date", "")) + "</td>"
            "<td>" + esc(t.get("from_account_name") or "（削除済口座）") + "</td>"
            '<td class="center-cell muted">→</td>'
            "<td>" + esc(t.get("to_account_name") or "（削除済口座）") + "</td>"
            '<td class="num-cell mono">¥' + _money(t.get("amount", 0)) + "</td>"
            "<td>" + esc(t.get("memo", "")) + "</td>"
            '<td class="nowrap actions-cell">'
            '<form method="post" action="?a=account_transfer_delete" class="inline-form" onsubmit="return confirm(\'この移動履歴を削除しますか？\')">'
            '<input type="hidden" name="id" value="' + str(t["id"]) + '">'
            '<button type="submit" class="btn danger-btn xs-btn">削除</button></form>'
            "</td></tr>"
        )
    if not transfer_rows:
        transfer_rows.append('<tr><td colspan="7" class="muted center-cell">口座間移動・チャージ履歴はまだありません。</td></tr>')

    master_rows = []
    for a in accounts:
        atype = a["account_type"]
        is_bank = atype == "bank"
        if is_bank:
            type_label = "銀行"
            detail_str = " ".join(
                p for p in (a.get("bank_name"), a.get("branch_name"), a.get("deposit_type"), a.get("account_number"), a.get("account_holder")) if p
            )
        elif atype == "cash":
            type_label = "現金・財布"
            detail_str = "現金・財布"
        else:
            type_label = "バーコード"
            detail_str = "バーコード決済"
        master_rows.append(
            "<tr>"
            "<td>" + type_label + "</td>"
            "<td><strong>" + esc(a["name"]) + "</strong></td>"
            "<td>" + esc(detail_str) + "</td>"
            '<td class="mono nowrap">' + (esc(a["balance_start_date"]) if a["balance_start_date"] else '<span class="muted">未設定</span>') + "</td>"
            '<td class="num-cell mono">¥' + _money(a["initial_balance"]) + "</td>"
            '<td class="num-cell mono">' + (("¥" + _money(a["current_balance"])) if a["balance_active"] else '<span class="muted">-</span>') + "</td>"
            '<td class="nowrap actions-cell">'
            '<a href="?a=accounts&edit_aid=' + str(a["id"]) + '#account-edit-form" class="btn secondary-btn xs-btn">編集</a> '
            '<form method="post" action="?a=account_delete" class="inline-form" onsubmit="return confirm(\'この口座を削除しますか？（関連する移動履歴も削除されます）\')">'
            '<input type="hidden" name="id" value="' + str(a["id"]) + '">'
            '<button type="submit" class="btn danger-btn xs-btn">削除</button></form>'
            "</td></tr>"
        )

    body = (
        notice_html
        # 1. Instant Balance Overview
        + '<section class="card">'
        '<div class="section-head"><div><h1>口座残高・口座設定</h1>'
        '<p class="muted small">各口座の残高登録開始日以降の入金（請求入金済）・出金（支払済）・口座間移動を集計しています。</p></div>'
        '<a href="/" class="btn secondary-btn small-btn">← 年間カレンダーに戻る</a>'
        "</div>"
        '<div class="kpi-strip">'
        '<div class="kpi-box"><span>銀行口座 合計（開始済）</span><strong class="mono">¥' + _money(bank_total) + "</strong></div>"
        '<div class="kpi-box"><span>バーコード 合計（開始済）</span><strong class="mono">¥' + _money(barcode_total) + "</strong></div>"
        '<div class="kpi-box"><span>現金・財布 合計（開始済）</span><strong class="mono">¥' + _money(cash_total) + "</strong></div>"
        '<div class="kpi-box is-accent"><span>全口座 残高合計</span><strong class="mono">¥' + _money(grand_total) + "</strong></div>"
        "</div>"
        '<div class="acc-balance-grid">' + "".join(balance_cards) + "</div>"
        "</section>"
        # 2. Account-to-Account Transfer / PayPay Charge
        '<section class="card">'
        '<div class="section-head"><div><h2>口座間の資金移動・PayPayチャージ・ATM出金</h2>'
        '<p class="muted small">登録済みの口座間でのみ資金を移動します（例：銀行口座 → PayPay へのチャージ、銀行口座 → 財布へのATM出金、銀行間の振替）。</p></div></div>'
        '<form method="post" action="?a=account_transfer_save" class="stack-form sub-panel">'
        '<div class="form-row-4">'
        '<label class="field"><span>移動日付 *</span><input type="date" name="transfer_date" required value="' + esc(today_iso) + '"></label>'
        '<label class="field"><span>移動元口座 *</span><select name="from_account_id" required>' + acc_opts_html + "</select></label>"
        '<label class="field"><span>移動先口座 *</span><select name="to_account_id" required>' + acc_opts_html + "</select></label>"
        '<label class="field"><span>金額（円）*</span><input type="number" name="amount" min="1" step="1" required placeholder="例：10000"></label>'
        "</div>"
        '<div class="form-row-2">'
        '<label class="field"><span>メモ</span><input type="text" name="memo" placeholder="例：PayPayチャージ / ATM出金 / 口座間振替"></label>'
        '<div class="form-actions" style="align-items:flex-end;">'
        '<button type="submit" class="btn primary-btn">口座間移動を登録</button>'
        "</div>"
        "</div>"
        "</form>"
        '<div class="table-wrap"><table class="data-table">'
        "<thead><tr><th>日付</th><th>移動元</th><th></th><th>移動先</th><th class=\"num-cell\">金額</th><th>メモ</th><th>操作</th></tr></thead>"
        "<tbody>" + "".join(transfer_rows) + "</tbody></table></div>"
        "</section>"
        # 3. Account Registration / Editing Form & List
        '<section class="card" id="account-edit-form">'
        '<div class="section-head"><div><h2>口座登録・編集</h2>'
        '<p class="muted small">初期口座残高と残高登録開始日を設定すると、その日付以降のカレンダー明細で決済口座・入金先口座として選択できるようになります。</p></div></div>'
        '<form method="post" action="?a=account_save" class="stack-form sub-panel">'
        '<input type="hidden" name="id" value="' + str(to_int(ea.get("id"), 0)) + '">'
        '<div class="side-subhead"><strong>' + ("口座を編集：" + esc(ea.get("name", "")) if ea.get("id") else "新規口座を登録") + "</strong>"
        + ('<a href="?a=accounts" class="btn ghost-btn xs-btn">新規登録に戻る</a>' if ea.get("id") else "")
        + "</div>"
        '<div class="form-row-4">'
        '<label class="field"><span>口座種別</span><select name="account_type" id="acc-type-select">'
        '<option value="bank"' + (" selected" if ea_type == "bank" else "") + ">銀行</option>"
        '<option value="barcode"' + (" selected" if ea_type == "barcode" else "") + ">バーコード</option>"
        '<option value="cash"' + (" selected" if ea_type == "cash" else "") + ">現金・財布</option>"
        "</select></label>"
        '<label class="field"><span>表示名（選択リスト表示用）</span><input type="text" name="name" value="' + esc(ea.get("name", "")) + '" placeholder="例：PayPay銀行 / PayPay / 財布（現金）"></label>'
        '<label class="field"><span>初期口座残高（円）</span><input type="number" name="initial_balance" step="1" value="' + str(to_int(ea.get("initial_balance"), 0)) + '"></label>'
        '<label class="field"><span>残高登録開始日</span><input type="date" name="balance_start_date" value="' + esc(ea.get("balance_start_date", "")) + '"></label>'
        "</div>"
        '<div id="acc-bank-fields" class="form-row-4"' + (" hidden" if ea_type != "bank" else "") + ">"
        '<label class="field"><span>銀行名</span><input type="text" name="bank_name" value="' + esc(ea.get("bank_name", "")) + '" placeholder="例：PayPay銀行"></label>'
        '<label class="field"><span>支店名</span><input type="text" name="branch_name" value="' + esc(ea.get("branch_name", "")) + '" placeholder="例：本店営業部"></label>'
        '<label class="field"><span>預金種別</span><input type="text" name="deposit_type" value="' + esc(ea.get("deposit_type", "普通" if not ea.get("id") else "")) + '" placeholder="普通"></label>'
        '<label class="field"><span>口座番号</span><input type="text" name="account_number" value="' + esc(ea.get("account_number", "")) + '" placeholder="1234567"></label>'
        "</div>"
        '<div class="form-row-3">'
        '<label class="field" id="acc-holder-wrap"' + (" hidden" if ea_type != "bank" else "") + '><span>口座名義</span><input type="text" name="account_holder" value="' + esc(ea.get("account_holder", "")) + '" placeholder="例：ヤマダ タロウ"></label>'
        '<label class="field"><span>表示順</span><input type="number" name="sort_order" step="1" value="' + str(to_int(ea.get("sort_order"), len(accounts) + 1)) + '"></label>'
        '<label class="field"><span>備考</span><input type="text" name="memo" value="' + esc(ea.get("memo", "")) + '"></label>'
        "</div>"
        '<div class="form-actions"><button type="submit" class="btn primary-btn">' + ("口座を更新" if ea.get("id") else "口座を登録") + "</button></div>"
        "</form>"
        '<div class="table-wrap"><table class="data-table">'
        "<thead><tr><th>種別</th><th>表示名</th><th>口座情報</th><th>残高開始日</th><th class=\"num-cell\">初期残高</th><th class=\"num-cell\">現在残高</th><th>操作</th></tr></thead>"
        "<tbody>" + "".join(master_rows) + "</tbody></table></div>"
        "</section>"
    )

    accounts_js = r"""
(function(){
  const sel = document.getElementById('acc-type-select');
  const bankFields = document.getElementById('acc-bank-fields');
  const holderWrap = document.getElementById('acc-holder-wrap');
  if (!sel || !bankFields) return;
  function syncType() {
    const isNonBank = sel.value !== 'bank';
    bankFields.hidden = isNonBank;
    if (holderWrap) holderWrap.hidden = isNonBank;
  }
  sel.addEventListener('change', syncType);
  syncType();
})();
"""
    return layout("口座設定", body, active_nav="accounts", extra_script=accounts_js)


def render_import_page(uid, notice=""):
    from ochawan.csv_import import SOURCE_LABELS, list_import_batches

    batches = list_import_batches(uid)
    notice_html = '<p class="notice">' + esc(notice) + "</p>" if notice else ""

    body = (
        '<script id="import-batches-data" type="application/json">'
        + json_for_script(batches)
        + "</script>"
        '<script id="import-source-labels" type="application/json">'
        + json_for_script(SOURCE_LABELS)
        + "</script>"
        '<section class="card">'
        '<div class="section-head">'
        "<div><h1>CSVインポート（銀行・PayPay明細取込）</h1>"
        '<p class="muted small">みずほ銀行・PayPay銀行・PayPay取引履歴の CSV を自動判定して取り込みます。同じ支払先で毎月ほぼ同日（±3日）・同程度の金額（±25%）の明細は自動で定期サブスクへ変換し、同名の支払先のサブスクは1件に統合します。</p></div>'
        '<div class="head-actions">'
        '<button type="button" id="btn-csv-promote" class="btn secondary-btn">取込済みから定期サブスクを自動抽出</button>'
        '<button type="button" id="btn-reset-all-cal" class="btn danger-btn">手入力・取込データを一括リセット</button>'
        '<a href="/" class="btn secondary-btn">← 年間カレンダーへ</a>'
        "</div>"
        "</div>"
        + notice_html
        + '<div id="csv-dropzone" class="csv-dropzone">'
        '<input type="file" id="csv-file-input" accept=".csv,text/csv" hidden>'
        '<div class="csv-drop-inner">'
        '<strong>CSVファイルをここにドロップ、または選択してください</strong>'
        '<p class="muted small">対応形式：みずほ銀行（Shift-JIS）／ PayPay銀行（Shift-JIS）／ PayPay取引履歴（UTF-8）</p>'
        '<button type="button" id="btn-pick-csv" class="btn primary-btn">CSVファイルを選択</button>'
        "</div></div>"
        '<p id="csv-status" class="status-msg"></p>'
        # Preview area
        '<div id="csv-preview-panel" hidden>'
        '<div id="csv-preview-summary" class="kpi-strip"></div>'
        '<div class="csv-controls">'
        '<div class="csv-control-group">'
        '<select id="csv-view-filter">'
        '<option value="selected">取込対象のみ表示</option>'
        '<option value="all">すべて表示</option>'
        '<option value="excluded">除外・重複のみ表示</option>'
        "</select>"
        '<input type="search" id="csv-search" placeholder="店名・内容・除外理由で絞り込み...">'
        "</div>"
        '<div class="csv-control-group">'
        '<button type="button" id="btn-csv-check-all" class="btn secondary-btn small-btn">表示中を全選択</button>'
        '<button type="button" id="btn-csv-uncheck-all" class="btn secondary-btn small-btn">表示中を全解除</button>'
        '<select id="csv-bulk-cat">'
        '<option value="">選択行のカテゴリーを一括変更...</option>'
        '<option value="barcode">バーコード</option>'
        '<option value="oneoff">ショッピング</option>'
        '<option value="living">生活サブスク</option>'
        '<option value="subsc">サブスク</option>'
        '<option value="billing">請求サブスク</option>'
        "</select>"
        '<label class="check-pill"><input type="checkbox" id="csv-auto-promote" checked><span>毎月の定期払いを自動で定期サブスク化</span></label>'
        '<button type="button" id="btn-csv-commit" class="btn accent-billing">選択した明細をインポート</button>'
        "</div></div>"
        '<div class="table-wrap csv-table-wrap">'
        '<table class="data-table">'
        '<thead><tr><th style="width:4%">取込</th><th style="width:11%">日付</th><th style="width:14%">カテゴリー</th><th>内容 / ショップ</th><th style="width:14%">決済方法</th><th class="num" style="width:11%">金額</th><th style="width:13%">判定</th></tr></thead>'
        '<tbody id="csv-preview-tbody"></tbody>'
        "</table></div>"
        "</div>"
        "</section>"
        # Import History & Rollback
        '<section class="card">'
        "<h2>インポート履歴（一括取り消し対応）</h2>"
        '<p class="muted small">誤って取り込んだ場合でも、バッチ単位でまとめて取り消し（削除）できます。</p>'
        '<div class="table-wrap">'
        '<table class="data-table">'
        '<thead><tr><th>ID</th><th>取込日時</th><th>種別</th><th>ファイル名</th><th class="num">件数</th><th class="num">合計金額</th><th>操作</th></tr></thead>'
        '<tbody id="csv-batches-tbody"></tbody>'
        "</table></div></section>"
    )

    import_js = r"""
(function(){
  const dropzone = document.getElementById('csv-dropzone');
  const fileInput = document.getElementById('csv-file-input');
  const pickBtn = document.getElementById('btn-pick-csv');
  const statusEl = document.getElementById('csv-status');
  const panel = document.getElementById('csv-preview-panel');
  const summaryEl = document.getElementById('csv-preview-summary');
  const tbody = document.getElementById('csv-preview-tbody');
  const batchesTbody = document.getElementById('csv-batches-tbody');
  const viewFilter = document.getElementById('csv-view-filter');
  const searchInput = document.getElementById('csv-search');
  const bulkCat = document.getElementById('csv-bulk-cat');
  const commitBtn = document.getElementById('btn-csv-commit');

  let batches = JSON.parse(document.getElementById('import-batches-data').textContent || '[]');
  const sourceLabels = JSON.parse(document.getElementById('import-source-labels').textContent || '{}');
  let preview = null;
  let rows = [];

  function yen(n){ return '￥' + Math.trunc(Number(n || 0)).toLocaleString('ja-JP'); }
  function esc(s){
    return String(s == null ? '' : s)
      .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }
  function setStatus(msg, isErr){
    statusEl.textContent = msg || '';
    statusEl.classList.toggle('is-error', Boolean(isErr));
  }

  function renderBatches(){
    batchesTbody.replaceChildren();
    if (!batches.length){
      batchesTbody.innerHTML = '<tr><td colspan="7" class="muted center-cell">まだインポート履歴はありません。</td></tr>';
      return;
    }
    batches.forEach(function(b){
      const tr = document.createElement('tr');
      tr.innerHTML =
        '<td class="mono">#' + b.id + '</td>' +
        '<td class="mono nowrap">' + esc(b.created_at) + '</td>' +
        '<td><span class="doc-badge is-est">' + esc(sourceLabels[b.source] || b.source) + '</span></td>' +
        '<td>' + esc(b.filename) + '</td>' +
        '<td class="num mono">' + b.row_count + '件</td>' +
        '<td class="num mono">' + yen(b.total_amount) + '</td>' +
        '<td><button type="button" class="btn danger-btn xs-btn btn-rb">取り消す</button></td>';
      tr.querySelector('.btn-rb').addEventListener('click', async function(){
        if (!confirm('インポート #' + b.id + '（' + b.row_count + '件）をすべて取り消しますか？')) return;
        try {
          setStatus('取り消し中...');
          const res = await fetch('?a=api_csv_rollback', {
            method: 'POST',
            headers: {'Content-Type': 'application/json; charset=utf-8'},
            body: JSON.stringify({ batch_id: b.id })
          });
          const data = await res.json();
          if (!res.ok || !data.ok) throw new Error(data.error || '取り消しに失敗しました。');
          batches = data.batches || [];
          renderBatches();
          setStatus('インポート #' + b.id + '（' + data.deleted + '件）を取り消しました。');
        } catch(err){
          setStatus(err.message, true);
        }
      });
      batchesTbody.appendChild(tr);
    });
  }

  function updateSummary(){
    if (!preview) return;
    let selCount = 0, selTotal = 0;
    rows.forEach(function(r){
      if (r._selected){
        selCount += 1;
        selTotal += Number(r.amount || 0);
      }
    });
    summaryEl.innerHTML =
      '<div class="kpi-card is-subsc"><span>検出フォーマット</span><strong>' + esc(preview.source_label) + '</strong></div>' +
      '<div class="kpi-card is-billing"><span>取込選択中</span><strong>' + selCount + ' 件 / ' + yen(selTotal) + '</strong></div>' +
      '<div class="kpi-card is-living"><span>重複スキップ</span><strong>' + preview.duplicate_count + ' 件</strong></div>' +
      '<div class="kpi-card"><span>CSV全明細 / デフォルト除外</span><strong>' + preview.total_rows + ' 件（除外 ' + preview.excluded_count + '）</strong></div>';
    commitBtn.textContent = '選択した ' + selCount + ' 件をインポート';
    commitBtn.disabled = selCount === 0;
  }

  function filteredRows(){
    const vf = viewFilter.value;
    const kw = (searchInput.value || '').trim().toLowerCase();
    return rows.filter(function(r){
      if (vf === 'selected' && !r._selected) return false;
      if (vf === 'excluded' && r._selected) return false;
      if (kw){
        const hay = (r.date + ' ' + r.title + ' ' + r.vendor + ' ' + r.payment_method + ' ' + (r.skip_reason || '')).toLowerCase();
        if (hay.indexOf(kw) === -1) return false;
      }
      return true;
    });
  }

  function renderPreviewTable(){
    tbody.replaceChildren();
    const list = filteredRows();
    if (!list.length){
      tbody.innerHTML = '<tr><td colspan="7" class="muted center-cell">該当する行はありません。</td></tr>';
      updateSummary();
      return;
    }
    const maxShow = 400;
    const slice = list.slice(0, maxShow);
    slice.forEach(function(r){
      const tr = document.createElement('tr');
      if (!r._selected) tr.className = 'csv-row-dim';
      const statusHtml = r.already_imported
        ? '<span class="status-pill is-lost">取込済(重複)</span>'
        : r.skip_reason
          ? '<span class="status-pill">' + esc(r.skip_reason) + '</span>'
          : '<span class="status-pill is-paid">取込対象</span>';

      tr.innerHTML =
        '<td class="center"><input type="checkbox" class="csv-cb"' + (r._selected ? ' checked' : '') + (r.already_imported ? ' disabled' : '') + '></td>' +
        '<td class="mono nowrap">' + esc(r.date) + '</td>' +
        '<td><select class="csv-cat-sel">' +
          '<option value="barcode">バーコード</option>' +
          '<option value="oneoff">ショッピング</option>' +
          '<option value="living">生活サブスク</option>' +
          '<option value="subsc">サブスク</option>' +
          '<option value="billing">請求サブスク</option>' +
        '</select></td>' +
        '<td><div>' + esc(r.title) + '</div>' + (r.vendor && r.vendor !== r.title ? '<div class="muted xs">' + esc(r.vendor) + '</div>' : '') + '</td>' +
        '<td class="nowrap small">' + esc(r.payment_method) + '</td>' +
        '<td class="num mono nowrap">' + yen(r.amount) + '</td>' +
        '<td class="nowrap">' + statusHtml + '</td>';

      const sel = tr.querySelector('.csv-cat-sel');
      sel.value = r.category;
      sel.addEventListener('change', function(){ r.category = sel.value; });

      const cb = tr.querySelector('.csv-cb');
      cb.addEventListener('change', function(){
        r._selected = cb.checked;
        tr.classList.toggle('csv-row-dim', !r._selected);
        updateSummary();
      });
      tbody.appendChild(tr);
    });
    if (list.length > maxShow){
      const more = document.createElement('tr');
      more.innerHTML = '<td colspan="7" class="muted center-cell">表示は先頭 ' + maxShow + ' 件まで（残り ' + (list.length - maxShow) + ' 件もインポート対象に含まれます。検索欄で絞り込めます）</td>';
      tbody.appendChild(more);
    }
    updateSummary();
  }

  function handleFile(file){
    if (!file) return;
    setStatus('CSVを解析中...');
    const reader = new FileReader();
    reader.onload = async function(){
      try {
        const bytes = new Uint8Array(reader.result);
        let binary = '';
        const chunk = 0x8000;
        for (let i = 0; i < bytes.length; i += chunk){
          binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
        }
        const b64 = btoa(binary);
        const res = await fetch('?a=api_csv_preview', {
          method: 'POST',
          headers: {'Content-Type': 'application/json; charset=utf-8'},
          body: JSON.stringify({ filename: file.name, content_b64: b64 })
        });
        const data = await res.json();
        if (!res.ok || !data.ok) throw new Error(data.error || '解析エラー');
        preview = data.preview;
        rows = (preview.items || []).map(function(it){
          return Object.assign({ _selected: Boolean(it.default_selected) }, it);
        });
        panel.hidden = false;
        renderPreviewTable();
        setStatus(preview.source_label + '（' + file.name + '）を読み込みました。内容を確認して「インポート」を押してください。');
      } catch(err){
        setStatus(err.message, true);
      }
    };
    reader.readAsArrayBuffer(file);
  }

  pickBtn.addEventListener('click', function(){ fileInput.click(); });
  fileInput.addEventListener('change', function(){
    if (fileInput.files && fileInput.files[0]) handleFile(fileInput.files[0]);
    fileInput.value = '';
  });
  dropzone.addEventListener('dragover', function(ev){
    ev.preventDefault();
    dropzone.classList.add('is-dragover');
  });
  dropzone.addEventListener('dragleave', function(){
    dropzone.classList.remove('is-dragover');
  });
  dropzone.addEventListener('drop', function(ev){
    ev.preventDefault();
    dropzone.classList.remove('is-dragover');
    if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0]){
      handleFile(ev.dataTransfer.files[0]);
    }
  });

  viewFilter.addEventListener('change', renderPreviewTable);
  searchInput.addEventListener('input', renderPreviewTable);

  document.getElementById('btn-csv-check-all').addEventListener('click', function(){
    filteredRows().forEach(function(r){ if (!r.already_imported) r._selected = true; });
    renderPreviewTable();
  });
  document.getElementById('btn-csv-uncheck-all').addEventListener('click', function(){
    filteredRows().forEach(function(r){ r._selected = false; });
    renderPreviewTable();
  });
  bulkCat.addEventListener('change', function(){
    if (!bulkCat.value) return;
    filteredRows().forEach(function(r){ if (r._selected) r.category = bulkCat.value; });
    bulkCat.value = '';
    renderPreviewTable();
  });

  commitBtn.addEventListener('click', async function(){
    const selected = rows.filter(function(r){ return r._selected && !r.already_imported; });
    if (!selected.length) return;
    if (!confirm(selected.length + ' 件の明細をカレンダーへインポートしますか？')) return;
    commitBtn.disabled = true;
    try {
      setStatus('インポート実行中...');
      const autoPromoteEl = document.getElementById('csv-auto-promote');
      const payload = {
        source: preview.source,
        filename: preview.filename,
        auto_promote: autoPromoteEl ? autoPromoteEl.checked : true,
        items: selected.map(function(r){
          return {
            external_id: r.external_id,
            date: r.date,
            title: r.title,
            vendor: r.vendor,
            payment_method: r.payment_method,
            category: r.category,
            amount: r.amount,
            memo: r.memo
          };
        })
      };
      const res = await fetch('?a=api_csv_commit', {
        method: 'POST',
        headers: {'Content-Type': 'application/json; charset=utf-8'},
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || 'インポートに失敗しました。');
      batches = data.batches || [];
      renderBatches();
      selected.forEach(function(r){
        r.already_imported = true;
        r._selected = false;
        r.skip_reason = '取込済(重複)';
      });
      preview.duplicate_count += data.result.imported;
      renderPreviewTable();
      const promo = data.result.promoted || [];
      let msg = 'インポート完了：' + data.result.imported + ' 件を取り込みました（重複スキップ ' + data.result.skipped + ' 件）。';
      if (promo.length > 0){
        msg += ' 定期サブスクへ ' + promo.length + ' 件を自動登録：' + promo.map(function(x){ return x.name + '(' + yen(x.amount) + ')'; }).join('、');
      }
      setStatus(msg);
    } catch(err){
      setStatus(err.message, true);
      commitBtn.disabled = false;
    }
  });

  const promoteBtn = document.getElementById('btn-csv-promote');
  if (promoteBtn){
    promoteBtn.addEventListener('click', async function(){
      try {
        setStatus('定期サブスク候補を抽出中...');
        const res = await fetch('?a=api_csv_promote', {
          method: 'POST',
          headers: {'Content-Type': 'application/json; charset=utf-8'},
          body: JSON.stringify({})
        });
        const data = await res.json();
        if (!res.ok || !data.ok) throw new Error(data.error || '抽出に失敗しました。');
        const promo = data.promoted || [];
        const merged = data.merged || [];
        const msgs = [];
        if (merged.length > 0){
          msgs.push('同じ支払先のサブスクを ' + merged.length + ' 件に統合しました：' + merged.map(function(x){ return x.name + '（' + (x.merged + 1) + '件→1件）'; }).join('、'));
        }
        if (promo.length > 0){
          msgs.push('定期サブスクへ ' + promo.length + ' 件を自動登録・紐づけしました：' + promo.map(function(x){ return x.name + '(' + x.billing_day + '日 ' + yen(x.amount) + ')'; }).join('、'));
        }
        setStatus(msgs.length ? msgs.join(' ／ ') : '新しく定期サブスクへ変換できる明細（毎月ほぼ同日・同程度の金額）はありませんでした。');
      } catch(err){
        setStatus(err.message, true);
      }
    });
  }

  const resetAllBtn = document.getElementById('btn-reset-all-cal');
  if (resetAllBtn){
    resetAllBtn.addEventListener('click', async function(){
      if (!confirm('手入力分とCSV取込分のカレンダー明細・定期サブスクをすべて削除してリセットします。\n※ログイン情報・取引先・自社設定・請求書／見積書履歴・休日はそのまま残ります。\n実行してよろしいですか？')) return;
      try {
        setStatus('リセット実行中...');
        const res = await fetch('?a=api_reset_calendar', {
          method: 'POST',
          headers: {'Content-Type': 'application/json; charset=utf-8'},
          body: JSON.stringify({})
        });
        const data = await res.json();
        if (!res.ok || !data.ok) throw new Error(data.error || 'リセットに失敗しました。');
        batches = data.batches || [];
        renderBatches();
        panel.hidden = true;
        preview = null;
        rows = [];
        const r = data.result || {};
        setStatus('リセット完了：明細 ' + (r.deleted_entries || 0) + ' 件、サブスク ' + (r.deleted_subscriptions || 0) + ' 件を削除しました。CSVを再インポートできます。');
      } catch(err){
        setStatus(err.message, true);
      }
    });
  }

  renderBatches();
})();
"""
    return layout("CSVインポート", body, active_nav="import", extra_script=import_js)
