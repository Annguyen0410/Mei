"""Google account, web profile, and host compatibility mixins (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
import os
from urllib.parse import urlparse

COMPATIBILITY_HOSTS = (
    "accounts.google.com",
    "claude.ai",
    "chatgpt.com",
    "copilot.microsoft.com",
    "gemini.google.com",
    "perplexity.ai",
)

from litebrowser.qt import QtCore, QtWidgets, QtWebEngineCore, QtWebEngineWidgets

QUrl = QtCore.QUrl
QInputDialog = QtWidgets.QInputDialog
QMessageBox = QtWidgets.QMessageBox

from litebrowser.services import (google_auth)
from litebrowser.core import app_paths, prefs
from litebrowser.ui.personal_support import (_log)
QWebEngineProfile = getattr(QtWebEngineWidgets, "QWebEngineProfile", None) or QtWebEngineCore.QWebEngineProfile
QWebEngineSettings = getattr(QtWebEngineWidgets, "QWebEngineSettings", None) or QtWebEngineCore.QWebEngineSettings


class ProfileMixin:
    """Google OAuth, web profile configuration, and site compatibility."""

    def configure_google_oauth_client_id(self):
        current = prefs.get_google_oauth_client_id(self.base_dir) or os.environ.get("LITEBROWSER_GOOGLE_CLIENT_ID", "")
        text, ok = QInputDialog.getText(
            self,
            "Google OAuth Client ID",
            "Paste your Google OAuth Desktop Client ID "
            "(must be a 'Desktop app' type in Google Cloud Console, "
            "ends with .apps.googleusercontent.com):",
            text=current,
        )
        if not ok:
            return
        cid = (text or "").strip()
        prefs.set_google_oauth_client_id(self.base_dir, cid)

        bad_format_hint = ""
        if cid and not cid.endswith(".apps.googleusercontent.com"):
            bad_format_hint = (
                "\n\nNote: this Client ID does not end with '.apps.googleusercontent.com'  "
                "you may have pasted a client_secret by mistake or copied incompletely. Double-check it in Google Cloud Console."
            )

        QMessageBox.information(
            self,
            "Google OAuth",
            "Client ID saved."
            "\n\nMei uses the Device Code flow to sign in to Google  "
            "you only need a Client ID, no Redirect URI configuration."
            f"\n\n{bad_format_hint}",
        )

    def test_google_oauth_configuration(self):
        """Check if the Google OAuth client ID looks valid."""
        client_id = prefs.get_google_oauth_client_id(self.base_dir) or os.environ.get("LITEBROWSER_GOOGLE_CLIENT_ID", "")
        lines = []
        if not client_id:
            lines.append("No Client ID set. Use 'Configure OAuth Client ID' to add one.")
        elif not client_id.endswith(".apps.googleusercontent.com"):
            lines.append(
                f"Invalid Client ID: '{client_id[:30]}'"
                "\n   It must end with .apps.googleusercontent.com "
                "('Desktop app' type in Google Cloud Console)."
            )
        else:
            lines.append(f"Client ID looks valid: {client_id[:30]}")
            lines.append("\nMei uses Device Code flow (no Redirect URI needed).")
        QMessageBox.information(self, "Google OAuth check", "\n".join(lines))

    def start_google_oauth_sign_in(self):
        if self._google_auth_running:
            QMessageBox.information(self, "Google OAuth", "Sign-in already in progress.")
            return
        client_id = prefs.get_google_oauth_client_id(self.base_dir) or os.environ.get("LITEBROWSER_GOOGLE_CLIENT_ID", "")
        if not client_id:
            self.configure_google_oauth_client_id()
            client_id = prefs.get_google_oauth_client_id(self.base_dir) or os.environ.get("LITEBROWSER_GOOGLE_CLIENT_ID", "")
            if not client_id:
                return
        self._google_auth_running = True
        self._google_client_id = client_id
        future = self._executor.submit(google_auth.request_device_code, client_id)
        future.add_done_callback(lambda done: self._worker_relay.post(lambda: self._on_device_code_ready(done)))

    def _on_device_code_ready(self, future):
        try:
            device = future.result()
        except google_auth.GoogleAuthError as exc:
            self._google_auth_running = False
            QMessageBox.warning(self, "Google OAuth", str(exc))
            return
        except Exception as exc:
            self._google_auth_running = False
            QMessageBox.warning(self, "Google OAuth", f"Error:\n{exc}")
            return
        verification_url = device.get("verification_url", "https://www.google.com/device")
        user_code = device.get("user_code", "")
        minutes = int(device.get("expires_in", 1800) or 1800) // 60
        QMessageBox.information(
            self,
            "Google Sign-In — Device Code",
            "Step 1: Open this URL in any browser (Chrome, Edge, phone):\n"
            f"    {verification_url}\n\n"
            "Step 2: Enter this code when prompted:\n"
            f"    {user_code}\n\n"
            "Step 3: Sign in to your Google account.\n\n"
            "Mei will detect when you've completed sign-in.\n"
            f"Code expires in {minutes} minutes.",
        )
        future = self._executor.submit(google_auth.poll_device_token, self._google_client_id or "", device)
        future.add_done_callback(lambda done: self._worker_relay.post(lambda: self._finish_google_auth(done)))

    def _finish_google_auth(self, future):
        self._google_auth_running = False
        try:
            result = future.result()
        except google_auth.GoogleAuthError as exc:
            QMessageBox.warning(self, "Google OAuth", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "Google OAuth", f"Error:\n{exc}")
            return
        if result:
            prefs.set_google_account(self.base_dir, result.get("account", {}))
            prefs.set_google_token_cache(self.base_dir, result.get("tokens", {}))
            account = result.get("account", {})
            label = account.get("email") or account.get("name") or "Google account"
            QMessageBox.information(self, "Google OAuth", f"Signed in as {label}.")

    def show_google_account_status(self):
        account = prefs.get_google_account(self.base_dir)
        if not account:
            QMessageBox.information(self, "Google account", "Mei is not signed in to a Google account.")
            return
        label = account.get("name") or "(no name)"
        email = account.get("email") or "(no email)"
        verified = "Yes" if account.get("email_verified") else "No"
        QMessageBox.information(
            self,
            "Google account",
            f"Name: {label}\nEmail: {email}\nEmail verified: {verified}",
        )

    def sign_out_google_account(self):
        prefs.clear_google_account(self.base_dir)
        QMessageBox.information(self, "Google account", "Cleared the saved Google account from this profile.")

    @staticmethod
    def _build_clean_ua(profile):
        """The UA Mei sends: real Chromium version, honest product name.

        The old builder stripped ``QtWebEngine`` and returned a plain
        ``Chrome/<n>.0.0.0`` string, i.e. it claimed to be Google Chrome. It now
        names Mei and keeps the engine's real major version (see
        ``browser/engine_identity.py``). If the version cannot be read the
        ``Chrome/`` token is omitted rather than guessed.
        """
        from litebrowser.browser import engine_identity

        return engine_identity.build_user_agent(profile)

    def _shell_slot(self):
        slot = (getattr(self, "_window_slot_hint", "") or "").strip()
        return slot if slot in ("primary", "secondary") else "shared"

    def on_local_content_blocked(self, url):
        """A ``file://`` page outside Mei's trusted folders was refused.

        The browsing profile leaves network access on for local content because
        the bundled chain apps need it, so an arbitrary downloaded page must not
        load by default. The user can still open it, explicitly and once.
        """
        msg = QMessageBox(self)
        msg.setWindowTitle("Local file blocked")
        msg.setText(
            "%s\n\nThis local file is outside Mei's own web_support folder. Local "
            "pages can reach the network, so Mei does not open untrusted ones "
            "by default." % url
        )
        msg.setInformativeText("Allow untrusted local files from now on?")
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.No)

        def _open(_checked=False):
            prefs.set_allow_untrusted_local_files(self.base_dir, True)
            try:
                self.tab_manager.add_tab(QUrl(url), "Local file", is_active=True)
            except Exception as exc:
                _log.warning("could not open the local file in a new tab: %s", exc)

        msg.button(QMessageBox.Yes).clicked.connect(_open)
        # Non-modal: an exec_() here would block the renderer IPC same as the
        # permission prompt did in v6.4.
        msg.setModal(False)
        msg.show()

    def _configure_web_profile(self, profile, off_the_record=False):
        data_path = app_paths.browser_data_path(self.base_dir)
        slot = self._shell_slot()
        slot_dir = os.path.join(data_path, slot)
        os.makedirs(slot_dir, exist_ok=True)
        chrome_ua = self._build_clean_ua(profile)
        profile.setHttpUserAgent(chrome_ua)
        # Keep the engine's real identity available to diagnostics and to the
        # request interceptor; the UA above never invents a Chromium build.
        try:
            self._engine_user_agent = chrome_ua
        except Exception as exc:
            _log.debug("could not read the engine user agent: %s", exc)
        if hasattr(profile, "setHttpAcceptLanguage"):
            # A hard-coded header made Mei claim en-US to every site no matter
            # who was using it. The stored value is validated before it reaches
            # the header (prefs._clean_accept_language), so it cannot inject one.
            profile.setHttpAcceptLanguage(prefs.get_accept_language(self.base_dir))
        if off_the_record:
            profile.setPersistentCookiesPolicy(QWebEngineProfile.NoPersistentCookies)
            if hasattr(profile, "setHttpCacheType"):
                profile.setHttpCacheType(QWebEngineProfile.MemoryHttpCache)
        else:
            profile.setPersistentStoragePath(slot_dir)
            cache_path = os.path.join(slot_dir, "Cache")
            try:
                os.makedirs(cache_path, exist_ok=True)
                profile.setCachePath(cache_path)
            except Exception as exc:
                print("Warning: failed to initialize disk cache, falling back to memory cache:", exc)
                if hasattr(profile, "setHttpCacheType"):
                    profile.setHttpCacheType(QWebEngineProfile.MemoryHttpCache)
            profile.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
        # The private flag is bound per profile: an off-the-record download must
        # not be written to the profile's download list or activity history.
        profile.downloadRequested.connect(
            lambda request, private=off_the_record: self.handle_download_request(request, private=private)
        )
        settings = profile.settings()
        settings.setAttribute(QWebEngineSettings.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, True)
        # Needed by the bundled chain apps, which are real file:// pages calling
        # their deployed APIs, and Qt cannot scope the switch to one origin. The
        # defence is the door, not the switch: BrowserPage.acceptNavigationRequest
        # refuses untrusted local documents before they load (see
        # browser/local_content_policy.py). Never widen FileUrls as well.
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, False)
        settings.setAttribute(QWebEngineSettings.XSSAuditingEnabled, False)
        settings.setAttribute(QWebEngineSettings.AllowRunningInsecureContent, False)
        # NPAPI-style plug-ins are legacy and keep unnecessary helpers alive.
        settings.setAttribute(QWebEngineSettings.PluginsEnabled, False)
        settings.setAttribute(QWebEngineSettings.ScrollAnimatorEnabled, False)
        settings.setAttribute(QWebEngineSettings.AutoLoadImages, not prefs.get_browser_data_saver(self.base_dir))
        settings.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.ErrorPageEnabled, True)
        settings.setAttribute(QWebEngineSettings.FocusOnNavigationEnabled, True)
        settings.setAttribute(QWebEngineSettings.FullScreenSupportEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebGLEnabled, not prefs.get_disable_webgl(self.base_dir))
        if hasattr(QWebEngineSettings, "Accelerated2dCanvasEnabled"):
            # Canvas-heavy local apps (LinkLumina) paint much smoother on the GPU.
            settings.setAttribute(QWebEngineSettings.Accelerated2dCanvasEnabled, True)
        if hasattr(QWebEngineSettings, "DnsPrefetchEnabled"):
            # Warm DNS lookups reduce the perceived lag when a site first opens.
            settings.setAttribute(QWebEngineSettings.DnsPrefetchEnabled, True)
        if hasattr(QWebEngineSettings, "PlaybackRequiresUserGesture"):
            # Background tabs should never wake a renderer simply to autoplay.
            settings.setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, True)
        if hasattr(QWebEngineSettings, "ServiceWorkersEnabled"):
            settings.setAttribute(QWebEngineSettings.ServiceWorkersEnabled, True)
        if hasattr(QWebEngineSettings, "NavigateOnDropEnabled"):
            settings.setAttribute(QWebEngineSettings.NavigateOnDropEnabled, True)
        if hasattr(profile, "setHttpCacheMaximumSize"):
            # Keep cache useful without allowing two shell windows to reserve a
            # large chunk of memory/disk for speculative page data.
            profile.setHttpCacheMaximumSize(64 * 1024 * 1024)
        if hasattr(QWebEngineSettings, "HyperlinkAuditingEnabled"):
            settings.setAttribute(QWebEngineSettings.HyperlinkAuditingEnabled, False)

    def get_profile_for_url(self, qurl=None, is_incognito=False):
        return self.profile

    def _host_from_url(self, value) -> str:
        try:
            if isinstance(value, QUrl):
                return (value.host() or "").lower()
            return (urlparse(value).netloc or "").lower()
        except Exception:
            return ""

    def is_compatibility_host(self, value) -> bool:
        host = self._host_from_url(value)
        return any(host == item or host.endswith("." + item) for item in COMPATIBILITY_HOSTS)

    def _should_preserve_site_native_ui(self, value) -> bool:
        host = self._host_from_url(value)
        if not host:
            return False
        native_ui_hosts = (
            "accounts.google.com",
            "gemini.google.com",
            "google.com",
            "www.google.com",
            "youtube.com",
            "www.youtube.com",
            "bing.com",
            "www.bing.com",
        )
        return any(host == item or host.endswith("." + item) for item in native_ui_hosts)
