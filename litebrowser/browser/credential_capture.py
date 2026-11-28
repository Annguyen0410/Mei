"""Qt wiring for the isolated-world credential capture (R6 / ADR-0008).

The capture script runs in the ``ApplicationWorld`` (isolated): it shares the
DOM with the page but not its JavaScript globals, so page scripts cannot read
``window.__mei_cred_pending``, cannot see the nonce, and cannot hook the
console call that announces readiness. The credential itself only ever travels
through ``runJavaScript``'s native return value — never page storage, never the
main world.

This module holds the script template and small helpers; the per-page state
machine lives on ``BrowserPage`` (``browser/browser_page.py``).
"""
from __future__ import annotations

from litebrowser.services.credential_bridge import READY_PREFIX

#: Pull the stashed payload from the ISOLATED world. The return value is a
#: native ``runJavaScript`` callback — the page never sees it.
PULL_JS = "window.__mei_cred_pending || null"
#: Re-run the user's login after the capture, bypassing the submit handler.
RESUBMIT_JS = "window.__mei_resubmit && window.__mei_resubmit()"

_CAPTURE_JS = r"""
(function () {
    if (window.__meiCaptureInstalled) return;
    window.__meiCaptureInstalled = true;
    var NONCE = %(nonce)s;
    document.addEventListener("submit", function (e) {
        try {
            if (window.__meiCaptureDone) return;
            var form = e.target;
            if (!form || form.tagName !== "FORM") return;
            if (window.top !== window) return;                       /* top frame only */
            if ((form.method || "").toLowerCase() !== "post") return; /* GET-form trap: never capture */
            var user = "", pass = "", els = form.elements;
            for (var i = 0; i < els.length; i++) {
                var el = els[i];
                /* Only fields OWNED by the submitted form count; a submit
                   control outside the form (form="<id>") must never pull in
                   another form's fields. */
                if (el.form !== form) continue;
                var t = (el.type || "").toLowerCase();
                if (el.disabled) continue;
                if (!pass && t === "password") pass = el.value || "";
                else if (!user && (t === "text" || t === "email" || t === "tel")) user = el.value || "";
            }
            if (!pass) return;
            e.preventDefault();
            e.stopImmediatePropagation();
            window.__meiCaptureDone = true;
            window.__mei_resubmit = function () {
                try { HTMLFormElement.prototype.submit.call(form); } catch (x) {}
            };
            window.__mei_cred_pending = JSON.stringify({
                nonce: NONCE,
                username: user,
                password: pass,
                origin: location.origin,
                url: location.href,
                form_method: "post",
                top_frame: true,
                ts: Date.now() / 1000
            });
            console.log(%(ready)s + NONCE);
        } catch (err) {}
    }, true);
})();
"""


def build_capture_js(nonce: str) -> str:
    """The capture script for one document, carrying that document's nonce."""
    import json

    return _CAPTURE_JS % {"nonce": json.dumps(nonce), "ready": json.dumps(READY_PREFIX)}


def application_world():
    """The isolated ``ApplicationWorld`` id, via the Qt façade."""
    from litebrowser.qt import QtWebEngineCore

    script = QtWebEngineCore.QWebEngineScript
    try:
        return int(script.ApplicationWorld)
    except AttributeError:  # PyQt enum layout differences
        return int(script.World.ApplicationWorld)
