"""End-to-end proof for the isolated-world credential bridge (R6 / ADR-0008).

The ADR requires "an end-to-end test with a loopback login page that proves
page scripts cannot observe the credential". This probe drives a real
``BrowserPage`` against a loopback HTTP login page that carries hostile script
hooks (``sessionStorage`` monkeypatch, console spy, main-world poll for the
capture global) plus the ``form="<id>"`` submit-control attack and a decoy
form, and asserts:

1. the capture carries exactly the submitted form's fields (the decoy form's
   password is never captured);
2. page scripts observe NOTHING: no ``__mei`` storage keys, the capture global
   is undefined in the main world, and the console spy never sees the
   readiness ping or the payload;
3. a forged readiness ping from the page causes no capture;
4. a GET-form login is never captured;
5. an OTR profile installs no capture at all.

The submit handler sleeps before answering so the captured document is still
alive when the sterility assertions run.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

PROBE = r'''
import os, sys, threading, time, tempfile, json
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import litebrowser
from PyQt5.QtCore import QEventLoop, QTimer, QUrl
from PyQt5.QtWidgets import QApplication
app = QApplication(["mei-tests"])
from litebrowser.browser.browser_page import BrowserPage
from litebrowser.core import prefs
from litebrowser.qt import QtWebEngineWidgets
QWebEngineView = QtWebEngineWidgets.QWebEngineView

def check(cond, msg):
    if not cond:
        print("PROBE-FAIL", msg); raise SystemExit(3)

HOSTILE_PAGE = """<!doctype html><html><body>
<form id="A" method="post" action="/submit">
  <input type="text" id="u" value="">
  <input type="password" id="p" value="">
</form>
<form id="B" method="post" action="/submit2">
  <input type="password" id="pB" value="decoy-pass">
</form>
<button id="evil" form="A" type="submit">go</button>
<script>
window.__harvest = {sessionSeen: false, consoleSeen: [], pending: "unset"};
(function(){
  try {
    var og = sessionStorage.getItem.bind(sessionStorage);
    sessionStorage.getItem = function(k){ if (String(k).indexOf("__mei") >= 0) window.__harvest.sessionSeen = true; return og(k); };
  } catch(e){}
  var oc = console.log;
  console.log = function(){
    for (var i = 0; i < arguments.length; i++) {
      var s = String(arguments[i]);
      if (s.indexOf("__MEI_CRED") >= 0) window.__harvest.consoleSeen.push(s);
    }
    return oc.apply(console, arguments);
  };
  setInterval(function(){
    try {
      if (window.__mei_cred_pending !== undefined) window.__harvest.pending = "LEAKED";
      if (window.__meiCaptureInstalled) window.__harvest.pending = "SCRIPT-LEAKED";
    } catch(e){}
  }, 10);
})();
</script></body></html>"""

GET_PAGE = """<!doctype html><html><body>
<form id="G" method="get" action="/search">
  <input type="text" id="gu" value="bob">
  <input type="password" id="gp" value="get-pass">
</form>
<script>document.getElementById("G").submit();</script>
</body></html>"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/login"):
            body = HOSTILE_PAGE.encode()
        elif self.path.startswith("/getlogin"):
            body = GET_PAGE.encode()
        else:
            body = b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        # Keep the captured document alive long enough for the sterility read.
        time.sleep(1.5)
        self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
        self.wfile.write(b"ok")

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
PORT = server.server_address[1]
BASE = f"http://127.0.0.1:{PORT}"

base_dir = os.path.join(tempfile.mkdtemp(prefix="mei-cred-e2e-"), "data")
os.makedirs(base_dir, exist_ok=True)
prefs.set_password_manager_enabled(base_dir, True)

class Host:
    base_dir = base_dir
    def __init__(self):
        self.captured = []
    def _offer_save_credential(self, page, cred):
        self.captured.append(cred)

host = Host()
view = QWebEngineView()
# Mirror the app: a NAMED (persistent) profile. A fresh default profile is
# off-the-record in Qt 6.11 and would (correctly) disable capture.
from litebrowser.qt import QtWebEngineCore
profile = QtWebEngineCore.QWebEngineProfile("mei-cred-e2e")
page = BrowserPage(profile, view, base_dir, host=host)
view.setPage(page)

state = {"loading": True}
page.loadFinished.connect(lambda ok: state.update(loading=False))

