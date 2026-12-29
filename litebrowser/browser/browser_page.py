# Mei - Custom QWebEnginePage for permissions (notifications, geolocation)
import json
import os

from PyQt5.QtCore import QUrl, pyqtSignal
from PyQt5.QtWebEngineWidgets import QWebEnginePage
from PyQt5.QtWidgets import QMessageBox

# QWebEngineScript lives in QtWebEngineWidgets under PyQt5 (Qt 5.x layout) but moved
# to QtWebEngineCore under PyQt6 / Qt 6. Try both so the file works in either runtime
# (our qt_compat shim also re-exports it on QtWebEngineWidgets when PyQt6 is active).
try:
    from PyQt5.QtWebEngineWidgets import QWebEngineScript  # PyQt5 / shim
except ImportError:  # pragma: no cover - PyQt6 without shim
    from PyQt5.QtWebEngineCore import QWebEngineScript

from litebrowser.core import prefs
from litebrowser.core.log import get_logger

_log = get_logger("browser_page")

# The global Chrome-spoofing DocumentCreation script that used to live here
# was removed: it rewrote navigator.webdriver / plugins / WebGL / userAgentData
# on every page and in every subframe. See litebrowser/browser/engine_identity.py
# and docs/audit/MEI_BROWSER_COMPATIBILITY_MATRIX.md. Never re-add a script that
# fabricates a browser fingerprint; the engine reports the truth now.
LEGACY_CHROME_SHIM_REMOVED = True


_CHROME_COMPAT_SCRIPT_NAME = "litebrowser_chrome_compat"
_FORCED_DARK_SCRIPT_NAME = "litebrowser_forced_dark"
_TEXT_HIGHLIGHT_SCRIPT_NAME = "litebrowser_text_highlight"


# Neutral fallback colours for forced-dark pages, used when no palette is
# available (no profile yet or a palette lookup failed).
_DARK_NEUTRAL_TOKENS = {
    "bg": "#141414",
    "text": "#e6e6e6",
    "link": "#8ec4ff",
    "field_bg": "#1e1e1e",
    "field_text": "#ececec",
    "border": "#444444",
}


def _safe_hex(value, fallback: str) -> str:
    text = str(value or "").strip()
    if len(text) == 7 and text.startswith("#") and all(ch in "0123456789abcdefABCDEF" for ch in text[1:]):
        return text
    return fallback


def forced_dark_tokens(base_dir=None) -> dict:
    """Resolve the forced-dark page colours from the shell's night palette.

    The page surface follows the same art direction as the chrome (current
    theme's night sibling, or ``minimal-night`` when the theme is light-only),
    so forced-dark pages and the window frame never disagree. Falls back to the
    neutral dark palette when prefs/theme data are unavailable.
    """
    fallback = dict(_DARK_NEUTRAL_TOKENS)
    try:
        from litebrowser.core import theme_data

        mode = prefs.resolved_auto_theme(base_dir) if base_dir else theme_data.DEFAULT_THEME
        accent = prefs.get_accent(base_dir) if base_dir else None
        dark_mode = theme_data.theme_variant(mode, dark=True)
        if not theme_data.is_night_theme(dark_mode):
            dark_mode = "minimal-night"
        pal = theme_data._palette(dark_mode, accent)
        return {
            "bg": _safe_hex(pal.get("MAIN_BG"), fallback["bg"]),
            "text": _safe_hex(pal.get("TEXT"), fallback["text"]),
            "link": _safe_hex(pal.get("ACCENT_HOVER") or pal.get("ACCENT"), fallback["link"]),
            "field_bg": _safe_hex(pal.get("CARD_BG"), fallback["field_bg"]),
            "field_text": _safe_hex(pal.get("TEXT"), fallback["field_text"]),
            "border": _safe_hex(pal.get("BORDER_SOFT") or pal.get("INPUT_BORDER"), fallback["border"]),
        }
    except Exception:
        return fallback


