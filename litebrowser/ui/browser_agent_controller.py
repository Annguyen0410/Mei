"""Qt adapter that executes an approved browser-agent plan.

Policy/planning lives in ``services/browser_agent_service.py``; this adapter is
the only place that touches the live QWebEngineView.  It runs one step at a
time, supports a stop button between and during steps, records an action log,
and keeps a small undo stack for reversible actions.
"""
from __future__ import annotations

import json

from litebrowser.qt import QtCore
from litebrowser.core.log import get_logger
from litebrowser.services import (
    browser_agent_service,
    life_service,
    personal_service,
)

_log = get_logger("browser_agent")
QUrl = QtCore.QUrl
QTimer = QtCore.QTimer


class BrowserAgentController(QtCore.QObject):
    def __init__(self, base_dir: str, owner=None, parent=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self._owner = owner
        self._running = False
        self._stop_requested = False
        self._goal = ""
        self._steps = []
        self._results = []
        self._undo_stack = []
        self._on_progress = None
        self._on_done = None
        self._current_step = None
        self.last_extracted_text = ""
        self.running = False
        self._settle_ms = 120

    # -- host lookups -------------------------------------------------------
    def _search_window(self):
        candidate = self._owner
        seen = 0
        while candidate is not None and seen < 8:
            seen += 1
            if hasattr(candidate, "current_browser") and hasattr(candidate, "tab_manager"):
                return candidate
            page = getattr(candidate, "browser_page", None)
            if page is not None and hasattr(page, "current_browser"):
                return page
            parent_getter = getattr(candidate, "parentWidget", None)
            candidate = parent_getter() if callable(parent_getter) else None
        return None

    def current_browser(self):
        search = self._search_window()
        if search is None:
            return None
        try:
            return search.current_browser()
        except Exception:
            return None

    def _refresh_host(self):
        owner = self._owner
        for target in (owner, getattr(owner, "browser_page", None), self._search_window()):
            if target is None:
                continue
            fn = getattr(target, "refresh_shell", None)
            if callable(fn):
                try:
                    fn()
                    return
                except Exception:
                    pass
            shell_fn = getattr(target, "_host_shell", None)
            if callable(shell_fn):
                try:
                    shell = shell_fn()
                    if shell is not None and hasattr(shell, "refresh_shell"):
                        shell.refresh_shell()
                        return
                except Exception:
                    pass

    def _is_private(self, browser) -> bool:
        try:
            profile = browser.page().profile()
            return bool(profile is not None and profile.isOffTheRecord())
        except Exception:
            return False

    def capture_context(self, callback):
        """Read a bounded snapshot of the visible page asynchronously."""
        browser = self.current_browser()
        if browser is None:
            callback({"title": "", "url": "", "text": ""})
            return
        try:
            url = browser.url().toString()
            title = browser.title() or ""
        except Exception:
            url, title = "", ""
        if self._is_private(browser):
            callback({"title": "", "url": "", "text": "", "private": True})
            return
        script = (
            "(function(){try{return JSON.stringify({title:document.title||'',url:location.href||'',"
            "text:((document.body&&document.body.innerText)||'').slice(0,12000)});}catch(e){return JSON.stringify({});}})()"
        )

        def done(raw):
            parsed = self._parse_js(raw) or {}
            callback(
                {
                    "title": title or str(parsed.get("title") or ""),
                    "url": url or str(parsed.get("url") or ""),
                    "text": str(parsed.get("text") or ""),
                    "private": False,
                }
            )

        try:
            browser.page().runJavaScript(script, done)
        except Exception:
            callback({"title": title, "url": url, "text": ""})

    @staticmethod
    def _parse_js(raw):
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except (ValueError, TypeError):
                return None
        return None

    def _run_js(self, browser, script, callback):
        try:
            browser.page().runJavaScript(script, callback)
        except Exception as exc:
            callback(json.dumps({"ok": False, "error": str(exc)}))

    def _after_navigation(self, browser, callback):
        """Wait for loadFinished when available, with a bounded timeout."""
        if browser is None or not hasattr(browser, "loadFinished"):
            callback()
            return
        state = {"done": False}

        def finish():
            if state["done"]:
                return
            state["done"] = True
            try:
                browser.loadFinished.disconnect(on_loaded)
            except Exception:
                pass
            callback()

        def on_loaded(_ok=False):
            finish()

        try:
            browser.loadFinished.connect(on_loaded)
        except Exception:
            finish()
            return
        QTimer.singleShot(8000, finish)

    # -- execution ----------------------------------------------------------
    def execute_plan(self, plan, *, step_indices=None, on_progress=None, on_done=None):
        """Start an approved plan.  Returns True when execution was scheduled."""
        if self._running:
            return False
        if not browser_agent_service.is_agent_enabled(self.base_dir):
            summary = {"ok": False, "error": "Browser agent is disabled in this profile.", "results": []}
            if on_done:
                on_done(summary)
            return False
        validated = browser_agent_service.validate_agent_plan(self.base_dir, plan)
        if not validated.get("valid"):
            reason = "; ".join(item.get("reason", "") for item in validated.get("errors", [])) or "Plan is invalid"
            summary = {"ok": False, "error": reason, "results": [], "plan": validated}
            if on_done:
                on_done(summary)
            return False
        steps = list(validated.get("steps") or [])
        if step_indices is not None:
            approved = {int(index) for index in step_indices}
            steps = [step for step in steps if int(step.get("index", -1)) in approved]
        if not steps:
            summary = {"ok": False, "error": "No approved steps to run.", "results": [], "plan": validated}
            if on_done:
                on_done(summary)
            return False
        self._goal = validated.get("goal") or str(plan.get("goal") or "")
        self._steps = steps
        self._results = []
        self._undo_stack = []
        self._on_progress = on_progress
        self._on_done = on_done
        self._stop_requested = False
        self._running = True
        self.running = True
        self._current_step = None
        QTimer.singleShot(0, self._run_next)
        return True

    def _progress(self, step, status, result="", error=""):
        callback = self._on_progress
        if callback:
            try:
                callback(
                    {
                        "index": step.get("index", 0) if isinstance(step, dict) else 0,
                        "total": len(self._steps),
                        "action": step.get("action", "") if isinstance(step, dict) else "",
                        "status": status,
                        "result": result,
                        "error": error,
                    }
                )
            except Exception as exc:  # a progress callback must never abort a run
                _log.debug("agent progress callback failed: %s", exc)

    def _step_params(self, step):
        action = step.get("action", "")
        if action in ("open_url", "new_tab"):
            return {"url": step.get("url", "")}
        if action == "switch_tab":
            return {"index": step.get("index", 0)}
        if action == "click":
            return {"selector": step.get("selector", ""), "text": step.get("text", "")}
        if action == "fill":
            return {"selector": step.get("selector", ""), "value": step.get("value", "")}
        if action == "scroll":
            return {"direction": step.get("direction", "down"), "pixels": step.get("pixels", 600)}
        if action == "extract_text":
            return {"save_note": bool(step.get("save_note"))}
        if action == "save_note":
            return {"title": step.get("title", "")}
        if action == "wait":
            return {"ms": step.get("ms", 500)}
        return {}

    def _run_next(self):
        if not self._running:
            return
        if self._stop_requested:
            self._finish_stopped()
            return
        if not self._steps:
            self._finish_done()
            return
        step = self._steps.pop(0)
        self._current_step = step
        self._progress(step, "running")
        try:
            self._execute_step(step, lambda result: self._on_step_done(step, result))
        except Exception as exc:  # noqa: BLE001 - execution errors are reported cleanly
            self._on_step_done(step, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    def _on_step_done(self, step, result):
        if not isinstance(result, dict):
            result = {"ok": False, "error": "Invalid action result"}
        if self._stop_requested:
            status = "stopped"
            error = "Stopped by user"
            result = {"ok": False, "error": error, "stopped": True}
        elif result.get("ok"):
            status = "done"
            error = ""
            undo = result.get("undo")
            if isinstance(undo, dict):
                self._undo_stack.append(undo)
        else:
            status = "failed"
            error = str(result.get("error") or "Action failed")
        summary = str(result.get("summary") or result.get("result") or "")[:500]
        try:
            browser_agent_service.append_action_log(
                self.base_dir,
                {
                    "goal": self._goal,
                    "step_index": step.get("index", 0),
                    "action": step.get("action", ""),
                    "status": status,
                    "params": self._step_params(step),
                    "result": summary,
                    "error": error,
                },
            )
        except Exception as exc:
            _log.warning("could not append browser agent log: %s", exc)
        self._results.append(
            {
                "index": step.get("index", 0),
                "action": step.get("action", ""),
                "status": status,
                "result": summary,
                "error": error,
                **({"data": result.get("data")} if result.get("data") is not None else {}),
            }
        )
        self._progress(step, status, summary, error)
        self._current_step = None
        if status == "failed" or status == "stopped":
            self._finish_failed_or_stopped(status, error)
            return
        QTimer.singleShot(0, self._run_next)

    def _finish_done(self):
        results = list(self._results)
        self._running = False
        self.running = False
        callback = self._on_done
        self._on_done = None
        if callback:
            callback({"ok": True, "results": results, "error": "", "stopped": False})

    def _finish_stopped(self):
        self._results.append({"index": -1, "action": "", "status": "stopped", "result": "", "error": "Stopped by user"})
        self._finish_failed_or_stopped("stopped", "Stopped by user")

    def _finish_failed_or_stopped(self, status, error):
        results = list(self._results)
        self._running = False
        self.running = False
        self._steps = []
        callback = self._on_done
        self._on_done = None
        if callback:
            callback(
                {
                    "ok": False,
                    "results": results,
                    "error": error,
                    "stopped": status == "stopped",
                }
            )

    def stop(self):
        """Ask the running plan to stop before its next action."""
        if self._running:
            self._stop_requested = True
        return True

    def undo_last(self) -> bool:
        """Reverse the most recent reversible action."""
        if not self._undo_stack or self._running:
            return False
        action = self._undo_stack[-1]
        kind = action.get("kind")
        handled = False
        try:
            if kind == "url":
                browser = self.current_browser()
                if browser is not None and action.get("url"):
                    browser.setUrl(QUrl(action["url"]))
                    handled = True
            elif kind == "close_tab":
                search = self._search_window()
                index = int(action.get("index", -1))
                manager = getattr(search, "tab_manager", None)
                if manager is not None and hasattr(manager, "close_tab") and index >= 0:
                    manager.close_tab(index)
                    handled = True
            elif kind == "restore_tab":
                search = self._search_window()
                url = str(action.get("url") or "")
                if search is not None and url:
                    manager = getattr(search, "tab_manager", None)
                    if hasattr(search, "add_new_tab"):
                        search.add_new_tab(qurl=url, label="Restored tab", is_active=True)
                        handled = True
                    elif manager is not None and hasattr(manager, "add_tab"):
                        manager.add_tab(QUrl(url), "Restored tab", is_active=True)
                        handled = True
            elif kind == "fill":
                browser = self.current_browser()
                selector = str(action.get("selector") or "")
                value = str(action.get("value") or "")
                if browser is not None and selector:
                    script = (
                        "(function(){try{var el=document.querySelector(%s);if(!el)return false;"
                        "el.value=%s;el.dispatchEvent(new Event('input',{bubbles:true}));"
                        "el.dispatchEvent(new Event('change',{bubbles:true}));return true;}catch(e){return false;}})()"
                    ) % (json.dumps(selector), json.dumps(value))
                    browser.page().runJavaScript(script)
                    handled = True
            elif kind == "scroll":
                browser = self.current_browser()
                top = int(action.get("top", 0) or 0)
                if browser is not None:
                    browser.page().runJavaScript(f"window.scrollTo(0, {top});")
                    handled = True
        except Exception as exc:
            _log.warning("agent undo failed: %s", exc)
            handled = False
        if handled:
            self._undo_stack.pop()
            try:
                browser_agent_service.append_action_log(
                    self.base_dir,
                    {
                        "goal": self._goal,
                        "step_index": -1,
                        "action": "undo_" + str(kind),
                        "status": "done",
                        "params": {},
                        "result": "Undid the last reversible action",
                    },
                )
            except Exception:
                pass
        return handled

    # -- per-step execution -------------------------------------------------
    def _execute_step(self, step, done):
        action = step.get("action", "")
        browser = self.current_browser()
        if action in ("open_url", "click", "fill", "scroll", "extract_text", "save_page", "back", "forward", "reload", "close_tab"):
            if browser is None:
                done({"ok": False, "error": "No browser tab is open."})
                return
            if self._is_private(browser):
                done({"ok": False, "error": "Browser agent cannot control a private tab."})
                return
        if action == "open_url":
            url = step.get("url", "")
            previous = ""
            try:
                previous = browser.url().toString()
            except Exception:
                previous = ""
            browser.setUrl(QUrl(url))
            undo = {"kind": "url", "url": previous} if previous and previous not in ("about:blank", "about:newtab") else None
            self._after_navigation(browser, lambda: done({"ok": True, "summary": f"Opened {url}", "undo": undo}))
            return
        if action == "new_tab":
            search = self._search_window()
            url = step.get("url") or "about:blank"
            before = 0
            manager = getattr(search, "tab_manager", None)
            if manager is not None:
                try:
                    before = int(manager.tab_list.count())
                except Exception:
                    before = 0
            opened = None
            if search is not None and hasattr(search, "add_new_tab"):
                opened = search.add_new_tab(qurl=url, label="Agent tab", is_active=True)
            elif manager is not None and hasattr(manager, "add_tab"):
                opened = manager.add_tab(QUrl(url), "Agent tab", is_active=True)
            new_browser = opened or self.current_browser()
            self._after_navigation(
                new_browser if url not in ("about:blank", "") else None,
                lambda: done(
                    {
                        "ok": True,
                        "summary": f"Opened new tab: {url}",
                        "undo": {"kind": "close_tab", "index": before},
                    }
                ),
            )
            return
        if action == "switch_tab":
            search = self._search_window()
            manager = getattr(search, "tab_manager", None)
            index = int(step.get("index", 0) or 0)
            count = 0
            try:
                count = int(manager.tab_list.count()) if manager is not None else 0
            except Exception:
                count = 0
            if manager is None or index >= count:
                done({"ok": False, "error": f"Tab #{index + 1} does not exist."})
                return
            manager.change_tab(index)
            done({"ok": True, "summary": f"Switched to tab #{index + 1}"})
            return
        if action == "close_tab":
            search = self._search_window()
            manager = getattr(search, "tab_manager", None)
            if manager is None:
                done({"ok": False, "error": "No tab manager is available."})
                return
            row = 0
            try:
                row = int(manager.tab_list.currentRow())
            except Exception:
                row = 0
            closed_url = ""
            try:
                closed_url = browser.url().toString()
            except Exception:
                closed_url = ""
            manager.close_tab(row)
            undo = {"kind": "restore_tab", "url": closed_url, "index": row} if closed_url and closed_url not in ("about:blank", "about:newtab") else None
            done({"ok": True, "summary": "Closed the current tab", "undo": undo})
            return
        if action in ("back", "forward", "reload"):
            getattr(browser, action)()
            self._after_navigation(browser, lambda: done({"ok": True, "summary": action.capitalize()}))
            return
        if action == "click":
            selector = step.get("selector", "")
            text = step.get("text", "")
            script = r"""
            (function(){
                'use strict';
                var selector = %s, wanted = %s;
                var el = null;
                if (selector) { try { el = document.querySelector(selector); } catch (e) { return JSON.stringify({ok:false,error:'Invalid selector'}); } }
                if (!el && wanted) {
                    var candidates = document.querySelectorAll('a,button,[role="button"],input[type="submit"],input[type="button"],summary,label');
                    var needle = wanted.toLowerCase().trim();
                    for (var i = 0; i < candidates.length; i++) {
                        var c = candidates[i];
                        var label = ((c.innerText || c.value || c.getAttribute('aria-label') || '') + '').toLowerCase().trim();
                        if (label === needle || label.indexOf(needle) >= 0) { el = c; break; }
                    }
                }
                if (!el) return JSON.stringify({ok:false,error:'Element not found'});
                var type = ((el.getAttribute('type') || el.type || '') + '').toLowerCase();
                if (type === 'password') return JSON.stringify({ok:false,error:'Refusing to click a password field'});
                try { el.scrollIntoView({block:'center'}); } catch (e) {}
                try { el.click(); } catch (e) { return JSON.stringify({ok:false,error:String(e)}); }
                return JSON.stringify({ok:true,tag:el.tagName||''});
            })()
            """ % (json.dumps(selector), json.dumps(text))

            def clicked(raw):
                data = self._parse_js(raw) or {}
                if data.get("ok"):
                    QTimer.singleShot(self._settle_ms, lambda: done({"ok": True, "summary": f"Clicked {selector or text}"}))
                else:
                    done({"ok": False, "error": str(data.get("error") or "Click failed")})

            self._run_js(browser, script, clicked)
            return
        if action == "fill":
            selector = step.get("selector", "")
            value = step.get("value", "")
            script = r"""
            (function(){
                'use strict';
                var selector = %s, value = %s;
                var el = null;
                try { el = document.querySelector(selector); } catch (e) { return JSON.stringify({ok:false,error:'Invalid selector'}); }
                if (!el) return JSON.stringify({ok:false,error:'Field not found'});
                var type = ((el.getAttribute('type') || el.type || '') + '').toLowerCase();
                if (type === 'password') return JSON.stringify({ok:false,error:'Refusing to fill a password field'});
                if (el.disabled || el.readOnly) return JSON.stringify({ok:false,error:'Field is not editable'});
                var previous = el.value === undefined ? '' : String(el.value);
                try {
                    var proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
                    var setter = Object.getOwnPropertyDescriptor(proto, 'value');
                    if (setter && setter.set && el.tagName !== 'SELECT') setter.set.call(el, value); else el.value = value;
                } catch (e) { el.value = value; }
                el.dispatchEvent(new Event('input', {bubbles:true}));
                el.dispatchEvent(new Event('change', {bubbles:true}));
                return JSON.stringify({ok:true,tag:el.tagName||'',previous:previous});
            })()
            """ % (json.dumps(selector), json.dumps(value))

            def filled(raw):
                data = self._parse_js(raw) or {}
                if data.get("ok"):
                    done(
                        {
                            "ok": True,
                            "summary": f"Filled {selector}",
                            "undo": {"kind": "fill", "selector": selector, "value": data.get("previous", "")},
                        }
                    )
                else:
                    done({"ok": False, "error": str(data.get("error") or "Fill failed")})

            self._run_js(browser, script, filled)
            return
        if action == "scroll":
            direction = step.get("direction", "down")
            pixels = int(step.get("pixels", 600) or 600)
            script = r"""
            (function(){
                'use strict';
                var direction = %s, pixels = %s;
                var before = window.scrollY || document.documentElement.scrollTop || 0;
                try {
                    if (direction === 'top') window.scrollTo(0, 0);
                    else if (direction === 'bottom') window.scrollTo(0, document.body.scrollHeight || 0);
                    else if (direction === 'up') window.scrollBy(0, -pixels);
                    else window.scrollBy(0, pixels);
                } catch (e) { return JSON.stringify({ok:false,error:String(e)}); }
                return JSON.stringify({ok:true,previous:before});
            })()
            """ % (json.dumps(direction), json.dumps(pixels))

            def scrolled(raw):
                data = self._parse_js(raw) or {}
                if data.get("ok"):
                    done(
                        {
                            "ok": True,
                            "summary": f"Scrolled {direction}",
                            "undo": {"kind": "scroll", "top": data.get("previous", 0)},
                        }
                    )
                else:
                    done({"ok": False, "error": str(data.get("error") or "Scroll failed")})

            self._run_js(browser, script, scrolled)
            return
        if action == "extract_text":
            script = (
                "(function(){try{return JSON.stringify({title:document.title||'',url:location.href||'',"
                "text:((document.body&&document.body.innerText)||'').slice(0,20000)});}"
                "catch(e){return JSON.stringify({ok:false,error:String(e)});}})()"
            )

            def extracted(raw):
                data = self._parse_js(raw) or {}
                if not data or data.get("ok") is False:
                    done({"ok": False, "error": str(data.get("error") or "Could not read the page")})
                    return
                text = str(data.get("text") or "").strip()[:20000]
                self.last_extracted_text = text
                page_title = str(data.get("title") or "")[:160]
                summary = f"Extracted {len(text)} characters"
                if step.get("save_note") and text:
                    try:
                        note = personal_service.create_note(
                            self.base_dir,
                            (page_title or "Page notes")[:160],
                            f"# {page_title or 'Page notes'}\n\n{text}\n\nSource: {data.get('url', '')}".strip(),
                            category="AI",
                        )
                        summary += f" and saved note '{note.get('title', '')}'"
                        self._refresh_host()
                    except Exception as exc:
                        done({"ok": False, "error": f"Could not save note: {exc}"})
                        return
                done({"ok": True, "summary": summary, "data": {"text": text[:20000], "url": data.get("url", "")}})

            self._run_js(browser, script, extracted)
            return
        if action == "save_page":
            url = ""
            title = ""
            try:
                url = browser.url().toString()
                title = browser.title() or url
            except Exception:
                pass
            if not url or url in ("about:blank", "about:newtab"):
                done({"ok": False, "error": "The current tab has no page to save."})
                return
            try:
                item = life_service.add_saved_page(self.base_dir, title, url)
                self._refresh_host()
                done({"ok": True, "summary": f"Saved '{item.get('title', title)}' to Library"})
            except Exception as exc:
                done({"ok": False, "error": f"Could not save page: {exc}"})
            return
        if action == "save_note":
            title = (step.get("title") or "Agent notes")[:160]
            text = (step.get("text") or self.last_extracted_text or "").strip()
            if not text:
                done({"ok": False, "error": "There is no extracted text to save as a note."})
                return
            try:
                note = personal_service.create_note(self.base_dir, title, text, category="AI")
                self._refresh_host()
                done({"ok": True, "summary": f"Saved note '{note.get('title', title)}'"})
            except Exception as exc:
                done({"ok": False, "error": f"Could not save note: {exc}"})
            return
        if action == "wait":
            ms = int(step.get("ms", 500) or 0)
            QTimer.singleShot(ms, lambda: done({"ok": True, "summary": f"Waited {ms} ms"}))
            return
        done({"ok": False, "error": f"Unsupported action: {action}"})