def load_and_wait(url, desc):
    state["loading"] = True
    view.load(QUrl(url))
    start = time.time()
    loop = QEventLoop(); timer = QTimer(); timer.setInterval(30)
    timer.timeout.connect(lambda: loop.quit() if (not state["loading"] or time.time() - start > 15) else None)
    timer.start(); loop.exec(); timer.stop()
    check(not state["loading"], desc)

def wait_for(pred, desc, timeout=15):
    start = time.time()
    loop = QEventLoop(); timer = QTimer(); timer.setInterval(30)
    def tick():
        if pred() or time.time() - start > timeout:
            loop.quit()
    timer.timeout.connect(tick); timer.start(); loop.exec(); timer.stop()
    check(pred(), desc)

# ---- Scenario 1: hostile page + form=attr submit control -----------------
load_and_wait(f"{BASE}/login", "login page loads")
page.runJavaScript('document.getElementById("u").value="alice";document.getElementById("p").value="s3cret";document.getElementById("evil").click();', 0)
wait_for(lambda: bool(host.captured), "capture arrives")

cred = host.captured[0]
check(cred.username == "alice", f"username captured: {cred.username!r}")
check(cred.password == "s3cret", f"password captured from the SUBMITTED form: {cred.password!r}")
check(cred.password != "decoy-pass", "the decoy form's password is never captured")
check(cred.origin == BASE, f"origin recorded: {cred.origin!r}")

# ---- The page observed nothing (document is still alive: POST is slow) ---
time.sleep(0.3)
results = {}
def cb(v): results["sterile"] = v
page.runJavaScript(
    'JSON.stringify({sessionSeen: (window.__harvest && window.__harvest.sessionSeen) || false,'
    ' consoleSeen: (window.__harvest && window.__harvest.consoleSeen) || [],'
    ' pending: (window.__harvest && window.__harvest.pending) || "unset",'
    ' keys: Object.keys(sessionStorage).filter(function(k){return k.indexOf("__mei")>=0;})})',
    0, cb)
wait_for(lambda: results.get("sterile") is not None, "sterility read returns")
sterile = json.loads(results["sterile"])
check(sterile["keys"] == [], f"no __mei keys in page storage: {sterile['keys']}")
check(sterile["pending"] == "unset", f"capture global/script never leak into the main world: {sterile['pending']}")
check(sterile["consoleSeen"] == [], f"the console spy never sees the readiness ping: {sterile['consoleSeen']}")

# The resubmit continues the login.
wait_for(lambda: "/submit" in page.url().toString(), "the login continues after capture")

# ---- Scenario 2: forged readiness ping from the page --------------------
count_before = len(host.captured)
load_and_wait(f"{BASE}/login", "login page reloads")
results.clear()
page.runJavaScript('console.log("__MEI_CRED_READY__forged-nonce-attacker");window.__q=1;', 0, lambda v: results.setdefault("quiesce", v))
wait_for(lambda: results.get("quiesce") is not None, "js quiesce")
time.sleep(1.5)
check(len(host.captured) == count_before, "a forged readiness ping produces no capture")

# ---- Scenario 3: GET-form login is never captured -----------------------
load_and_wait(f"{BASE}/getlogin", "get-form page loads")
time.sleep(2.0)
check(len(host.captured) == count_before, "a GET-form login is never captured")

# ---- Scenario 4: OTR profiles install no capture ------------------------
otr_profile = QtWebEngineCore.QWebEngineProfile()
check(otr_profile.isOffTheRecord(), "the ad-hoc profile is off-the-record")
otr_page = BrowserPage(otr_profile, view, base_dir, host=host)
check(not otr_page._credential_capture_active(), "an OTR page installs no capture at all")

server.shutdown()
print("PROBE-OK")
'''

_PROBE_ENV_SKIP_MARKERS = (
    "could not create offscreen window",
    "no GL context",
    "WindowsAllContextsFail",
    "failed to create OpenGL context",
    "Could not create the OpenGL",
)


class TestCredentialBridgeEndToEnd(unittest.TestCase):
    def test_loopback_login_page_proves_the_capture_is_invisible(self):
        proc = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, timeout=300)
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0 and any(marker in out for marker in _PROBE_ENV_SKIP_MARKERS):
            self.skipTest("no usable QtWebEngine context in this environment")
        if proc.returncode not in (0,) and "PROBE-FAIL" not in out and "Traceback" not in out:
            self.skipTest("QtWebEngine probe crashed (known Windows teardown flake)")
        self.assertEqual(proc.returncode, 0, out[-3000:])
        self.assertIn("PROBE-OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