def build_forced_dark_js(enabled: bool = True, tokens: dict | None = None) -> str:
    """Return JS that injects a durable dark-mode `<style>` or removes the one before.

    When enabled, light background/foreground is recast to the shell's night
    palette (or a neutral dark fallback) so non-dark sites read comfortably at
    night. Images/video are left untouched to avoid color-inverting photos.
    Skips sites that already ask for dark (media-query) or that ship their own
    dark theme / security challenge, and removes the legacy `lite-dark-mode`
    tag older builds injected.
    """
    if not enabled:
        return (
            "var el = document.getElementById('lite-forced-dark');"
            " if (el) el.parentNode && el.parentNode.removeChild(el);"
            " var old = document.getElementById('lite-dark-mode');"
            " if (old) old.parentNode && old.parentNode.removeChild(old);"
        )
    base = _DARK_NEUTRAL_TOKENS
    colors = {key: _safe_hex((tokens or {}).get(key), base[key]) for key in base}
    css = (
        "html { color-scheme: dark; }"
        "html, body { background: %(bg)s !important; color: %(text)s !important; }"
        "body * { background-color: transparent !important; }"
        "a, a:link, a:visited { color: %(link)s !important; }"
        "input, textarea, select, button { background: %(field_bg)s !important;"
        " color: %(field_text)s !important; border-color: %(border)s !important; }"
    ) % colors
    return r"""
    (function() {
        try {
            var host = (location.hostname || '').toLowerCase();
            var path = (location.pathname || '').toLowerCase();
            function hostIs(domain) {
                return host === domain || host.slice(-(domain.length + 1)) === '.' + domain;
            }
            function hostFamily(name) {
                return host === name || host.slice(-(name.length + 1)) === '.' + name ||
                    new RegExp('(^|\\.)' + name + '\\.[a-z0-9-]+(\\.[a-z0-9-]+)*$').test(host);
            }
            function removeLegacy() {
                var old = document.getElementById('lite-dark-mode');
                if (old && old.parentNode) old.parentNode.removeChild(old);
            }
            // Only the actual host and path are relevant. Query strings and
            // fragments containing "captcha" or "challenge" are ordinary page
            // content and must not disable forced dark mode.
            var skipHost = (
                hostIs('claude.ai') ||
                hostIs('chatgpt.com') ||
                hostIs('copilot.microsoft.com') ||
                hostIs('gemini.google.com') ||
                hostIs('perplexity.ai') ||
                hostFamily('google') ||
                hostFamily('youtube') ||
                hostFamily('bing')
            );
            var challengePath = (
                path.indexOf('/cdn-cgi/challenge-platform') >= 0 ||
                /(^|\/)(captcha|challenges?)(\/|$)/.test(path) ||
                /(^|\/)security(?:[-_ ]|%20)?verification(\/|$)/.test(path)
            );
            if (skipHost || challengePath ||
                (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
                removeLegacy();
                var stale = document.getElementById('lite-forced-dark');
                if (stale && stale.parentNode) stale.parentNode.removeChild(stale);
                return; // Site renders its own dark theme; leave it alone.
            }
            removeLegacy();
            var css = __CSS__;
            var style = document.getElementById('lite-forced-dark');
            if (style) {
                if (style.textContent !== css) style.textContent = css;
                return;
            }
            style = document.createElement('style');
            style.id = 'lite-forced-dark';
            style.type = 'text/css';
            style.textContent = css;
            (document.head || document.documentElement).appendChild(style);
        } catch (e) {}
    })();
    """.replace("__CSS__", json.dumps(css))


def _script_source(script) -> str:
    getter = getattr(script, "sourceCode", None)
    if not callable(getter):
        return ""
    try:
        return str(getter() or "")
    except Exception:
        return ""


def ensure_forced_dark_script(profile, enabled: bool, base_dir=None) -> None:
    """Install, refresh or remove a per-profile DocumentReady dark-mode script.

    Using a profile-scoped script (rather than run-on-load JavaScript) applies
    the override from the first layout pass. The source is re-generated when the
    resolved theme changes, so an existing script from an older theme (or an
    older build with the old hard-coded colours) is replaced rather than kept.
    """
    try:
        scripts = profile.scripts()
    except Exception:
        return
    if base_dir:
        # Guard was inverted in v6.4 (called prefs with the falsy base_dir and
        # read/wrote the wrong profile's prefs).
        try:
            from litebrowser.core import prefs
            # effective_force_dark_web, not the raw flag: pages follow the shell's
            # light/dark mode until the user sets the flag explicitly.
            enabled = prefs.effective_force_dark_web(base_dir) if enabled is None else enabled
        except Exception as exc:
            _log.debug("forced-dark pref unreadable; using the caller's value: %s", exc)
    existing = None
    if hasattr(scripts, "findScript"):
        try:
            existing = scripts.findScript(_FORCED_DARK_SCRIPT_NAME)
        except Exception:
            existing = None
    if existing is None or (hasattr(existing, "isNull") and existing.isNull()):
        try:
            for s in scripts.toList():
                if s.name() == _FORCED_DARK_SCRIPT_NAME:
                    existing = s
                    break
        except Exception as exc:
            _log.debug("could not scan profile scripts for %s: %s", _FORCED_DARK_SCRIPT_NAME, exc)
    if not enabled:
        if existing is not None and not (hasattr(existing, "isNull") and existing.isNull()):
            try:
                scripts.remove(existing)
            except Exception as exc:
                _log.warning("could not remove the forced-dark script: %s", exc)
        return
    source = build_forced_dark_js(True, forced_dark_tokens(base_dir))
    if existing is not None and not (hasattr(existing, "isNull") and existing.isNull()):
        if _script_source(existing) == source:
            return
        try:
            scripts.remove(existing)
        except Exception as exc:
            _log.warning("could not replace the forced-dark script: %s", exc)
            return
    script = QWebEngineScript()
    script.setName(_FORCED_DARK_SCRIPT_NAME)
    script.setSourceCode(source)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(False)
    scripts.insert(script)


