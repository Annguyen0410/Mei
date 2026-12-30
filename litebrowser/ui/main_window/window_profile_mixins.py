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
from litebrowser.ui.notices import InlineNotice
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
            "\n\nMei signs in through your system browser with OAuth PKCE loopback "
            "(and falls back to a device code if loopback is unavailable). "
            "You only need a Desktop-app Client ID."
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
            lines.append("\nMei uses OAuth PKCE loopback via the system browser (device-code fallback).")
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
        self._google_auth_mode = "loopback"
        future = self._executor.submit(google_auth.sign_in_via_loopback, client_id)
        future.add_done_callback(lambda done: self._worker_relay.post(lambda: self._finish_google_auth(done)))

    def _start_device_code_sign_in(self):
        """Fallback when the loopback PKCE listener cannot start."""
        self._google_auth_mode = "device"
        future = self._executor.submit(google_auth.request_device_code, self._google_client_id or "")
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
        except google_auth.GoogleAuthDenied as exc:
            QMessageBox.warning(self, "Google OAuth", str(exc))
            return
        except google_auth.GoogleAuthError as exc:
            if getattr(self, "_google_auth_mode", "") == "loopback":
                answer = QMessageBox.question(
                    self,
                    "Google OAuth",
                    f"Browser sign-in could not start:\n{exc}\n\nUse the device-code fallback instead?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if answer == QMessageBox.Yes:
                    self._google_auth_running = True
                    self._start_device_code_sign_in()
                return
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
        load by default. The refusal is explained by a non-modal inline notice
        at the top of the page content — never a modal box over the whole
        window — and either verb is remembered for this session. Esc just
        dismisses the notice and keeps the file closed.
        """
        choice = getattr(self, "_local_file_choice", "")
        if choice == "allow":
            self._open_local_file(url)
            return
        if choice == "keep-closed":
            return

        local_path = url
        name = url
        try:
            local_path = QUrl(url).toLocalFile() or url
            name = os.path.basename(local_path.replace("\\", "/")) or url
        except Exception:  # noqa: BLE001 - display only: keep the raw string
            pass

        previous = getattr(self, "_local_file_notice", None)
        if previous is not None:
            previous.dismiss()
        notice = InlineNotice(
            "Mei kept this local file closed. Files outside your Mei folder can reach the network.",
            name,
            local_path,
            "Keep closed",
            "Allow files like this",
            on_primary=self._keep_local_files_closed,
            on_secondary=lambda: self._allow_local_files(url),
            base_dir=self.base_dir,
            parent=self.content_widget,
        )
        self._local_file_notice = notice
        # Anchored to the top of the page content: laid out, never overlapping.
        self.content_layout.insertWidget(0, notice)
        notice.show()

    def _keep_local_files_closed(self):
        """The safe verb: files stay closed — and stop asking this session."""
        self._local_file_notice = None
        self._local_file_choice = "keep-closed"

    def _allow_local_files(self, url):
        """Opt in to untrusted local files for this session only, then open."""
        self._local_file_notice = None
        self._local_file_choice = "allow"
        self._session_allow_untrusted_local = True
        self._open_local_file(url)

    def _open_local_file(self, url):
        try:
            self.tab_manager.add_tab(QUrl(url), "Local file", is_active=True)
        except Exception as exc:
            _log.warning("could not open the local file in a new tab: %s", exc)

    @property
    def session_allows_untrusted_local(self):
        """Session-scoped opt-in the navigation gate reads (``browser_page``).

        The old prompt persisted the allow answer forever via prefs; the
        notice answers only until Mei closes.
        """
        return bool(getattr(self, "_session_allow_untrusted_local", False))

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
        if hasattr(QWebEngineSettings, "WebRTCPublicInterfacesOnly"):
            try:
                settings.setAttribute(
                    QWebEngineSettings.WebRTCPublicInterfacesOnly,
                    bool(prefs.get_webrtc_public_only(self.base_dir)),
                )
            except Exception as exc:
                _log.debug("could not apply the WebRTC interface policy: %s", exc)
        try:
            spell_on = bool(prefs.get_web_spellcheck_enabled(self.base_dir))
            if hasattr(profile, "setSpellCheckEnabled"):
                profile.setSpellCheckEnabled(spell_on)
            if spell_on and hasattr(profile, "setSpellCheckLanguages"):
                profile.setSpellCheckLanguages(["en-US"])
        except Exception as exc:
            _log.debug("could not configure the spell checker: %s", exc)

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
