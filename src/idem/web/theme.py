"""Design tokens and global CSS. Dark by default; light via the theme toggle.

System fonts only (no remote or bundled web fonts). Quasar adds ``body--dark``
when dark mode is active; tokens switch on that class.
"""

from __future__ import annotations

from nicegui import ui

CSS = """
:root {
  --idem-bg: #f5f6f8; --idem-surface: #ffffff; --idem-surface-2: #eef1f5; --idem-border: #dde2ea;
  --idem-text: #111827; --idem-muted: #5b6475; --idem-accent: #2f55d4; --idem-accent-soft: #e5ebfc;
  --idem-accent-text: #2447b8; --idem-bar: #4f74e3; --idem-track: #e3e7ee;
  --idem-ok: #15803d; --idem-warn: #b45309; --idem-err: #b91c1c; --idem-planned: #6b7280;
  --idem-ins-bg: #dcfce7; --idem-del-bg: #fee2e2;
}
.body--dark {
  --idem-bg: #131823; --idem-surface: #1c2130; --idem-surface-2: #222838; --idem-border: #2b3245;
  --idem-text: #e6e9ef; --idem-muted: #8b93a7; --idem-accent: #2f55d4; --idem-accent-soft: #1f2a4a;
  --idem-accent-text: #8fb3ff; --idem-bar: #6f93f2; --idem-track: #2b3245;
  --idem-ok: #4ade80; --idem-warn: #fbbf24; --idem-err: #f87171; --idem-planned: #8b93a7;
  --idem-ins-bg: #14532d; --idem-del-bg: #7f1d1d;
}
body, .q-layout, .q-page-container { background: var(--idem-bg) !important; color: var(--idem-text);
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
.q-header { background: var(--idem-bg) !important; color: var(--idem-text) !important;
  border-bottom: 1px solid var(--idem-border); box-shadow: none !important; }
.q-drawer { background: var(--idem-bg) !important; border-right: 1px solid var(--idem-border); }
.idem-mono, code, pre, .idem-mono .q-field__native, .idem-mono textarea { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important; }
.idem-wordmark { font-size: 1.6rem; font-weight: 700; letter-spacing: -0.02em; color: var(--idem-text); }
.idem-lab { font-size: 1.05rem; color: var(--idem-muted); letter-spacing: 0.04em; }
.idem-muted { color: var(--idem-muted) !important; }
.idem-group { font-size: 0.72rem; letter-spacing: 0.09em; color: var(--idem-muted); text-transform: uppercase;
  margin: 14px 0 4px 10px; }
.idem-nav { display: flex; align-items: center; justify-content: space-between; width: 100%;
  padding: 6px 10px; border-radius: 8px; color: var(--idem-text); text-decoration: none; font-size: 0.95rem; }
.idem-nav:hover { background: var(--idem-surface-2); }
.idem-nav.active { background: var(--idem-accent-soft); color: var(--idem-accent-text); font-weight: 500; }
.idem-nav.planned { color: var(--idem-muted); }
.idem-nav:focus-visible, .q-btn:focus-visible, a:focus-visible { outline: 2px solid var(--idem-accent-text); outline-offset: 2px; }
.idem-tag { font-size: 0.65rem; padding: 1px 6px; border-radius: 999px; border: 1px solid var(--idem-border);
  color: var(--idem-muted); text-transform: uppercase; letter-spacing: 0.05em; }
.idem-content { width: 100%; max-width: 1180px; margin: 0 auto; padding: 20px 24px 48px; gap: 14px; }
.idem-title { font-size: 1.45rem; font-weight: 600; margin: 0; }
.idem-purpose { color: var(--idem-muted); margin-top: -6px; }
.idem-panel { background: var(--idem-surface); border: 1px solid var(--idem-border); border-radius: 12px; padding: 16px; width: 100%; }
.idem-panel-label { font-size: 0.72rem; letter-spacing: 0.08em; color: var(--idem-muted); text-transform: uppercase; }
.idem-section { font-size: 1.05rem; font-weight: 600; margin-top: 6px; }
.idem-badge { font-size: 0.75rem; padding: 2px 8px; border-radius: 999px; font-weight: 600; border: 1px solid currentColor; }
.idem-ok { color: var(--idem-ok); } .idem-warn { color: var(--idem-warn); } .idem-err { color: var(--idem-err); }
.idem-planned-c { color: var(--idem-planned); }
.idem-dot { width: 10px; height: 10px; border-radius: 50%; background: var(--idem-ok); display: inline-block; }
.idem-notice { border-left: 3px solid var(--idem-warn); background: var(--idem-surface); padding: 10px 14px; border-radius: 6px; width: 100%; }
.idem-notice.info { border-left-color: var(--idem-accent-text); }
.idem-notice.err { border-left-color: var(--idem-err); }
.idem-diff { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; white-space: pre-wrap; word-break: break-all; }
.idem-diff ins { background: var(--idem-ins-bg); text-decoration: none; }
.idem-diff del { background: var(--idem-del-bg); }
.idem-bar-track { height: 10px; background: var(--idem-track); border-radius: 999px; width: 100%; overflow: hidden; }
.idem-bar-fill { height: 10px; background: var(--idem-bar); border-radius: 999px; }
.q-table__container, .q-table { background: var(--idem-surface) !important; color: var(--idem-text) !important; }
.q-table th { color: var(--idem-muted) !important; font-weight: 600; }
.q-field__native, .q-field__label, .q-select__dropdown-icon { color: var(--idem-text) !important; }
.q-tab { text-transform: none; }
.nicegui-code { border-radius: 8px; }
.q-header .q-btn { color: var(--idem-text) !important; }
.idem-nav .q-field__label { font-family: inherit; }
.idem-doc { line-height: 1.6; }
.idem-doc h1 { font-size: 1.5rem; font-weight: 600; margin: 0 0 12px; }
.idem-doc h2 { font-size: 1.2rem; font-weight: 600; margin: 22px 0 8px; border-bottom: 1px solid var(--idem-border); padding-bottom: 4px; }
.idem-doc h3 { font-size: 1.02rem; font-weight: 600; margin: 16px 0 6px; }
.idem-doc table { border-collapse: collapse; margin: 8px 0; display: block; overflow-x: auto; }
.idem-doc th, .idem-doc td { border: 1px solid var(--idem-border); padding: 4px 8px; text-align: left; vertical-align: top; }
.idem-doc th { background: var(--idem-surface-2); }
.idem-doc code { background: var(--idem-surface-2); padding: 1px 4px; border-radius: 4px; font-size: 0.88em; }
.idem-doc pre { background: var(--idem-surface-2); padding: 10px 12px; border-radius: 8px; overflow-x: auto; }
.idem-doc pre code { background: none; padding: 0; }
.idem-doc a { color: var(--idem-accent-text); }
.idem-doc ul, .idem-doc ol { padding-left: 1.4em; margin: 6px 0; }
.idem-doc blockquote { border-left: 3px solid var(--idem-border); padding-left: 10px; color: var(--idem-muted); }
@media (max-width: 760px) { .idem-content { padding: 14px 16px 40px; } .idem-stack-sm { flex-direction: column !important; } }
"""


def apply() -> None:
    ui.add_css(CSS)
    ui.colors(
        primary="#2f55d4",
        secondary="#14b8a6",
        accent="#8fb3ff",
        positive="#16a34a",
        negative="#dc2626",
        warning="#d97706",
        info="#2f55d4",
    )