_WEBGL_DISABLE_SCRIPT_NAME = "litebrowser_webgl_disable"


def build_webgl_disable_js(enabled: bool = True) -> str:
    """Return JS that neuters WebGL so heavy 3D/shader pages fall back.

    ``QWebEngineSettings.WebGLEnabled`` is only read when a renderer is created,
    so toggling it at runtime has no visible effect on live pages. This
    profile-level script kills the WebGL entry points from the page's point of
    view, which takes effect immediately on reload (and on every new page).
    """
    if not enabled:
        return "window.__mei_webgl_disabled = false;"
    return r"""
    (function() {
        'use strict';
        try {
            if (window.__mei_webgl_disabled) return;
            window.__mei_webgl_disabled = true;
            function undef(name) {
                try {
                    Object.defineProperty(window, name, {
                        value: undefined, configurable: true, writable: true
                    });
                } catch (e) {
                    try { window[name] = undefined; } catch (e2) {}
                }
            }
            undef('WebGLRenderingContext');
            undef('WebGL2RenderingContext');
            var proto = HTMLCanvasElement && HTMLCanvasElement.prototype;
            if (proto && proto.getContext) {
                var orig = proto.getContext;
                proto.getContext = function(type) {
                    var t = String(type || '').toLowerCase();
                    if (t === 'webgl' || t === 'webgl2' || t === 'experimental-webgl') {
                        return null;
                    }
                    return orig.apply(this, arguments);
                };
            }
        } catch (e) {}
    })();
    """


def ensure_webgl_disable_script(profile, enabled: bool) -> None:
    """Install or remove the per-profile WebGL-disable script."""
    try:
        scripts = profile.scripts()
    except Exception:
        return
    existing = None
    if hasattr(scripts, "findScript"):
        try:
            existing = scripts.findScript(_WEBGL_DISABLE_SCRIPT_NAME)
        except Exception:
            existing = None
    if existing is None or (hasattr(existing, "isNull") and existing.isNull()):
        try:
            for s in scripts.toList():
                if s.name() == _WEBGL_DISABLE_SCRIPT_NAME:
                    existing = s
                    break
        except Exception as exc:
            _log.debug("could not scan profile scripts for %s: %s", _WEBGL_DISABLE_SCRIPT_NAME, exc)
    if not enabled:
        if existing is not None and not (hasattr(existing, "isNull") and existing.isNull()):
            try:
                scripts.remove(existing)
            except Exception as exc:
                _log.warning("could not remove the WebGL-disable script: %s", exc)
        return
    if existing is not None and not (hasattr(existing, "isNull") and existing.isNull()):
        return
    script = QWebEngineScript()
    script.setName(_WEBGL_DISABLE_SCRIPT_NAME)
    script.setSourceCode(build_webgl_disable_js(True))
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(False)
    scripts.insert(script)


