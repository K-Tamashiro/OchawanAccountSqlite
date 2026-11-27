(function () {
  'use strict';

  const stateEl = document.getElementById('app-state');
  if (!stateEl) return;
  let appState;
  try {
    appState = JSON.parse(stateEl.textContent || '{}');
  } catch (e) {
    return;
  }

  let calData = appState.calendar;
  let activeFilter = 'all';
  let activeSideTab = 'subsc';
  let activeCatTab = 'subsc';
  let selectedDate = calData ? calData.today : '';
  const expandedMonthGroups = new Set();
  const collapsedMonths = new Set();
  let lastInitFy = null;
  const MONTH_CAT_ORDER = ['billing', 'living', 'subsc', 'oneoff', 'barcode'];

  function isMobileView() {
    return Boolean(window.matchMedia && window.matchMedia('(max-width: 768px)').matches);
  }

  function initCollapsedStateForFy() {
    if (!calData) return;
    const fyKey = String(calData.fiscal_year) + ':' + String(calData.fiscal_start_month);
    if (lastInitFy === fyKey) return;
    lastInitFy = fyKey;
    collapsedMonths.clear();
    if (isMobileView()) {
      const todayYm = (calData.today || '').slice(0, 7);
      (calData.months || []).forEach(function (mObj) {
        if (mObj.ym !== todayYm) {
          collapsedMonths.add(mObj.ym);
        }
      });
    }
  }

  function syncToggleMonthsButton() {
    const btn = document.getElementById('btn-toggle-months');
    if (!btn || !calData) return;
    const allExpanded = collapsedMonths.size === 0;
    btn.textContent = allExpanded ? 'すべて折りたたむ' : '全月を展開';
    btn.setAttribute('aria-pressed', allExpanded ? 'false' : 'true');
  }

  const DOWS = ['日', '月', '火', '水', '木', '金', '土'];
  const CAT_LABELS = {
    subsc: 'サブスク',
    living: '生活サブスク',
    billing: '請求サブスク',
    oneoff: 'ショッピング',
    barcode: 'バーコード',
  };
  const CAT_DESC = {
    subsc: 'AI課金・ATOK・M365などの定額サブスク',
    living: '家賃・水道・電気・ガス・ドコモ・保険等の生活変動費',
    billing: '顧客への毎月請求や半年ごとの年間半期保守費',
  };
  const CYCLE_LABELS = {
    monthly: '毎月',
    semiannual: '半年ごと',
    yearly: '年1回',
    custom_months: '指定月',
  };
  const HOLIDAY_RULE_LABELS = {
    none: '',
    prev: '銀行休業時:前倒し',
    next: '銀行休業時:翌営業日',
  };
  const STATUS_LABELS = {
    planned: '予定',
    paid: '済',
    billed: '請求済',
    skipped: 'スキップ',
  };

  // DOM references
  const annualCalEl = document.getElementById('annual-calendar');
  const annualSummaryEl = document.getElementById('annual-summary');
  const fyTitleEl = document.getElementById('cal-fy-title');
  const fiscalMonthSelect = document.getElementById('fiscal-start-month');
  const sideStatusEl = document.getElementById('side-status');
  const subscListEl = document.getElementById('subscription-list');
  const subscForm = document.getElementById('subsc-form');
  const oneoffForm = document.getElementById('oneoff-form');
  const oneoffListEl = document.getElementById('oneoff-list');
  const holidayForm = document.getElementById('holiday-form');
  const holidayNameInput = document.getElementById('holiday-name-input');
  const holidayDayInput = document.getElementById('holiday-day-input');
  const holidayListEl = document.getElementById('holiday-list');
  const dayDialog = document.getElementById('day-dialog');
  const overrideForm = document.getElementById('override-form');
  const dayQuickOneoff = document.getElementById('day-quick-oneoff');

  function yen(n) {
    const v = Math.trunc(Number(n || 0));
    return '￥' + v.toLocaleString('ja-JP');
  }

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function setStatus(msg, isError) {
    if (!sideStatusEl) return;
    sideStatusEl.textContent = msg || '';
    sideStatusEl.classList.toggle('is-error', Boolean(isError));
  }

  async function apiPost(action, payload) {
    const body = Object.assign({ fy: calData ? calData.fiscal_year : '' }, payload || {});
    const res = await fetch('?a=' + encodeURIComponent(action), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json; charset=utf-8' },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error((data && data.error) || '通信エラーが発生しました。');
    }
    if (data.calendar) {
      calData = data.calendar;
      renderAll();
    }
    return data;
  }

  async function loadFiscalYear(fy) {
    try {
      setStatus('読み込み中...');
      const res = await fetch('?a=api_calendar&fy=' + encodeURIComponent(String(fy)));
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || '取得エラー');
      calData = data.calendar;
      renderAll();
      setStatus('');
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function matchesFilter(cat) {
    return activeFilter === 'all' || cat === activeFilter;
  }

  // =========================================================================
  // 1. Annual Summary Strip
  // =========================================================================
  function renderAnnualSummary() {
    if (!annualSummaryEl || !calData) return;
    const t = calData.annual_totals || {};
    const net = Number(t.net_total || 0);
    const netCls = net >= 0 ? 'is-pos' : 'is-neg';
    const netSign = net > 0 ? '+' : '';
    annualSummaryEl.innerHTML =
      '<div class="sum-card is-subsc"><span>サブスク年間計</span><strong>' + yen(t.subsc_total) + '</strong></div>' +
      '<div class="sum-card is-living"><span>生活サブスク年間計</span><strong>' + yen(t.living_total) + '</strong></div>' +
      '<div class="sum-card is-oneoff"><span>ショッピング年間計</span><strong>' + yen(t.oneoff_total) + '</strong></div>' +
      '<div class="sum-card is-barcode"><span>バーコード年間計</span><strong>' + yen(t.barcode_total) + '</strong></div>' +
      '<div class="sum-card is-expense"><span>支出 総合計（年間）</span><strong>' + yen(t.expense_total) + '</strong></div>' +
      '<div class="sum-card is-billing"><span>請求サブスク年間計</span><strong>' + yen(t.billing_total) + '</strong></div>' +
      '<div class="sum-card is-net"><span>年間収支（請求 − 支出）</span><strong class="' + netCls + '">' + netSign + yen(net) + '</strong></div>';
  }

  // =========================================================================
  // 2. 12-Month Annual Calendar (PROTAGONIST) + Per-Month Item List Below
  // =========================================================================
  function renderAnnualCalendar() {
    if (!annualCalEl || !calData) return;

    if (fyTitleEl) {
      fyTitleEl.textContent =
        calData.fiscal_year + '年度（' +
        calData.fy_start.replace(/-/g, '/') + ' ～ ' +
        calData.fy_end.replace(/-/g, '/') + '）';
    }
    if (fiscalMonthSelect) {
      fiscalMonthSelect.value = String(calData.fiscal_start_month || 1);
    }

    initCollapsedStateForFy();
    const official = calData.official_holidays || {};
    const customHol = calData.custom_holidays || {};
    const daysMap = calData.days_map || {};
    const todayIso = calData.today || '';
    const todayYm = todayIso.slice(0, 7);

    annualCalEl.replaceChildren();

    (calData.months || []).forEach(function (mObj) {
      const yr = mObj.year;
      const m = mObj.month;
      const ym = mObj.ym;
      const isCollapsed = collapsedMonths.has(ym);
      const card = document.createElement('div');
      card.className =
        'cal-month' +
        (ym === todayYm ? ' is-current-month' : '') +
        (isCollapsed ? ' is-collapsed' : '');
      card.dataset.ym = ym;

      // Month Header (shows Monthly Net P&L; click/tap to fold/unfold)
      const head = document.createElement('button');
      head.type = 'button';
      head.className = 'cal-month-head';
      head.setAttribute('aria-expanded', isCollapsed ? 'false' : 'true');

      const leftWrap = document.createElement('span');
      leftWrap.className = 'cal-month-left';
      const chev = document.createElement('span');
      chev.className = 'cal-month-chevron';
      chev.textContent = isCollapsed ? '▶' : '▼';
      const titleSpan = document.createElement('span');
      titleSpan.className = 'cal-month-title';
      titleSpan.textContent = yr + '年 ' + m + '月';
      leftWrap.appendChild(chev);
      leftWrap.appendChild(titleSpan);
      head.appendChild(leftWrap);

      const mt = mObj.totals || {};
      const netVal = Math.trunc(Number(mt.net_total || 0));
      const pills = document.createElement('span');
      pills.className = 'cal-month-pills';
      const pNet = document.createElement('span');
      if (netVal > 0) {
        pNet.className = 'cal-pill is-net-pos';
        pNet.textContent = '収支 +' + yen(netVal);
      } else if (netVal < 0) {
        pNet.className = 'cal-pill is-net-neg';
        pNet.textContent = '収支 -' + yen(Math.abs(netVal));
      } else {
        pNet.className = 'cal-pill is-net-zero';
        pNet.textContent = '収支 ' + yen(0);
      }
      pills.appendChild(pNet);
      head.appendChild(pills);
      card.appendChild(head);

      // Collapsible Month Body (calendar grid + category summary + footer)
      const bodyWrap = document.createElement('div');
      bodyWrap.className = 'cal-month-body';
      bodyWrap.hidden = isCollapsed;

      head.addEventListener('click', function () {
        const nowCollapsed = !collapsedMonths.has(ym);
        if (nowCollapsed) collapsedMonths.add(ym);
        else collapsedMonths.delete(ym);
        card.classList.toggle('is-collapsed', nowCollapsed);
        bodyWrap.hidden = nowCollapsed;
        head.setAttribute('aria-expanded', nowCollapsed ? 'false' : 'true');
        chev.textContent = nowCollapsed ? '▶' : '▼';
        syncToggleMonthsButton();
      });

      // Calendar Grid (Sun..Sat)
      const grid = document.createElement('div');
      grid.className = 'cal-month-grid';
      DOWS.forEach(function (d, idx) {
        const el = document.createElement('div');
        el.className = 'cal-dow' + (idx === 0 ? ' is-sun' : idx === 6 ? ' is-sat' : '');
        el.textContent = d;
        grid.appendChild(el);
      });

      const firstDow = new Date(yr, m - 1, 1).getDay();
      const lastDay = new Date(yr, m, 0).getDate();
      for (let i = 0; i < firstDow; i++) {
        const emp = document.createElement('div');
        emp.className = 'cal-day is-empty';
        grid.appendChild(emp);
      }

      for (let day = 1; day <= lastDay; day++) {
        const iso = yr + '-' + String(m).padStart(2, '0') + '-' + String(day).padStart(2, '0');
        const dow = (firstDow + day - 1) % 7;
        const natName = official[iso] || '';
        const custName = customHol[iso] || '';
        const dayItems = (daysMap[iso] || []).filter(function (it) {
          return matchesFilter(it.category);
        });

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.dataset.date = iso;
        const cls = ['cal-day'];
        if (custName) cls.push('is-custom-hol');
        else if (natName) cls.push('is-national');
        else if (dow === 0) cls.push('is-sun');
        else if (dow === 6) cls.push('is-sat');
        else cls.push('is-weekday');

        if (iso === todayIso) cls.push('is-today');
        if (iso === selectedDate) cls.push('is-selected');
        btn.className = cls.join(' ');

        const numSpan = document.createElement('span');
        numSpan.className = 'day-num';
        numSpan.textContent = String(day);
        btn.appendChild(numSpan);

        // Category indicator dots on date cell
        const catsPresent = [];
        dayItems.forEach(function (it) {
          if (it.status !== 'skipped' && catsPresent.indexOf(it.category) === -1) {
            catsPresent.push(it.category);
          }
        });
        if (catsPresent.length > 0) {
          const dots = document.createElement('span');
          dots.className = 'day-dots';
          catsPresent.slice(0, 5).forEach(function (c) {
            const dot = document.createElement('span');
            dot.className = 'day-dot dot-' + c;
            dots.appendChild(dot);
          });
          btn.appendChild(dots);
        }

        const tips = [iso + '（' + DOWS[dow] + '）'];
        if (natName) tips.push('祝：' + natName);
        if (custName) tips.push('休日：' + custName);
        dayItems.forEach(function (it) {
          let line = '[' + (CAT_LABELS[it.category] || it.category) + '] ' + it.name + ' ' + yen(it.amount);
          if (it.vendor) line += ' @' + it.vendor;
          if (it.payment_method) line += ' (' + it.payment_method + ')';
          if (it.scheduled_date && it.scheduled_date !== it.date) {
            line += '（元日:' + it.scheduled_date.slice(5) + '→営業日調整）';
          }
          tips.push(line);
        });
        btn.title = tips.join('\n');

        btn.addEventListener('click', function () {
          handleCalendarDayClick(iso);
        });
        grid.appendChild(btn);
      }
      bodyWrap.appendChild(grid);

      // Under-Calendar Category Summary Rows (Click to expand; 10+ rows scroll)
      const listBox = document.createElement('div');
      listBox.className = 'month-items-box';
      const byCat = { billing: [], living: [], subsc: [], oneoff: [], barcode: [] };
      (mObj.items || []).forEach(function (it) {
        if (byCat[it.category]) byCat[it.category].push(it);
      });

      const catsToShow = MONTH_CAT_ORDER.filter(function (c) {
        return matchesFilter(c);
      });

      catsToShow.forEach(function (cat) {
        const catItems = byCat[cat] || [];
        let catTotal = 0;
        let activeCount = 0;
        catItems.forEach(function (it) {
          if (it.status !== 'skipped') {
            catTotal += Number(it.amount || 0);
            activeCount += 1;
          }
        });

        const groupKey = ym + ':' + cat;
        const isOpen = catItems.length > 0 && expandedMonthGroups.has(groupKey);
        const groupEl = document.createElement('div');
        groupEl.className = 'month-cat-group' + (isOpen ? ' is-open' : '');

        const sumBtn = document.createElement('button');
        sumBtn.type = 'button';
        sumBtn.className =
          'month-cat-summary cat-' + cat + (catItems.length === 0 ? ' is-empty' : '');
        sumBtn.disabled = catItems.length === 0;
        sumBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');

        const prefix = cat === 'billing' && catTotal > 0 ? '+' : '';
        const chevron = catItems.length === 0 ? '·' : (isOpen ? '▼' : '▶');
        sumBtn.innerHTML =
          '<span class="month-cat-chevron">' + chevron + '</span>' +
          '<span class="month-cat-label">' + esc(CAT_LABELS[cat] || cat) + '</span>' +
          '<span class="month-cat-count">' + activeCount + '件</span>' +
          '<span class="month-cat-total">' + prefix + yen(catTotal) + '</span>';

        const detailEl = document.createElement('div');
        detailEl.className =
          'month-cat-detail' + (catItems.length >= 10 ? ' is-scroll' : '');
        detailEl.hidden = !isOpen;

        if (catItems.length > 0) {
          catItems.forEach(function (it) {
            const row = document.createElement('button');
            row.type = 'button';
            row.className =
              'month-item-row cat-' + it.category + (it.status === 'skipped' ? ' is-skipped' : '');
            let badge = '';
            if (it.payment_method) {
              badge += '<span class="mi-badge is-pay">' + esc(it.payment_method) + '</span>';
            }
            if (it.status === 'paid' && it.kind === 'subscription') {
              badge += '<span class="mi-badge is-paid">済</span>';
            } else if (it.status === 'billed') {
              badge += '<span class="mi-badge is-billed">請求済</span>';
            } else if (it.is_variable && !it.is_overridden) {
              badge += '<span class="mi-badge is-var">変動</span>';
            }
            const itPrefix = it.category === 'billing' ? '+' : '';
            row.innerHTML =
              '<span class="mi-date">' + m + '/' + it.day + '</span>' +
              '<span class="mi-name">' + esc(it.name) + '</span>' +
              badge +
              '<span class="mi-amt">' + itPrefix + yen(it.amount) + '</span>';
            row.addEventListener('click', function () {
              openDayDialog(it.date, it);
            });
            detailEl.appendChild(row);
          });

          sumBtn.addEventListener('click', function () {
            const nowOpen = !expandedMonthGroups.has(groupKey);
            if (nowOpen) expandedMonthGroups.add(groupKey);
            else expandedMonthGroups.delete(groupKey);
            groupEl.classList.toggle('is-open', nowOpen);
            detailEl.hidden = !nowOpen;
            sumBtn.setAttribute('aria-expanded', nowOpen ? 'true' : 'false');
            const ch = sumBtn.querySelector('.month-cat-chevron');
            if (ch) ch.textContent = nowOpen ? '▼' : '▶';
          });
        }

        groupEl.appendChild(sumBtn);
        groupEl.appendChild(detailEl);
        listBox.appendChild(groupEl);
      });
      bodyWrap.appendChild(listBox);

      // Monthly Totals Footer
      const foot = document.createElement('div');
      foot.className = 'month-totals-foot';
      foot.innerHTML =
        '<span>月合計 <span class="mf-exp">' + yen(mt.expense_total) + '</span></span>' +
        '<span>請求 <span class="mf-bil">' + yen(mt.billing_total) + '</span></span>';
      bodyWrap.appendChild(foot);
      card.appendChild(bodyWrap);

      annualCalEl.appendChild(card);
    });
    syncToggleMonthsButton();
  }

  // =========================================================================
  // 3. Right Side Panel: 3-Category Subscription List
  // =========================================================================
  function renderSideSubscriptions() {
    if (!subscListEl || !calData) return;
    const allSubs = calData.subscriptions || [];
    const counts = { subsc: 0, living: 0, billing: 0 };
    allSubs.forEach(function (s) {
      if (counts[s.category] != null) counts[s.category] += 1;
    });
    ['subsc', 'living', 'billing'].forEach(function (c) {
      const el = document.getElementById('cnt-' + c);
      if (el) el.textContent = String(counts[c]);
    });
    const descEl = document.getElementById('cat-desc');
    if (descEl) descEl.textContent = CAT_DESC[activeCatTab] || '';

    const filtered = allSubs.filter(function (s) {
      return s.category === activeCatTab;
    });

    subscListEl.replaceChildren();
    if (filtered.length === 0) {
      const li = document.createElement('li');
      li.className = 'muted small';
      li.style.padding = '10px 4px';
      li.textContent = 'まだ登録がありません。「＋ 新規追加」から登録してください。';
      subscListEl.appendChild(li);
      return;
    }

    const curYm = (calData.today || '').slice(0, 7);
    filtered.forEach(function (s) {
      const li = document.createElement('li');
      li.className = 'subsc-card cat-' + s.category + (s.is_active ? '' : ' is-inactive');
      const dayText = Number(s.billing_day) === 0 ? '末日' : s.billing_day + '日';
      const cycText = (CYCLE_LABELS[s.cycle] || s.cycle) + (s.billing_months ? '(' + s.billing_months + '月)' : '');
      const metaParts = [cycText + ' / ' + dayText];
      if (HOLIDAY_RULE_LABELS[s.holiday_rule]) metaParts.push(HOLIDAY_RULE_LABELS[s.holiday_rule]);
      if (s.is_variable) metaParts.push('変動費');
      if (s.customer_name) metaParts.push(s.customer_name);
      else if (s.vendor) metaParts.push(s.vendor);
      if (s.account_name) metaParts.push('口座:' + s.account_name);
      if (!s.is_active) metaParts.push('停止中');

      let billBtnHtml = '';
      if (s.category === 'billing') {
        billBtnHtml =
          '<a href="?a=doc_edit&from_sub=' + s.id + '&ym=' + encodeURIComponent(curYm) + '" class="btn accent-billing xs-btn">請求書</a>';
      }

      const baseAmt = Math.trunc(Number(s.amount || 0));
      const taxRate = Math.max(0, Math.min(100, Math.trunc(Number(s.tax_rate != null ? s.tax_rate : 10))));
      const isExcl = s.tax_mode === 'exclusive';
      const grossAmt = isExcl ? baseAmt + Math.floor(baseAmt * taxRate / 100) : baseAmt;
      const amtHtml = isExcl
        ? '<div class="subsc-card-amt">' + yen(grossAmt) + '</div><div class="muted xs">税抜 ' + yen(baseAmt) + '</div>'
        : '<div class="subsc-card-amt">' + yen(grossAmt) + '</div>';

      li.innerHTML =
        '<div class="subsc-card-info">' +
        '<div class="subsc-card-title">' + esc(s.name) + '</div>' +
        '<div class="subsc-card-meta">' + metaParts.map(function (p) { return '<span>' + esc(p) + '</span>'; }).join('') + '</div>' +
        '</div>' +
        '<div class="subsc-card-right">' +
        amtHtml +
        '<div class="subsc-card-btns">' +
        billBtnHtml +
        '<button type="button" class="btn secondary-btn xs-btn btn-edit-sub">編集</button>' +
        '</div></div>';

      li.querySelector('.btn-edit-sub').addEventListener('click', function () {
        openSubscForm(s);
      });
      subscListEl.appendChild(li);
    });
  }

  function populateAccountSelect(sel, targetDate, selectedId, includeAll) {
    if (!sel) return;
    const accounts = (calData && calData.accounts) || [];
    const curVal = selectedId !== undefined && selectedId !== null ? String(selectedId) : String(sel.value || '');
    sel.replaceChildren();
    const blank = document.createElement('option');
    blank.value = '';
    blank.textContent = '-- 指定なし --';
    sel.appendChild(blank);

    let hasSelected = curVal === '';
    accounts.forEach(function (acc) {
      const start = (acc.balance_start_date || '').trim();
      const idStr = String(acc.id);
      const isEligible = includeAll ? true : (Boolean(start) && (!targetDate || targetDate >= start));
      if (!isEligible && idStr !== curVal) return;

      const opt = document.createElement('option');
      opt.value = idStr;
      const prefix = acc.account_type === 'cash' ? '[現金] ' : (acc.account_type === 'barcode' ? '[バーコード] ' : '[銀行] ');
      let label = prefix + acc.name;
      if (!includeAll && !isEligible) {
        label += '（開始日前）';
      } else if (includeAll && !start) {
        label += '（残高未開始）';
      }
      opt.textContent = label;
      if (idStr === curVal) {
        opt.selected = true;
        hasSelected = true;
      }
      sel.appendChild(opt);
    });
    if (!hasSelected) {
      sel.value = '';
    }
  }

  function syncOneoffAccountLabel(formEl, labelId) {
    if (!formEl) return;
    const lbl = document.getElementById(labelId);
    if (!lbl) return;
    const isBilling = formEl.elements.category && formEl.elements.category.value === 'billing';
    lbl.textContent = isBilling ? '入金先口座（残高連動）' : '決済口座（残高連動）';
  }

  function syncSubscFormVisibility() {
    if (!subscForm) return;
    const cat = subscForm.elements.category.value;
    const cyc = subscForm.elements.cycle.value;
    const wrapMonths = document.getElementById('wrap-billing-months');
    const wrapCust = document.getElementById('wrap-customer-id');
    const lblAcc = document.getElementById('label-subsc-account');
    if (wrapMonths) wrapMonths.hidden = cyc === 'monthly';
    if (wrapCust) wrapCust.hidden = cat !== 'billing';
    if (lblAcc) lblAcc.textContent = cat === 'billing' ? '入金先口座（任意）' : '決済口座（任意）';
  }

  function openSubscForm(sub) {
    if (!subscForm) return;
    subscForm.hidden = false;
    const titleEl = document.getElementById('subsc-form-title');
    const delBtn = document.getElementById('btn-delete-subsc');
    if (sub) {
      if (titleEl) titleEl.textContent = 'サブスクを編集';
      subscForm.elements.id.value = String(sub.id);
      subscForm.elements.category.value = sub.category || 'subsc';
      subscForm.elements.name.value = sub.name || '';
      subscForm.elements.amount.value = String(sub.amount || 0);
      subscForm.elements.tax_mode.value = sub.tax_mode || 'inclusive';
      subscForm.elements.cycle.value = sub.cycle || 'monthly';
      subscForm.elements.billing_day.value = String(sub.billing_day != null ? sub.billing_day : 1);
      subscForm.elements.holiday_rule.value = sub.holiday_rule || 'none';
      subscForm.elements.billing_months.value = sub.billing_months || '';
      subscForm.elements.customer_id.value = sub.customer_id ? String(sub.customer_id) : '';
      subscForm.elements.vendor.value = sub.vendor || '';
      populateAccountSelect(subscForm.elements.account_id, '', sub.account_id ? String(sub.account_id) : '', true);
      subscForm.elements.start_date.value = sub.start_date || '';
      subscForm.elements.end_date.value = sub.end_date || '';
      subscForm.elements.is_variable.checked = Boolean(sub.is_variable);
      subscForm.elements.is_active.checked = sub.is_active !== 0;
      subscForm.elements.memo.value = sub.memo || '';
      if (delBtn) delBtn.hidden = false;
    } else {
      subscForm.reset();
      if (titleEl) titleEl.textContent = (CAT_LABELS[activeCatTab] || 'サブスク') + 'を新規登録';
      subscForm.elements.id.value = '';
      subscForm.elements.category.value = activeCatTab;
      subscForm.elements.tax_mode.value = activeCatTab === 'billing' ? 'exclusive' : 'inclusive';
      subscForm.elements.cycle.value = 'monthly';
      subscForm.elements.billing_day.value = activeCatTab === 'billing' ? '15' : '25';
      subscForm.elements.holiday_rule.value = activeCatTab === 'billing' ? 'prev' : 'none';
      populateAccountSelect(subscForm.elements.account_id, '', '', true);
      subscForm.elements.is_variable.checked = activeCatTab === 'living';
      subscForm.elements.is_active.checked = true;
      if (delBtn) delBtn.hidden = true;
    }
    syncSubscFormVisibility();
    subscForm.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  // =========================================================================
  // 4. Right Side Panel: Shopping & Barcode (with auto-learning Shop & Payment Method)
  // =========================================================================
  function renderMasterPickers() {
    if (!calData) return;
    const shops = calData.shops || [];
    const methods = calData.payment_methods || [];

    const shopDl = document.getElementById('shop-datalist');
    if (shopDl) {
      shopDl.replaceChildren();
      shops.forEach(function (name) {
        const opt = document.createElement('option');
        opt.value = name;
        shopDl.appendChild(opt);
      });
    }
    const pmDl = document.getElementById('paymethod-datalist');
    if (pmDl) {
      pmDl.replaceChildren();
      methods.forEach(function (name) {
        const opt = document.createElement('option');
        opt.value = name;
        pmDl.appendChild(opt);
      });
    }

    function bindChips(targetKey, values, inputEl, kindClass) {
      const box = document.querySelector('[data-chip-target="' + targetKey + '"]');
      if (!box || !inputEl) return;
      box.replaceChildren();
      const cur = (inputEl.value || '').trim();
      values.forEach(function (val) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'quick-chip ' + kindClass + (cur === val ? ' is-active' : '');
        btn.textContent = val;
        btn.addEventListener('click', function () {
          inputEl.value = val;
          syncChipHighlights(box, val);
          if (targetKey === 'day-vendor' || targetKey === 'day-paymethod') {
            updateDayQuickExtraSummary();
          }
        });
        box.appendChild(btn);
      });
    }

    function syncChipHighlights(box, val) {
      if (!box) return;
      box.querySelectorAll('.quick-chip').forEach(function (b) {
        b.classList.toggle('is-active', b.textContent === val);
      });
    }

    if (oneoffForm) {
      bindChips('oneoff-vendor', shops, oneoffForm.elements.vendor, 'is-shop');
      bindChips('oneoff-paymethod', methods, oneoffForm.elements.payment_method, 'is-pay');
    }
    if (dayQuickOneoff) {
      bindChips('day-vendor', shops, dayQuickOneoff.elements.vendor, 'is-shop');
      bindChips('day-paymethod', methods, dayQuickOneoff.elements.payment_method, 'is-pay');
    }
  }

  function renderSideOneoffs() {
    if (!oneoffListEl || !calData) return;
    const list = [];
    (calData.months || []).forEach(function (mObj) {
      (mObj.items || []).forEach(function (it) {
        if (it.kind === 'oneoff') list.push(it);
      });
    });
    list.sort(function (a, b) { return b.date.localeCompare(a.date); });
    const cntEl = document.getElementById('cnt-oneoff');
    if (cntEl) cntEl.textContent = list.length + '件';

    oneoffListEl.replaceChildren();
    if (list.length === 0) {
      const li = document.createElement('li');
      li.className = 'muted small';
      li.style.padding = '8px 4px';
      li.textContent = 'この年度のショッピング・バーコード記録はまだありません。';
      oneoffListEl.appendChild(li);
      return;
    }
    list.forEach(function (it) {
      const li = document.createElement('li');
      li.className = 'subsc-card cat-' + it.category;
      const meta = [it.date, CAT_LABELS[it.category] || it.category];
      if (it.vendor) meta.push(it.vendor);
      if (it.payment_method) meta.push(it.payment_method);
      if (it.account_name) meta.push('口座:' + it.account_name);
      li.innerHTML =
        '<div class="subsc-card-info">' +
        '<div class="subsc-card-title">' + esc(it.name) + '</div>' +
        '<div class="subsc-card-meta">' + meta.map(function (p) { return '<span>' + esc(p) + '</span>'; }).join('') + '</div>' +
        '</div>' +
        '<div class="subsc-card-right">' +
        '<div class="subsc-card-amt">' + yen(it.amount) + '</div>' +
        '<button type="button" class="btn secondary-btn xs-btn btn-edit-oo">編集</button>' +
        '</div>';
      li.querySelector('.btn-edit-oo').addEventListener('click', function () {
        loadOneoffIntoForm(it);
      });
      oneoffListEl.appendChild(li);
    });
  }

  function resetOneoffForm(dateStr) {
    if (!oneoffForm) return;
    oneoffForm.reset();
    oneoffForm.elements.id.value = '';
    const dVal = dateStr || (calData ? calData.today : '');
    oneoffForm.elements.entry_date.value = dVal;
    const defaultShop = (calData && calData.shops && calData.shops[0]) || 'Amazon';
    oneoffForm.elements.vendor.value = defaultShop;
    oneoffForm.elements.payment_method.value = '';
    oneoffForm.elements.category.value = 'oneoff';
    populateAccountSelect(oneoffForm.elements.account_id, dVal, '', false);
    syncOneoffAccountLabel(oneoffForm, 'label-oneoff-account');
    const delBtn = document.getElementById('btn-delete-oneoff');
    if (delBtn) delBtn.hidden = true;
    const toSubRow = document.getElementById('to-subsc-row');
    if (toSubRow) toSubRow.hidden = true;
    const tEl = document.getElementById('oneoff-form-title');
    if (tEl) tEl.textContent = 'ショッピング・バーコード登録';
    renderMasterPickers();
  }

  function loadOneoffIntoForm(it) {
    if (!oneoffForm) return;
    setSideTab('oneoff');
    oneoffForm.elements.id.value = String(it.entry_id || '');
    oneoffForm.elements.entry_date.value = it.date || '';
    oneoffForm.elements.amount.value = String(it.amount || 0);
    oneoffForm.elements.title.value = it.name || '';
    oneoffForm.elements.vendor.value = it.vendor || '';
    oneoffForm.elements.payment_method.value = it.payment_method || '';
    oneoffForm.elements.category.value = it.category || 'oneoff';
    oneoffForm.elements.memo.value = it.memo || '';
    populateAccountSelect(oneoffForm.elements.account_id, it.date || '', it.account_id ? String(it.account_id) : '', false);
    syncOneoffAccountLabel(oneoffForm, 'label-oneoff-account');
    const delBtn = document.getElementById('btn-delete-oneoff');
    if (delBtn) delBtn.hidden = false;
    const toSubRow = document.getElementById('to-subsc-row');
    if (toSubRow) toSubRow.hidden = false;
    const toSubCat = document.getElementById('to-subsc-cat');
    if (toSubCat) toSubCat.value = it.category === 'living' || it.category === 'billing' ? it.category : 'subsc';
    const tEl = document.getElementById('oneoff-form-title');
    if (tEl) tEl.textContent = 'ショッピング・バーコードを編集';
    renderMasterPickers();
  }

  // =========================================================================
  // 5. Right Side Panel: Holidays (TimeCard workflow)
  // =========================================================================
  function renderSideHolidays() {
    if (!holidayListEl || !calData) return;
    const hols = calData.custom_holidays || {};
    const inRange = Object.keys(hols)
      .filter(function (d) { return d >= calData.fy_start && d <= calData.fy_end; })
      .sort();
    const cntEl = document.getElementById('cnt-holiday');
    if (cntEl) cntEl.textContent = inRange.length + '件';

    holidayListEl.replaceChildren();
    if (inRange.length === 0) {
      const li = document.createElement('li');
      li.className = 'muted small';
      li.style.padding = '8px 4px';
      li.textContent = 'この年度の指定休日は未登録です。';
      holidayListEl.appendChild(li);
      return;
    }
    inRange.forEach(function (d) {
      const li = document.createElement('li');
      li.className = 'subsc-card';
      li.innerHTML =
        '<div class="subsc-card-info">' +
        '<div class="subsc-card-title">' + esc(hols[d]) + '</div>' +
        '<div class="subsc-card-meta"><span>' + esc(d) + '</span></div>' +
        '</div>' +
        '<button type="button" class="btn danger-btn xs-btn btn-del-hol">×</button>';
      li.querySelector('.btn-del-hol').addEventListener('click', async function () {
        try {
          await apiPost('api_holiday_save', { day: d, name: '' });
          setStatus(d + ' の休日を解除しました。');
        } catch (err) {
          setStatus(err.message, true);
        }
      });
      holidayListEl.appendChild(li);
    });
  }

  function syncPresetChips() {
    const val = (holidayNameInput ? holidayNameInput.value : '').trim();
    document.querySelectorAll('.preset-chip').forEach(function (btn) {
      btn.classList.toggle('is-active', btn.dataset.preset === val);
    });
  }

  // =========================================================================
  // 6. Calendar Day Click & Day Detail Modal
  // =========================================================================
  async function handleCalendarDayClick(iso) {
    selectedDate = iso;
    document.querySelectorAll('.cal-day.is-selected').forEach(function (el) {
      el.classList.remove('is-selected');
    });
    const clicked = annualCalEl && annualCalEl.querySelector('.cal-day[data-date="' + iso + '"]');
    if (clicked) clicked.classList.add('is-selected');

    // TimeCard-style rapid holiday toggle when Holiday tab is active
    if (activeSideTab === 'holiday') {
      if (holidayDayInput) holidayDayInput.value = iso;
      const existing = (calData.custom_holidays || {})[iso] || '';
      const activeName = (holidayNameInput ? holidayNameInput.value : '').trim();
      try {
        if (existing) {
          await apiPost('api_holiday_save', { day: iso, name: '' });
          setStatus(iso + ' の休日「' + existing + '」を解除しました。');
        } else if (activeName) {
          await apiPost('api_holiday_save', { day: iso, name: activeName });
          setStatus(iso + ' に休日「' + activeName + '」を登録しました。');
        } else {
          setStatus('先に休日名を入力（またはチップ選択）してから日付をクリックしてください。');
          if (holidayNameInput) holidayNameInput.focus();
        }
      } catch (err) {
        setStatus(err.message, true);
      }
      return;
    }

    openDayDialog(iso, null);
  }

  function updateDayQuickExtraSummary() {
    const badge = document.getElementById('day-quick-extra-summary');
    if (!badge || !dayQuickOneoff) return;
    const parts = [];
    const vendor = (dayQuickOneoff.elements.vendor.value || '').trim();
    const pay = (dayQuickOneoff.elements.payment_method.value || '').trim();
    const accSel = dayQuickOneoff.elements.account_id;
    const accText = accSel && accSel.value && accSel.selectedOptions && accSel.selectedOptions[0]
      ? accSel.selectedOptions[0].textContent.trim()
      : '';
    const memo = (dayQuickOneoff.elements.memo.value || '').trim();
    if (vendor) parts.push(vendor);
    if (pay) parts.push(pay);
    if (accText) parts.push(accText);
    if (memo && parts.length < 2) parts.push('メモあり');
    badge.textContent = parts.length ? parts.join(' / ') : '未指定';
  }

  function openDayDialog(iso, focusItem) {
    if (!dayDialog || !calData) return;
    selectedDate = iso;
    const isMobile = window.matchMedia && window.matchMedia('(max-width: 640px)').matches;
    const dt = new Date(iso + 'T00:00:00');
    const dow = DOWS[dt.getDay()];
    const natName = (calData.official_holidays || {})[iso] || '';
    const custName = (calData.custom_holidays || {})[iso] || '';

    document.getElementById('day-dialog-title').textContent = iso + '（' + dow + '）';
    const subParts = [];
    if (natName) subParts.push('国民の祝日：' + natName);
    if (custName) subParts.push('指定休日：' + custName);
    document.getElementById('day-dialog-sub').textContent = subParts.join(' ／ ') || 'この日の予定・支払・請求・ショッピング';

    const quickDetails = document.getElementById('day-quick-details');
    const quickExtra = document.getElementById('day-quick-extra');
    if (quickDetails) quickDetails.open = !(isMobile && focusItem && focusItem.kind === 'subscription');
    if (quickExtra) quickExtra.open = !isMobile;

    if (dayQuickOneoff) {
      dayQuickOneoff.reset();
      dayQuickOneoff.elements.entry_date.value = iso;
      const defaultShop = (calData && calData.shops && calData.shops[0]) || 'Amazon';
      dayQuickOneoff.elements.vendor.value = defaultShop;
      dayQuickOneoff.elements.payment_method.value = '';
      populateAccountSelect(dayQuickOneoff.elements.account_id, iso, '', false);
      syncOneoffAccountLabel(dayQuickOneoff, 'label-day-quick-account');
      const qTitle = document.getElementById('day-quick-title');
      if (qTitle) qTitle.textContent = 'ショッピング・バーコードを追加';
      renderMasterPickers();
      updateDayQuickExtraSummary();
    }
    if (overrideForm) overrideForm.hidden = true;

    const container = document.getElementById('day-dialog-items');
    container.replaceChildren();
    const items = (calData.days_map || {})[iso] || [];

    if (items.length === 0) {
      const p = document.createElement('p');
      p.className = 'muted small';
      p.style.margin = '4px 0';
      p.textContent = 'この日に登録されているサブスク・ショッピングはありません。下のフォームから追加できます。';
      container.appendChild(p);
    } else {
      items.forEach(function (it) {
        const row = document.createElement('div');
        row.className = 'day-detail-row cat-' + it.category;
        const meta = [CAT_LABELS[it.category] || it.category];
        if (it.vendor) meta.push(it.vendor);
        if (it.payment_method) meta.push(it.payment_method);
        if (it.account_name) meta.push('口座:' + it.account_name);
        if (it.customer_name) meta.push(it.customer_name);
        if (it.status) meta.push('状態:' + (STATUS_LABELS[it.status] || it.status));
        if (it.memo) meta.push(it.memo);

        let actionBtns = '';
        if (it.kind === 'subscription') {
          actionBtns += '<button type="button" class="btn secondary-btn xs-btn btn-ov-edit">金額・状態を変更</button>';
          if (it.category === 'billing') {
            if (it.document_id) {
              actionBtns +=
                '<a href="?a=doc_print&id=' + it.document_id + '" class="btn primary-btn xs-btn" target="_blank">請求書印刷</a>' +
                '<a href="?a=doc_edit&id=' + it.document_id + '" class="btn secondary-btn xs-btn">請求書編集</a>';
            } else {
              actionBtns +=
                '<a href="?a=doc_edit&from_sub=' + it.subscription_id + '&ym=' + encodeURIComponent(it.month) + '" class="btn accent-billing xs-btn">請求書を作成</a>';
            }
          }
        } else {
          actionBtns +=
            '<button type="button" class="btn accent-oneoff xs-btn btn-oo-dup">追加登録</button>' +
            '<button type="button" class="btn secondary-btn xs-btn btn-oo-edit">編集</button>' +
            '<button type="button" class="btn danger-btn xs-btn btn-oo-del">削除</button>';
        }

        row.innerHTML =
          '<div class="subsc-card-info">' +
          '<div class="subsc-card-title">' + esc(it.name) + ' <span class="mono">' + yen(it.amount) + '</span></div>' +
          '<div class="subsc-card-meta">' + meta.map(function (m) { return '<span>' + esc(m) + '</span>'; }).join('') + '</div>' +
          '</div>' +
          '<div class="subsc-card-btns">' + actionBtns + '</div>';

        const ovBtn = row.querySelector('.btn-ov-edit');
        if (ovBtn) {
          ovBtn.addEventListener('click', function () {
            openOverrideEditor(it);
          });
        }
        const ooDup = row.querySelector('.btn-oo-dup');
        if (ooDup) {
          ooDup.addEventListener('click', function () {
            if (!dayQuickOneoff) return;
            const copyDate = it.date || iso;
            dayQuickOneoff.elements.entry_date.value = copyDate;
            dayQuickOneoff.elements.category.value = it.category || 'oneoff';
            dayQuickOneoff.elements.title.value = it.name || '';
            dayQuickOneoff.elements.amount.value = String(it.amount != null ? it.amount : '');
            dayQuickOneoff.elements.vendor.value = it.vendor || '';
            dayQuickOneoff.elements.payment_method.value = it.payment_method || '';
            dayQuickOneoff.elements.memo.value = it.memo || '';
            populateAccountSelect(dayQuickOneoff.elements.account_id, copyDate, it.account_id ? String(it.account_id) : '', false);
            syncOneoffAccountLabel(dayQuickOneoff, 'label-day-quick-account');
            renderMasterPickers();
            updateDayQuickExtraSummary();
            const qDetails = document.getElementById('day-quick-details');
            if (qDetails) qDetails.open = true;
            const qTitle = document.getElementById('day-quick-title');
            if (qTitle) {
              qTitle.textContent = '「' + (it.name || '') + '」の内容をコピーしました（日付を確認して追加登録）';
            }
            container.querySelectorAll('.day-detail-row.is-copied').forEach(function (r) {
              r.classList.remove('is-copied');
            });
            row.classList.add('is-copied');
            dayQuickOneoff.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            dayQuickOneoff.elements.entry_date.focus();
          });
        }
        const ooEdit = row.querySelector('.btn-oo-edit');
        if (ooEdit) {
          ooEdit.addEventListener('click', function () {
            dayDialog.close();
            loadOneoffIntoForm(it);
          });
        }
        const ooDel = row.querySelector('.btn-oo-del');
        if (ooDel) {
          ooDel.addEventListener('click', async function () {
            if (!confirm('この単発支出を削除しますか？')) return;
            try {
              await apiPost('api_entry_delete', { id: it.entry_id });
              openDayDialog(iso, null);
            } catch (err) {
              alert(err.message);
            }
          });
        }
        container.appendChild(row);
      });
    }

    if (focusItem && focusItem.kind === 'subscription') {
      openOverrideEditor(focusItem);
    }

    if (!dayDialog.open) {
      dayDialog.showModal();
    }
    const modalBody = document.getElementById('day-dialog-body');
    if (modalBody) modalBody.scrollTop = 0;
  }

  function openOverrideEditor(it) {
    if (!overrideForm) return;
    overrideForm.hidden = false;
    if (window.matchMedia && window.matchMedia('(max-width: 640px)').matches) {
      const qDetails = document.getElementById('day-quick-details');
      if (qDetails) qDetails.open = false;
    }
    document.getElementById('override-form-title').textContent =
      it.month + '「' + it.name + '」の実績金額・ステータス調整';
    overrideForm.elements.subscription_id.value = String(it.subscription_id);
    overrideForm.elements.entry_month.value = it.month;
    overrideForm.elements.entry_date.value = it.date;
    overrideForm.elements.amount.value = String(it.amount);
    overrideForm.elements.status.value = it.status || 'planned';
    overrideForm.elements.memo.value = it.memo || '';
    const ovLbl = document.getElementById('label-override-account');
    if (ovLbl) ovLbl.textContent = it.category === 'billing' ? '入金先口座' : '決済口座';
    populateAccountSelect(overrideForm.elements.account_id, it.date, it.account_id ? String(it.account_id) : '', false);
    overrideForm.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    overrideForm.elements.amount.focus();
    overrideForm.elements.amount.select();
  }

  function setSideTab(tabName) {
    activeSideTab = tabName;
    document.querySelectorAll('.side-tab').forEach(function (b) {
      b.classList.toggle('is-active', b.dataset.sideTab === tabName);
    });
    ['subsc', 'oneoff', 'holiday'].forEach(function (name) {
      const pane = document.getElementById('side-pane-' + name);
      if (pane) pane.hidden = name !== tabName;
    });
  }

  function renderAll() {
    renderAnnualSummary();
    renderAnnualCalendar();
    renderSideSubscriptions();
    renderSideOneoffs();
    renderSideHolidays();
    renderMasterPickers();
  }

  // =========================================================================
  // 7. Wire Events
  // =========================================================================
  document.getElementById('btn-prev-fy').addEventListener('click', function () {
    loadFiscalYear((calData.fiscal_year || 2026) - 1);
  });
  document.getElementById('btn-next-fy').addEventListener('click', function () {
    loadFiscalYear((calData.fiscal_year || 2026) + 1);
  });
  document.getElementById('btn-jump-today').addEventListener('click', function () {
    const todayYear = Number((calData.today || '2026').slice(0, 4));
    const todayMonth = Number((calData.today || '2026-01').slice(5, 7));
    const todayYm = (calData.today || '').slice(0, 7);
    const sm = calData.fiscal_start_month || 1;
    const targetFy = todayMonth >= sm ? todayYear : todayYear - 1;
    if (targetFy !== calData.fiscal_year) {
      loadFiscalYear(targetFy);
    } else {
      collapsedMonths.delete(todayYm);
      renderAnnualCalendar();
      const cur = annualCalEl.querySelector('.cal-month.is-current-month');
      if (cur) cur.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  });
  const toggleMonthsBtn = document.getElementById('btn-toggle-months');
  if (toggleMonthsBtn) {
    toggleMonthsBtn.addEventListener('click', function () {
      if (!calData) return;
      if (collapsedMonths.size === 0) {
        (calData.months || []).forEach(function (mObj) {
          collapsedMonths.add(mObj.ym);
        });
      } else {
        collapsedMonths.clear();
      }
      renderAnnualCalendar();
    });
  }
  document.getElementById('btn-save-fiscal').addEventListener('click', async function () {
    try {
      await apiPost('api_fiscal_save', { fiscal_start_month: fiscalMonthSelect.value });
      setStatus('年度開始月を保存しました。');
    } catch (err) {
      setStatus(err.message, true);
    }
  });
  document.getElementById('btn-open-oneoff').addEventListener('click', function () {
    setSideTab('oneoff');
    resetOneoffForm(calData.today);
    if (oneoffForm) {
      oneoffForm.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      oneoffForm.elements.title.focus();
    }
  });

  document.querySelectorAll('.filter-chip').forEach(function (btn) {
    btn.addEventListener('click', function () {
      activeFilter = btn.dataset.filter || 'all';
      document.querySelectorAll('.filter-chip').forEach(function (b) {
        b.classList.toggle('is-active', b === btn);
      });
      renderAnnualCalendar();
    });
  });

  document.querySelectorAll('.side-tab').forEach(function (btn) {
    btn.addEventListener('click', function () {
      setSideTab(btn.dataset.sideTab);
    });
  });

  document.querySelectorAll('.cat-tab').forEach(function (btn) {
    btn.addEventListener('click', function () {
      activeCatTab = btn.dataset.catTab;
      document.querySelectorAll('.cat-tab').forEach(function (b) {
        b.classList.toggle('is-active', b === btn);
      });
      renderSideSubscriptions();
    });
  });

  document.getElementById('btn-new-subsc').addEventListener('click', function () {
    openSubscForm(null);
  });
  document.getElementById('btn-cancel-subsc').addEventListener('click', function () {
    subscForm.hidden = true;
  });

  if (subscForm) {
    subscForm.elements.category.addEventListener('change', syncSubscFormVisibility);
    subscForm.elements.cycle.addEventListener('change', syncSubscFormVisibility);
    subscForm.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      try {
        const fd = new FormData(subscForm);
        const payload = {};
        fd.forEach(function (v, k) { payload[k] = v; });
        payload.is_variable = subscForm.elements.is_variable.checked ? '1' : '0';
        payload.is_active = subscForm.elements.is_active.checked ? '1' : '0';
        await apiPost('api_subsc_save', payload);
        activeCatTab = payload.category || activeCatTab;
        document.querySelectorAll('.cat-tab').forEach(function (b) {
          b.classList.toggle('is-active', b.dataset.catTab === activeCatTab);
        });
        renderSideSubscriptions();
        subscForm.hidden = true;
        setStatus('「' + payload.name + '」を保存しました。');
      } catch (err) {
        setStatus(err.message, true);
      }
    });
    document.getElementById('btn-delete-subsc').addEventListener('click', async function () {
      const sid = subscForm.elements.id.value;
      if (!sid || !confirm('このサブスクと月別実績を削除しますか？')) return;
      try {
        await apiPost('api_subsc_delete', { id: sid });
        subscForm.hidden = true;
        setStatus('削除しました。');
      } catch (err) {
        setStatus(err.message, true);
      }
    });
  }

  if (oneoffForm) {
    resetOneoffForm(calData.today);
    oneoffForm.elements.entry_date.addEventListener('change', function () {
      populateAccountSelect(oneoffForm.elements.account_id, oneoffForm.elements.entry_date.value, undefined, false);
    });
    oneoffForm.elements.category.addEventListener('change', function () {
      syncOneoffAccountLabel(oneoffForm, 'label-oneoff-account');
    });
    document.getElementById('btn-reset-oneoff').addEventListener('click', function () {
      resetOneoffForm(calData.today);
    });
    oneoffForm.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      try {
        const fd = new FormData(oneoffForm);
        const payload = {};
        fd.forEach(function (v, k) { payload[k] = v; });
        await apiPost('api_oneoff_save', payload);
        resetOneoffForm(payload.entry_date);
        setStatus('「' + payload.title + '」を登録しました。');
      } catch (err) {
        setStatus(err.message, true);
      }
    });
    document.getElementById('btn-to-subsc').addEventListener('click', async function () {
      const eid = oneoffForm.elements.id.value;
      const title = oneoffForm.elements.title.value;
      const cat = document.getElementById('to-subsc-cat').value;
      if (!eid) return;
      if (!confirm('「' + title + '」と同じ品名の明細をすべて、毎月のサブスクに変換しますか？')) return;
      try {
        const data = await apiPost('api_oneoff_to_subsc', { id: eid, category: cat });
        const r = data.result;
        resetOneoffForm(calData.today);
        setStatus(
          '「' + r.name + '」をサブスク（毎月' + r.billing_day + '日・' + yen(r.amount) + '）に変換し、' +
          r.months + 'か月分の明細を紐づけました。' + (r.end_date ? '（' + r.end_date + ' で終了扱い）' : '')
        );
      } catch (err) {
        setStatus(err.message, true);
      }
    });
    document.getElementById('btn-delete-oneoff').addEventListener('click', async function () {
      const eid = oneoffForm.elements.id.value;
      if (!eid || !confirm('この単発発注を削除しますか？')) return;
      try {
        await apiPost('api_entry_delete', { id: eid });
        resetOneoffForm(calData.today);
        setStatus('削除しました。');
      } catch (err) {
        setStatus(err.message, true);
      }
    });
  }

  // Holiday controls
  document.querySelectorAll('.preset-chip').forEach(function (btn) {
    btn.addEventListener('click', function () {
      if (!holidayNameInput) return;
      holidayNameInput.value = holidayNameInput.value === btn.dataset.preset ? '' : btn.dataset.preset;
      syncPresetChips();
    });
  });
  if (holidayNameInput) {
    holidayNameInput.addEventListener('input', syncPresetChips);
  }
  if (holidayForm) {
    holidayForm.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      const day = holidayDayInput.value;
      const name = holidayNameInput.value.trim();
      if (!day || !name) {
        setStatus('日付と休日名を入力してください。', true);
        return;
      }
      try {
        await apiPost('api_holiday_save', { day: day, name: name });
        setStatus(day + ' に休日「' + name + '」を登録しました。');
      } catch (err) {
        setStatus(err.message, true);
      }
    });
    document.getElementById('btn-delete-holiday').addEventListener('click', async function () {
      const day = holidayDayInput.value;
      if (!day) return;
      try {
        await apiPost('api_holiday_save', { day: day, name: '' });
        setStatus(day + ' の休日を解除しました。');
      } catch (err) {
        setStatus(err.message, true);
      }
    });
    document.getElementById('btn-clear-holidays').addEventListener('click', async function () {
      if (!confirm(calData.fiscal_year + '年度の指定休日をすべて解除しますか？')) return;
      try {
        await apiPost('api_holiday_clear', { start: calData.fy_start, end: calData.fy_end });
        setStatus('年度内の指定休日をクリアしました。');
      } catch (err) {
        setStatus(err.message, true);
      }
    });
  }

  // Day dialog events
  if (dayDialog) {
    document.getElementById('btn-close-day-dialog').addEventListener('click', function () {
      dayDialog.close();
    });
    dayDialog.addEventListener('click', function (ev) {
      if (ev.target === dayDialog) dayDialog.close();
    });
  }
  if (overrideForm) {
    overrideForm.elements.entry_date.addEventListener('change', function () {
      populateAccountSelect(overrideForm.elements.account_id, overrideForm.elements.entry_date.value, undefined, false);
    });
    document.getElementById('btn-cancel-override').addEventListener('click', function () {
      overrideForm.hidden = true;
    });
    overrideForm.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      try {
        const fd = new FormData(overrideForm);
        const payload = {};
        fd.forEach(function (v, k) { payload[k] = v; });
        await apiPost('api_entry_override', payload);
        overrideForm.hidden = true;
        openDayDialog(payload.entry_date, null);
        setStatus('月別実績を保存しました。');
      } catch (err) {
        alert(err.message);
      }
    });
  }
  if (dayQuickOneoff) {
    dayQuickOneoff.elements.entry_date.addEventListener('change', function () {
      populateAccountSelect(dayQuickOneoff.elements.account_id, dayQuickOneoff.elements.entry_date.value, undefined, false);
      updateDayQuickExtraSummary();
    });
    dayQuickOneoff.elements.category.addEventListener('change', function () {
      syncOneoffAccountLabel(dayQuickOneoff, 'label-day-quick-account');
    });
    ['vendor', 'payment_method', 'memo'].forEach(function (fieldName) {
      if (dayQuickOneoff.elements[fieldName]) {
        dayQuickOneoff.elements[fieldName].addEventListener('input', updateDayQuickExtraSummary);
      }
    });
    if (dayQuickOneoff.elements.account_id) {
      dayQuickOneoff.elements.account_id.addEventListener('change', updateDayQuickExtraSummary);
    }
    const dayQuickExtraEl = document.getElementById('day-quick-extra');
    if (dayQuickExtraEl) {
      dayQuickExtraEl.addEventListener('toggle', function () {
        if (dayQuickExtraEl.open) {
          dayQuickExtraEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
      });
    }
    dayQuickOneoff.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      try {
        const fd = new FormData(dayQuickOneoff);
        const payload = {};
        fd.forEach(function (v, k) { payload[k] = v; });
        await apiPost('api_oneoff_save', payload);
        openDayDialog(payload.entry_date, null);
        setStatus(payload.entry_date + ' に「' + payload.title + '」を追加しました。');
      } catch (err) {
        alert(err.message);
      }
    });
  }

  renderAll();
})();
