"""Shared HTML shell with embedded CSS and JS (dark theme, PyInstaller-safe)."""

from ochawan.db import resource_root
from ochawan.http_utils import esc
from ochawan.version import APP_COPYRIGHT, APP_NAME, APP_NAME_EN, APP_VERSION


def _read_asset(name):
    p = resource_root() / "assets" / name
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8")


_STATUS_WATCH_JS = """
(function(){
  if (!document.querySelector('.app-nav')) return;
  let stopped = false;
  async function checkStatus(){
    if (stopped) return;
    try {
      const res = await fetch('?a=status', { cache: 'no-store' });
      if (!res.ok) return;
      const data = await res.json();
      if (!data.running) {
        stopped = true;
        document.body.insertAdjacentHTML('beforeend',
          '<div style="position:fixed;inset:0;z-index:9999;background:rgba(9,16,22,.88);display:flex;align-items:center;justify-content:center;padding:20px;">' +
          '<div style="background:#1c2933;border:1px solid #4d6b80;border-radius:12px;padding:24px 28px;max-width:420px;text-align:center;color:#f1f5f9;">' +
          '<h2 style="margin:0 0 10px;font-size:18px;">お茶碗勘定を終了しました</h2>' +
          '<p style="margin:0;color:#a9bcc9;font-size:13.5px;line-height:1.6;">ローカルサーバーが停止しました。このブラウザタブは閉じて問題ありません。</p>' +
          '</div></div>');
      } else if (!data.logged_in) {
        stopped = true;
        location.href = '/';
      }
    } catch (e) {
      // Server stopped or unreachable
    }
  }
  window.addEventListener('focus', checkStatus);
  setInterval(checkStatus, 8000);
})();
"""


def layout(title, body, active_nav="calendar", show_nav=True, extra_script="", body_class=""):
    css = _read_asset("style.css")
    nav_html = ""
    if show_nav:
        links = [
            ("calendar", "/", "年間カレンダー"),
            ("accounts", "?a=accounts", "口座設定"),
            ("import", "?a=import", "CSV取込"),
            ("documents", "?a=documents", "請求・見積"),
            ("customers", "?a=customers", "取引先・設定"),
            ("logout", "?a=logout", "ログアウト"),
        ]
        items = []
        for key, href, label in links:
            cls = "nav-link is-active" if key == active_nav else "nav-link"
            items.append('<a href="' + href + '" class="' + cls + '">' + esc(label) + "</a>")
        nav_html = '<nav class="app-nav" aria-label="メインメニュー">' + "".join(items) + "</nav>"

    scripts = []
    if extra_script:
        scripts.append("<script>" + extra_script + "</script>")
    if show_nav:
        scripts.append("<script>" + _STATUS_WATCH_JS + "</script>")
    script_tag = "".join(scripts)

    b_cls = ' class="' + esc(body_class) + '"' if body_class else ""

    return (
        '<!doctype html><html lang="ja"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>" + esc(title) + " - " + esc(APP_NAME) + " (" + esc(APP_NAME_EN) + ")</title>"
        '<link rel="icon" type="image/x-icon" href="favicon.ico">'
        '<link rel="icon" type="image/png" href="images/ochawan.png">'
        '<link rel="apple-touch-icon" href="images/ochawan.png">'
        "<style>" + css + "</style>"
        "</head><body" + b_cls + ">"
        '<header class="app-header no-print">'
        '<div class="header-brand">'
        '<a href="/" class="brand-link">'
        '<img src="images/ochawan.png" alt="' + esc(APP_NAME) + '" class="brand-icon" width="32" height="32">'
        '<span class="brand-titles">'
        '<span class="brand-text">' + esc(APP_NAME) + "</span>"
        '<span class="brand-sub">' + esc(APP_NAME_EN) + "</span>"
        "</span>"
        '<small class="brand-ver">v' + esc(APP_VERSION) + "</small>"
        "</a></div>"
        + nav_html
        + "</header>"
        '<main class="app-main">'
        + body
        + "</main>"
        '<footer class="no-print" style="text-align:center;padding:8px 12px 18px;font-size:11.5px;color:#7c97a8;">'
        + esc(APP_NAME) + " (" + esc(APP_NAME_EN) + ") v" + esc(APP_VERSION) + " &nbsp;|&nbsp; " + esc(APP_COPYRIGHT)
        + "</footer>"
        + script_tag
        + "</body></html>"
    )