def build_text_highlight_js(enabled: bool = True) -> str:
    """Return JS that installs (or removes) the "highlight text to copy" helper.

    When enabled, selecting any text on the page paints it with a visible marker
    (amber ::selection) and a small floating "📋 Copy" bubble appears next to the
    selection. Clicking the bubble copies the highlighted text to the clipboard,
    so copying any text on any page (main browser tabs and embedded previews
    alike) takes a single click instead of a context-menu dance.
    """
    if not enabled:
        return (
            "try{var b=document.getElementById('lite-copy-bubble');"
            "if(b&&b.parentNode)b.parentNode.removeChild(b);"
            "var s=document.getElementById('lite-highlight-style');"
            "if(s&&s.parentNode)s.parentNode.removeChild(s);}catch(e){}"
            "try{delete window.__liteTextHighlightInstalled;}catch(e){}"
        )
    return r"""
    (function() {
        'use strict';
        try {
            if (window.__liteTextHighlightInstalled) return;
            window.__liteTextHighlightInstalled = true;

            function addStyle() {
                if (document.getElementById('lite-highlight-style')) return;
                var style = document.createElement('style');
                style.id = 'lite-highlight-style';
                style.type = 'text/css';
                style.innerHTML =
                    '::selection { background: rgba(245, 185, 66, 0.80) !important; color: #241a08 !important; }' +
                    '::-moz-selection { background: rgba(245, 185, 66, 0.80) !important; color: #241a08 !important; }';
                (document.head || document.documentElement).appendChild(style);
            }

            var bubble = null;
            function currentSelectionText() {
                try {
                    var sel = window.getSelection();
                    if (sel) return sel.toString();
                } catch (e) {}
                return '';
            }
            function sendCapture(action, text) {
                try {
                    if (!text) return;
                    var trimmed = text.slice(0, 4000);
                    var base = 'mei-capture://' + action +
                        '?text=' + encodeURIComponent(trimmed) +
                        '&title=' + encodeURIComponent(document.title || '') +
                        '&url=' + encodeURIComponent(location.href || '');
                    var link = document.createElement('a');
                    link.href = base;
                    link.style.display = 'none';
                    document.documentElement.appendChild(link);
                    link.click();
                    link.remove();
                } catch (e) {}
            }
            function getBubble() {
                if (bubble) return bubble;
                bubble = document.createElement('div');
                bubble.id = 'lite-copy-bubble';
                bubble.setAttribute('role', 'toolbar');
                bubble.setAttribute('aria-label', 'Selection actions');
                bubble.style.cssText = [
                    'position:fixed', 'z-index:2147483647',
                    'background:#2b1c0a', 'color:#fdf8ec',
                    'border:1px solid #d99a2b', 'border-radius:8px',
                    'padding:3px', 'cursor:default',
                    'font:600 12px/1.4 "Segoe UI", Arial, sans-serif',
                    'box-shadow:0 3px 10px rgba(0,0,0,.4)',
                    'display:none', 'gap:2px', 'align-items:center',
                    'user-select:none', '-webkit-user-select:none'
                ].join(';');
                var specs = [
                    ['copy', '\uD83D\uDCCB Copy'],
                    ['highlight', 'Highlight'],
                    ['note', 'Note'],
                    ['card', 'Card'],
                    ['task', 'Task'],
                    ['desk', 'Desk']
                ];
                for (var si = 0; si < specs.length; si++) {
                    (function(action, label) {
                        var btn = document.createElement('button');
                        btn.type = 'button';
                        btn.setAttribute('data-mei-action', action);
                        btn.textContent = label;
                        btn.style.cssText = [
                            'border:0', 'background:transparent', 'color:#fdf8ec',
                            'border-radius:5px', 'padding:4px 8px', 'cursor:pointer',
                            'font:600 12px/1.4 "Segoe UI", Arial, sans-serif'
                        ].join(';');
                        if (action === 'copy') btn.style.background = '#f5b942', btn.style.color = '#2b1c0a';
                        btn.addEventListener('mousedown', function(ev) {
                            ev.preventDefault();
                            ev.stopPropagation();
                        });
                        btn.addEventListener('click', function(ev) {
                            ev.preventDefault();
                            ev.stopPropagation();
                            var text = currentSelectionText();
                            if (!text) { hideBubble(); return; }
                            if (action === 'copy') {
                                copyText(text);
                                flashCopied();
                                hideBubble();
                                try { window.getSelection().removeAllRanges(); } catch (e) {}
                            } else {
                                sendCapture(action, text);
                                hideBubble();
                                try { window.getSelection().removeAllRanges(); } catch (e) {}
                            }
                        });
                        bubble.appendChild(btn);
                    })(specs[si][0], specs[si][1]);
                }
                bubble.addEventListener('mousedown', function(ev) {
                    ev.preventDefault();
                    ev.stopPropagation();
                });
                document.body.appendChild(bubble);
                return bubble;
            }

            function copyText(text) {
                var done = false;
                try {
                    if (navigator.clipboard && navigator.clipboard.writeText) {
                        navigator.clipboard.writeText(text).then(function(){}, function(){});
                        done = true;
                    }
                } catch (e) {}
                if (!done) {
                    try {
                        var ta = document.createElement('textarea');
                        ta.value = text;
                        ta.style.cssText = 'position:fixed;top:0;left:0;opacity:0;';
                        document.body.appendChild(ta);
                        ta.focus();
                        ta.select();
                        document.execCommand('copy');
                        document.body.removeChild(ta);
                    } catch (e) {}
                }
            }

            function flashCopied() {
                try {
                    if (!bubble) return;
                    var btn = bubble.querySelector('button[data-mei-action="copy"]');
                    if (!btn) return;
                    var old = btn.textContent;
                    btn.textContent = '\u2713 Copied';
                    setTimeout(function() {
                        if (btn) btn.textContent = old;
                    }, 900);
                } catch (e) {}
            }

            function hideBubble() {
                try { if (bubble) bubble.style.display = 'none'; } catch (e) {}
            }

            function showBubble() {
                try {
                    var sel = window.getSelection();
                    if (!sel || sel.isCollapsed || !sel.toString().trim()) {
                        hideBubble();
                        return;
                    }
                    var rect = null;
                    try { rect = sel.getRangeAt(0).getBoundingClientRect(); } catch (e) {}
                    if (!rect || (!rect.width && !rect.height)) {
                        hideBubble();
                        return;
                    }
                    var b = getBubble();
                    b.style.display = 'flex';
                    var width = b.offsetWidth || 280;
                    var left = rect.left + rect.width / 2 - width / 2;
                    var top = rect.top - 40;
                    if (top < 4) top = rect.bottom + 8;
                    left = Math.max(4, Math.min(left, window.innerWidth - width - 4));
                    b.style.left = Math.round(left) + 'px';
                    b.style.top = Math.round(top) + 'px';
                } catch (e) {
                    hideBubble();
                }
            }

            document.addEventListener('mouseup', function() { setTimeout(showBubble, 10); });
            document.addEventListener('keyup', function(ev) {
                if (ev.key === 'Shift') setTimeout(showBubble, 10);
            });
            document.addEventListener('mousedown', function(ev) {
                try { if (bubble && !bubble.contains(ev.target)) hideBubble(); } catch (e) {}
            }, true);
            document.addEventListener('scroll', hideBubble, true);
            document.addEventListener('keydown', function(ev) {
                if (ev.key === 'Escape') hideBubble();
            });
            window.addEventListener('resize', hideBubble);
            addStyle();
        } catch (e) {}
    })();
    """


def ensure_text_highlight_script(profile, enabled: bool, base_dir=None) -> None:
    """Install or remove the per-profile "highlight text to copy" script.

    Profile-scoped (like forced dark) so it applies to every page in the
    profile from the first render — main browser tabs AND embedded previews
    that share the profile (Personal Hub → Sites) get the feature together.
    """
    try:
        scripts = profile.scripts()
    except Exception:
        return
    if base_dir:
        try:
            from litebrowser.core import prefs
            enabled = prefs.get_text_highlight_enabled(base_dir) if enabled is None else enabled
        except Exception as exc:
            _log.debug("text-highlight pref unreadable; using the caller's value: %s", exc)
    existing = None
    if hasattr(scripts, "findScript"):
        try:
            existing = scripts.findScript(_TEXT_HIGHLIGHT_SCRIPT_NAME)
        except Exception:
            existing = None
    if existing is None or (hasattr(existing, "isNull") and existing.isNull()):
        try:
            for s in scripts.toList():
                if s.name() == _TEXT_HIGHLIGHT_SCRIPT_NAME:
                    existing = s
                    break
        except Exception as exc:
            _log.debug("could not scan profile scripts for %s: %s", _TEXT_HIGHLIGHT_SCRIPT_NAME, exc)
    if not enabled:
        if existing is not None and not (hasattr(existing, "isNull") and existing.isNull()):
            try:
                scripts.remove(existing)
            except Exception as exc:
                _log.warning("could not remove the text-highlight script: %s", exc)
        return
    desired_source = build_text_highlight_js(True)
    if existing is not None and not (hasattr(existing, "isNull") and existing.isNull()):
        try:
            if existing.sourceCode() == desired_source:
                return
        except Exception:
            pass
        try:
            scripts.remove(existing)
        except Exception as exc:
            _log.warning("could not refresh the text-highlight script: %s", exc)
            return
    script = QWebEngineScript()
    script.setName(_TEXT_HIGHLIGHT_SCRIPT_NAME)
    script.setSourceCode(desired_source)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(False)
    scripts.insert(script)


def ensure_chrome_compat_script(profile, base_dir=None) -> None:
    """Uninstall the legacy Chrome-shape script from a profile.

    Mei <= 1.0.1 installed a DocumentCreation script on every profile that
    deleted ``navigator.webdriver``, replaced ``navigator.plugins``, invented
    ``deviceMemory`` and rewrote WebGL's unmasked vendor/renderer strings. That
    is fingerprint spoofing, not compatibility: it ran on every page and every
    subframe, contradicted the engine's native values, and existed to make
    anti-bot systems believe this was desktop Chrome.

    The script is no longer installed anywhere. This function is kept as an
    explicit *uninstall hook* (call sites in the main window and the personal
    hub still invoke it) so a profile that was created earlier in the same
    process cannot keep a stale script object alive. It never installs anything.
    """
    try:
        scripts = profile.scripts()
    except Exception:
        return
    try:
        legacy = scripts.findScript(_CHROME_COMPAT_SCRIPT_NAME)
    except Exception:
        legacy = None
    if legacy is not None and not (hasattr(legacy, "isNull") and legacy.isNull()):
        try:
            scripts.remove(legacy)
        except Exception as exc:
            # Stale script survival means the legacy spoofing script keeps running.
            _log.warning("could not remove the legacy Chrome-shim script: %s", exc)


class BrowserPage(QWebEnginePage):
    #: Emitted when a ``file://`` document outside the trusted roots was refused.
    localContentBlocked = pyqtSignal(str)
    #: Emitted when the selection bubble asks the host to capture selected text.
    captureActionRequested = pyqtSignal(str)

    def __init__(self, profile, parent, base_dir=None, host=None):
        super().__init__(profile, parent)
        # The page is owned by its QWebEngineView so discarding a hibernated
        # tab actually releases the Chromium renderer.  Keep the app window as
        # a separate interaction host for popups, permissions, and new tabs.
        self._host = host or parent
        self._base_dir = base_dir or (getattr(self._host, "base_dir", None) if self._host else None)
        # R6 credential bridge: one capture session per document; nothing is
        # installed at all unless the boundary checks pass (see
        # _credential_on_load_started).
        self._cred_session = None
        self.loadFinished.connect(self._credential_on_load_finished)
        # Uninstall the legacy Chrome-shape script if a profile created by an
        # older build still carries it. Nothing is installed: the engine now
        # reports its real identity (browser/engine_identity.py).
        ensure_chrome_compat_script(profile, self._base_dir)
        if self._base_dir:
            try:
                from litebrowser.core import prefs as _prefs
                ensure_forced_dark_script(profile, _prefs.effective_force_dark_web(self._base_dir), self._base_dir)
                ensure_webgl_disable_script(profile, _prefs.get_disable_webgl(self._base_dir))
            except Exception as exc:
                _log.warning("could not install the profile page-policy scripts: %s", exc)
        self.featurePermissionRequested.connect(self._on_permission_requested)
        # A refused local document is the user's to resolve, so tell the host
        # window instead of letting the navigation fail with no explanation.
        try:
            handler = getattr(self._host, "on_local_content_blocked", None)
            if callable(handler):
                self.localContentBlocked.connect(handler)
        except Exception as exc:
            _log.debug("host cannot receive localContentBlocked notifications: %s", exc)
        # Seamless proxy authentication: Chromium asks the page for proxy
        # credentials at connection time; answer from the saved VPN config
        # instead of failing every request silently (v6.5 gap — SOCKS/HTTP
        # proxies with auth were unusable).
        self.proxyAuthenticationRequired.connect(self._on_proxy_auth_required)

    def _on_proxy_auth_required(self, url, authenticator, _proxy_host):
        cfg = {}
        try:
            from litebrowser.core import prefs as _prefs

            cfg = _prefs.get_proxy_config(self._base_dir) if self._base_dir else {}
        except Exception:
            cfg = {}
        user = str(cfg.get("user") or "")
        password = str(cfg.get("password") or "")
        if user:
            authenticator.setUser(user)
            authenticator.setPassword(password)

    def createWindow(self, _window_type):
        host = self._host
        if hasattr(host, "tab_manager"):
            browser = host.tab_manager.add_tab(QUrl("about:blank"), "New Tab", is_active=True)
            if browser is not None:
                return browser.page()
        return super().createWindow(_window_type)

    def _on_permission_requested(self, origin, feature):
        # Deny-by-default: a feature this build does not have a name for is not
        # one the user can meaningfully consent to. The old code prompted for
        # anything (including "feature_9"), which trains users to click Yes.
        known = self._known_feature(feature)
        if known is None:
            self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionDeniedByUser)
            return
        if not self._base_dir or not origin.isValid():
            self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionDeniedByUser)
            return
        origin_str = origin.toString()
        feature_name = known
        # Private browsing never inherits or persists a site permission. Ask
        # per session, and never write the answer to the persistent profile.
        try:
            incognito = bool(self.profile().isOffTheRecord())
        except Exception:
            incognito = False
        # Private browsing does not read the persistent profile's answers either:
        # a site the user once allowed the microphone in the normal profile must
        # be asked again here. Reading it was how a private tab inherited a grant
        # the user never made in this session, contradicting the comment above.
        saved = None if incognito else prefs.get_permission(self._base_dir, origin_str, feature_name)
        if saved == "allow":
            self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionGrantedByUser)
            return
        if saved == "deny":
            self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionDeniedByUser)
            return
        # Non-modal prompt: an app-modal exec_() inside this callback froze the
        # renderer IPC for the whole window until the user answered (v6.4).
        # The permission stays pending until we call setFeaturePermission, so
        # answering asynchronously is safe.
        msg = QMessageBox(self._host)
        msg.setWindowTitle("Permission request")
        msg.setText("Site %s requests permission: %s.\nAllow?" % (origin_str, feature_name))
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No | QMessageBox.NoToAll)
        msg.setDefaultButton(QMessageBox.No)

        def _decide(what, remember):
            if what == "allow":
                self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionGrantedByUser)
            else:
                self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionDeniedByUser)
            if remember and not incognito:
                try:
                    prefs.set_permission(self._base_dir, origin_str, feature_name, what)
                except Exception as exc:
                    _log.warning("could not persist the remembered permission decision: %s", exc)
            msg.deleteLater()

        msg.button(QMessageBox.Yes).clicked.connect(lambda: _decide("allow", True))
        msg.button(QMessageBox.NoToAll).clicked.connect(lambda: _decide("deny", True))
        msg.button(QMessageBox.No).clicked.connect(lambda: _decide("deny", False))
        msg.setModal(False)
        msg.show()

    def _trusted_local_roots(self):
        """Folders whose ``file://`` pages Mei ships or owns.

        A host that owns extra roots can expose them as ``trusted_local_roots``;
        a host without that attribute contributes none.
        """
        try:
            extra = tuple(getattr(self._host, "trusted_local_roots", None) or ())
        except (TypeError, AttributeError):
            extra = ()
        cache = getattr(self, "_local_roots_cache", None)
        if cache is not None and cache[0] == extra:
            return cache[1]
        from litebrowser.browser import local_content_policy as policy

        try:
            roots = policy.trusted_local_roots(self._base_dir, extra)
        except Exception:  # noqa: BLE001 - no roots means nothing is trusted
            roots = ()
        self._local_roots_cache = (extra, roots)
        return roots

    def _dispatch_capture_action(self, url, is_main_frame):
        """Emit one selection-bubble action from the main frame only."""
        try:
            target = url.toString() if hasattr(url, "toString") else str(url)
            if is_main_frame:
                self.captureActionRequested.emit(target)
        except Exception as exc:  # noqa: BLE001 - a bad URL is simply ignored
            _log.debug("could not dispatch selection capture action: %s", exc)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        """Refuse untrusted ``file://`` documents before they can load.

        The profile keeps ``LocalContentCanAccessRemoteUrls`` on because the
        bundled chain apps are real local pages calling their deployed APIs, and
        Qt cannot scope that switch to one origin. The gate is therefore here:
        a local document outside Mei's own folders never runs, so a downloaded
        ``.html`` cannot use the switch at all. Other schemes are untouched.

        Every frame is judged, not just the main one: an untrusted document in
        an iframe runs in the same renderer and reaches the same switch. The
        decision also fails closed — a ``file:`` document whose policy cannot be
        evaluated is refused, because the alternative is an unreviewed local page
        running with that switch in reach. A redirect's target arrives here as
        its own navigation request, so each hop is judged like the first.
        """
        try:
            scheme = str(url.scheme() if hasattr(url, "scheme") else "").lower()
        except Exception:  # noqa: BLE001 - an unreadable URL is not a file: document
            scheme = ""
        if scheme == "mei-capture":
            self._dispatch_capture_action(url, is_main_frame)
            return False
        if scheme != "file":
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        try:
            target = url.toString() if hasattr(url, "toString") else str(url)
        except Exception:  # noqa: BLE001
            target = ""

        allowed = False
        try:
            from litebrowser.browser import local_content_policy as policy

            allow_untrusted = bool(
                self._base_dir and prefs.get_allow_untrusted_local_files(self._base_dir)
            ) or bool(getattr(self._host, "session_allows_untrusted_local", False))
            allowed = (
                policy.navigation_decision(target, self._trusted_local_roots(), allow_untrusted)
                == policy.ALLOW
            )
        except Exception:  # noqa: BLE001 - a gate that cannot judge must refuse
            allowed = False
        if allowed:
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)
        try:
            self.localContentBlocked.emit(target)
        except Exception as exc:  # noqa: BLE001 - a host without the signal still gets the block
            _log.debug("could not notify the host of blocked local content: %s", exc)
        return False

    def _feature_name(self, feature):
        """Backwards-compatible name lookup; unknown features get a slug."""
        known = self._known_feature(feature)
        return known if known is not None else "feature_%s" % int(feature)

    def _known_feature(self, feature):
        """Name of a permission Mei can explain, or None (deny by default)."""
        names = {
            QWebEnginePage.Geolocation: "geolocation",
            QWebEnginePage.MediaAudioCapture: "microphone",
            QWebEnginePage.MediaVideoCapture: "camera",
            QWebEnginePage.MediaAudioVideoCapture: "microphone_camera",
            QWebEnginePage.DesktopAudioVideoCapture: "desktop_capture",
            QWebEnginePage.Notifications: "notifications",
        }
        return names.get(feature)

    def javaScriptConsoleMessage(self, level, message, line_number, source_id):
        try:
            self._credential_console_message(message)
        except Exception as exc:  # noqa: BLE001  bridge glitches never break the console
            _log.debug("credential bridge console handling failed (%s)", type(exc).__name__)
        lowered = (message or "").lower()
        noisy_fragments = (
            "mixed content:",
            "unrecognized feature:",
            "samesite",
            "chromestatus.com/feature",
            "requested an insecure image",
        )
        if any(fragment in lowered for fragment in noisy_fragments):
            return
        if os.environ.get("LITEBROWSER_DEBUG_JS"):
            print(f"js[{int(level)}] {source_id}:{line_number}: {message}")

    # ------------------------------------------------------------------ #
    # Isolated-world credential capture (R6 / ADR-0008)
    # ------------------------------------------------------------------ #

    def _credential_capture_active(self) -> bool:
        if not self._base_dir:
            return False
        try:
            if self.profile().isOffTheRecord():
                return False
            from litebrowser.core import prefs as _prefs
            from litebrowser.services import password_manager
            return bool(_prefs.get_password_manager_enabled(self._base_dir)) and bool(
                password_manager.HAS_CRYPTO
            )
        except Exception:
            return False

    def _credential_on_load_finished(self, ok: bool) -> None:
        """Fresh document, fresh nonce; the capture script installs in the
        isolated world of the loaded document. World separation (not install
        timing) keeps it invisible to page scripts."""
        self._cred_session = None
        if not ok or not self._credential_capture_active():
            return
        try:
            from litebrowser.browser.credential_capture import application_world, build_capture_js
            from litebrowser.services.credential_bridge import CredentialBridgeSession

            session = CredentialBridgeSession.for_page(self.url().toString())
        except Exception:  # no-origin pages are simply not capturable
            return
        self._cred_session = session
        try:
            self.runJavaScript(build_capture_js(session.nonce), application_world())
        except Exception as exc:  # noqa: BLE001  capture is advisory; never break loads
            _log.debug("credential capture script not injected (%s)", type(exc).__name__)
            self._cred_session = None

    def _credential_console_message(self, message) -> None:
        session = self._cred_session
        if session is None:
            return
        from litebrowser.services.credential_bridge import parse_ready_message

        announced = parse_ready_message(message or "")
        if not session.ready_matches(announced):
            return  # forgeries (and all other console noise) die here
        from litebrowser.browser.credential_capture import PULL_JS, application_world

        self.runJavaScript(PULL_JS, application_world(), self._credential_pulled)

    def _credential_pulled(self, raw) -> None:
        from litebrowser.browser.credential_capture import RESUBMIT_JS, application_world
        from litebrowser.services.credential_bridge import CaptureRefused

        session, self._cred_session = self._cred_session, None
        try:
            cred = session.accept(raw, self.url().toString())
        except CaptureRefused as exc:
            _log.info("credential capture refused: %s", exc.reason)
            cred = None
        except Exception as exc:  # noqa: BLE001  failure mode is "no prompt"
            _log.info("credential capture failed (%s)", type(exc).__name__)
            cred = None
        # The user's login continues whether or not we offered to save it.
        try:
            self.runJavaScript(RESUBMIT_JS, application_world())
        except Exception:
            pass
        if cred is None:
            return
        handler = getattr(self._host, "_offer_save_credential", None)
        if callable(handler):
            try:
                handler(self, cred)
            except Exception as exc:  # noqa: BLE001  failure mode is "no prompt"
                _log.info("credential save offer failed (%s)", type(exc).__name__)
