"""Chrome/Edge import service: discovery, parsers, and canonical-store merges."""
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from litebrowser.core import prefs
from litebrowser.services import browser_import, password_manager

CHROMIUM_OFFSET = 11_644_473_600


def _chromium_micros(unix_seconds):
    return (unix_seconds + CHROMIUM_OFFSET) * 1_000_000


def _create_history_db(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            CREATE TABLE urls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url LONGVARCHAR,
                title LONGVARCHAR,
                visit_count INTEGER DEFAULT 0 NOT NULL,
                typed_count INTEGER DEFAULT 0 NOT NULL,
                last_visit_time INTEGER NOT NULL,
                hidden INTEGER DEFAULT 0 NOT NULL
            )
            """
        )
        conn.executemany(
            "INSERT INTO urls (url, title, visit_count, typed_count, last_visit_time, hidden) "
            "VALUES (?, ?, 1, 0, ?, 0)",
            rows,
        )
        conn.commit()
    finally:
        conn.close()


class TestProfileDiscovery(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.local = os.path.join(self._tmp.name, "LocalAppData")
        self.chrome_ud = os.path.join(self.local, "Google", "Chrome", "User Data")
        self.edge_ud = os.path.join(self.local, "Microsoft", "Edge", "User Data")

    def tearDown(self):
        self._tmp.cleanup()

    def _profile(self, user_data, folder, marker="Bookmarks", display_name=None):
        path = os.path.join(user_data, folder)
        os.makedirs(path, exist_ok=True)
        if marker:
            with open(os.path.join(path, marker), "w", encoding="utf-8") as f:
                f.write("x")
        if display_name is not None:
            with open(os.path.join(path, "Preferences"), "w", encoding="utf-8") as f:
                json.dump({"profile": {"name": display_name}}, f)
        return path

    def test_user_data_dirs_only_existing_with_injected_base(self):
        self.assertEqual(browser_import.chromium_user_data_dirs(self.local), [])
        os.makedirs(self.chrome_ud, exist_ok=True)
        self.assertEqual(
            browser_import.chromium_user_data_dirs(self.local),
            [("Chrome", self.chrome_ud)],
        )
        os.makedirs(self.edge_ud, exist_ok=True)
        self.assertEqual(
            browser_import.chromium_user_data_dirs(self.local),
            [("Chrome", self.chrome_ud), ("Edge", self.edge_ud)],
        )

    def test_list_profiles_sorted_numeric_with_preferences_names(self):
        default = self._profile(self.chrome_ud, "Default", "History", "Work")
        profile1 = self._profile(self.chrome_ud, "Profile 1", "Bookmarks", "Play")
        profile2 = self._profile(self.chrome_ud, "Profile 2", "Login Data", None)
        profile10 = self._profile(self.chrome_ud, "Profile 10", "History", "Ten")
        # Non-profile folders are ignored even when they hold data.
        self._profile(self.chrome_ud, "Guest Profile", "Bookmarks", "Guest")
        self._profile(self.chrome_ud, "System Profile", "History", "System")
        # Empty profile folder is ignored.
        os.makedirs(os.path.join(self.chrome_ud, "Profile 3"), exist_ok=True)
        # Broken Preferences falls back to the folder name.
        broken = self._profile(self.chrome_ud, "Profile 4", "Bookmarks", None)
        with open(os.path.join(broken, "Preferences"), "w", encoding="utf-8") as f:
            f.write("{not json")

        profiles = browser_import.list_profiles(self.chrome_ud, "Chrome")
        self.assertEqual(
            profiles,
            [
                {"browser": "Chrome", "name": "Work", "path": default},
                {"browser": "Chrome", "name": "Play", "path": profile1},
                {"browser": "Chrome", "name": "Profile 2", "path": profile2},
                {"browser": "Chrome", "name": "Profile 4", "path": broken},
                {"browser": "Chrome", "name": "Ten", "path": profile10},
            ],
        )
        self.assertEqual(browser_import.list_profiles(os.path.join(self.local, "nope")), [])

    def test_find_profile_paths_across_browsers(self):
        chrome_default = self._profile(self.chrome_ud, "Default", "Bookmarks", "Chrome Work")
        edge_default = self._profile(self.edge_ud, "Default", "History", "Edge Work")
        edge_p1 = self._profile(self.edge_ud, "Profile 1", "Bookmarks", "Edge Play")
        profiles = browser_import.find_profile_paths(self.local)
        self.assertEqual(
            profiles,
            [
                {"browser": "Chrome", "name": "Chrome Work", "path": chrome_default},
                {"browser": "Edge", "name": "Edge Work", "path": edge_default},
                {"browser": "Edge", "name": "Edge Play", "path": edge_p1},
            ],
        )

    def test_default_path_helpers(self):
        profile = os.path.join(self.local, "Profile")
        self.assertEqual(
            browser_import.default_chromium_bookmarks_path(profile),
            os.path.join(profile, "Bookmarks"),
        )
        self.assertEqual(
            browser_import.default_chromium_history_path(profile),
            os.path.join(profile, "History"),
        )
        self.assertEqual(
            browser_import.default_chromium_login_data_path(profile),
            os.path.join(profile, "Login Data"),
        )


class TestBookmarks(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.base = prefs.ensure_profile_layout(os.path.join(self.root, "mei-profile"))
        self.profile_dir = os.path.join(self.root, "chromium-profile")
        os.makedirs(self.profile_dir, exist_ok=True)
        self.bookmarks_path = os.path.join(self.profile_dir, "Bookmarks")

    def tearDown(self):
        self._tmp.cleanup()

    def _write_bookmarks(self, payload):
        with open(self.bookmarks_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)

    def test_parse_nested_roots_filters_and_title_fallback(self):
        self._write_bookmarks(
            {
                "roots": {
                    "bookmark_bar": {
                        "type": "folder",
                        "children": [
                            {"type": "url", "title": "Example", "url": "https://example.com/"},
                            {"type": "url", "title": "", "url": "http://no-title.test/"},
                            {"type": "url", "title": "Script", "url": "javascript:alert(1)"},
                            {"type": "url", "title": "Chrome", "url": "chrome://settings"},
                            {"type": "url", "title": "Placeholder", "url": "https://..."},
                            {"type": "url", "title": "No URL"},
                            {"type": "url", "url": "https://not-a-string-title.test/", "title": 7},
                            "not-a-dict",
                            {
                                "type": "folder",
                                "title": "Nested",
                                "children": [
                                    {
                                        "type": "url",
                                        "title": "Nested HTTPS",
                                        "url": "https://nested.example/path?q=1",
                                    },
                                    {
                                        "type": "folder",
                                        "children": [
                                            {
                                                "type": "url",
                                                "title": "Deep",
                                                "url": "https://deep.example/",
                                            }
                                        ],
                                    },
                                ],
                            },
                        ],
                    },
                    "other": {
                        "type": "folder",
                        "children": [
                            {"type": "url", "title": "Other", "url": "https://other.example/"}
                        ],
                    },
                    "synced": {
                        "type": "folder",
                        "children": [
                            {"type": "url", "title": "Synced", "url": "http://synced.example/"}
                        ],
                    },
                }
            }
        )
        entries = browser_import.parse_chromium_bookmarks(self.bookmarks_path)
        self.assertEqual(
            entries,
            [
                {"title": "Example", "url": "https://example.com/"},
                {"title": "http://no-title.test/", "url": "http://no-title.test/"},
                {"title": "https://not-a-string-title.test/", "url": "https://not-a-string-title.test/"},
                {"title": "Nested HTTPS", "url": "https://nested.example/path?q=1"},
                {"title": "Deep", "url": "https://deep.example/"},
                {"title": "Other", "url": "https://other.example/"},
                {"title": "Synced", "url": "http://synced.example/"},
            ],
        )

    def test_parse_accepts_path_object_and_rejects_bad_input(self):
        self._write_bookmarks({"roots": {"bookmark_bar": {"children": []}}})
        from pathlib import Path

        self.assertEqual(browser_import.parse_chromium_bookmarks(Path(self.bookmarks_path)), [])
        with self.assertRaises(ValueError):
            browser_import.parse_chromium_bookmarks(os.path.join(self.profile_dir, "Missing"))
        with open(self.bookmarks_path, "w", encoding="utf-8") as f:
            f.write("{broken")
        with self.assertRaises(ValueError):
            browser_import.parse_chromium_bookmarks(self.bookmarks_path)

    def test_parse_enforces_size_cap(self):
        self._write_bookmarks({"roots": {"bookmark_bar": {"children": []}}})
        with mock.patch.object(browser_import, "MAX_BOOKMARK_FILE_BYTES", 1):
            with self.assertRaises(ValueError):
                browser_import.parse_chromium_bookmarks(self.bookmarks_path)

    def test_import_dedupes_existing_and_batch(self):
        prefs.save_bookmarks(
            self.base,
            [
                {"title": "Existing", "url": "https://existing.example/"},
                {"title": "Keep", "url": "http://keep.example/"},
            ],
        )
        entries = [
            {"title": "Dup existing", "url": "https://existing.example/"},
            {"title": "New", "url": "https://new.example/"},
            {"title": "New dup", "url": "https://new.example/"},
            {"title": "", "url": "http://fallback.example/"},
            {"title": "Bad", "url": "javascript:alert(1)"},
            {"title": "Bad2", "url": "chrome://settings"},
            {"title": "Bad3", "url": "file:///C:/secret.txt"},
            "not-a-dict",
        ]
        added = browser_import.import_bookmarks(self.base, entries)
        self.assertEqual(added, 2)
        stored = prefs.load_bookmarks(self.base)
        self.assertEqual(
            stored,
            [
                {"title": "Existing", "url": "https://existing.example/"},
                {"title": "Keep", "url": "http://keep.example/"},
                {"title": "New", "url": "https://new.example/"},
                {"title": "http://fallback.example/", "url": "http://fallback.example/"},
            ],
        )
        # Existing entries are untouched and re-import adds nothing.
        self.assertEqual(browser_import.import_bookmarks(self.base, entries), 0)
        self.assertEqual(prefs.load_bookmarks(self.base), stored)


class TestHistory(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.base = prefs.ensure_profile_layout(os.path.join(self.root, "mei-profile"))
        self.profile_dir = os.path.join(self.root, "chromium-profile")
        os.makedirs(self.profile_dir, exist_ok=True)
        self.history_path = os.path.join(self.profile_dir, "History")

    def tearDown(self):
        self._tmp.cleanup()

    def _write_history(self, rows):
        _create_history_db(self.history_path, rows)

    def test_epoch_conversion_and_guards(self):
        self.assertEqual(browser_import.chromium_time_to_unix(_chromium_micros(1_700_000_000)), 1_700_000_000)
        self.assertEqual(browser_import.chromium_time_to_unix(0), 0)
        self.assertEqual(browser_import.chromium_time_to_unix(-1), 0)
        self.assertEqual(browser_import.chromium_time_to_unix(1), 0)
        self.assertEqual(browser_import.chromium_time_to_unix(9_000_000_000_000_000_000), 0)
        self.assertEqual(browser_import.chromium_time_to_unix(None), 0)
        self.assertEqual(browser_import.chromium_time_to_unix("abc"), 0)

    def test_parse_filters_http_newest_first_and_converts(self):
        self._write_history(
            [
                ("https://a.example/", "A", _chromium_micros(1_700_000_000)),
                ("http://b.example/", "", _chromium_micros(1_700_000_100)),
                ("https://newest.example/", "Newest", _chromium_micros(1_700_000_200)),
                ("https://negative.example/", "Negative", -5),
                ("https://absurd.example/", "Absurd", 9_000_000_000_000_000_000),
                ("javascript:alert(1)", "Script", _chromium_micros(1_700_000_300)),
                ("chrome://settings", "Settings", _chromium_micros(1_700_000_400)),
                ("file:///C:/secret.txt", "File", _chromium_micros(1_700_000_500)),
            ]
        )
        entries = browser_import.parse_chromium_history(self.history_path)
        by_url = {entry["url"]: entry for entry in entries}
        self.assertEqual(
            set(by_url),
            {
                "https://a.example/",
                "http://b.example/",
                "https://newest.example/",
                "https://negative.example/",
                "https://absurd.example/",
            },
        )
        self.assertEqual(by_url["https://newest.example/"], {"url": "https://newest.example/", "title": "Newest", "visited_at": 1_700_000_200})
        self.assertEqual(by_url["http://b.example/"]["title"], "http://b.example/")
        self.assertEqual(by_url["http://b.example/"]["visited_at"], 1_700_000_100)
        self.assertEqual(by_url["https://a.example/"]["visited_at"], 1_700_000_000)
        self.assertEqual(by_url["https://negative.example/"]["visited_at"], 0)
        self.assertEqual(by_url["https://absurd.example/"]["visited_at"], 0)

    def test_parse_limit_newest_http_only(self):
        self._write_history(
            [
                ("https://a.example/", "A", _chromium_micros(1_700_000_000)),
                ("https://b.example/", "B", _chromium_micros(1_700_000_100)),
                ("https://c.example/", "C", _chromium_micros(1_700_000_200)),
                ("chrome://settings", "Settings", _chromium_micros(1_700_000_300)),
            ]
        )
        entries = browser_import.parse_chromium_history(self.history_path, limit=2)
        self.assertEqual([entry["url"] for entry in entries], ["https://c.example/", "https://b.example/"])
        self.assertEqual(browser_import.parse_chromium_history(self.history_path, limit=0), [])

    def test_parse_reads_locked_wal_database_without_temp_leaks(self):
        # Put the DB in WAL mode and keep a writer connection open with
        # committed rows still living only in the -wal file.
        conn = sqlite3.connect(self.history_path)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE urls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url LONGVARCHAR,
                    title LONGVARCHAR,
                    visit_count INTEGER DEFAULT 0 NOT NULL,
                    typed_count INTEGER DEFAULT 0 NOT NULL,
                    last_visit_time INTEGER NOT NULL,
                    hidden INTEGER DEFAULT 0 NOT NULL
                )
                """
            )
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute(
                "INSERT INTO urls (url, title, last_visit_time) VALUES (?, ?, ?)",
                ("https://wal.example/", "From WAL", _chromium_micros(1_700_000_000)),
            )
            conn.commit()
            self.assertTrue(os.path.isfile(self.history_path + "-wal"))

            temp_root = tempfile.gettempdir()
            prefix = "mei-chromium-history-"
            before = {name for name in os.listdir(temp_root) if name.startswith(prefix)}
            entries = browser_import.parse_chromium_history(self.history_path)
            after = {name for name in os.listdir(temp_root) if name.startswith(prefix)}
        finally:
            conn.close()

        self.assertEqual(
            entries,
            [{"url": "https://wal.example/", "title": "From WAL", "visited_at": 1_700_000_000}],
        )
        self.assertEqual(after, before)

    def test_parse_missing_corrupt_and_temp_cleanup(self):
        with self.assertRaises(ValueError):
            browser_import.parse_chromium_history(os.path.join(self.profile_dir, "Missing"))
        with open(self.history_path, "wb") as f:
            f.write(b"this is not a sqlite database" * 100)
        temp_root = tempfile.gettempdir()
        prefix = "mei-chromium-history-"
        before = {name for name in os.listdir(temp_root) if name.startswith(prefix)}
        self.assertEqual(browser_import.parse_chromium_history(self.history_path), [])
        after = {name for name in os.listdir(temp_root) if name.startswith(prefix)}
        self.assertEqual(after, before)

    def test_import_merges_dedupes_keeps_newest_and_existing_non_http(self):
        prefs.save_history_entries(
            self.base,
            [
                (1_000, "https://existing.example/"),
                (2_000, "file:///local-file.html"),
            ],
        )
        entries = [
            {"url": "https://existing.example/", "title": "old", "visited_at": 1_500},
            {"url": "https://existing.example/", "title": "new", "visited_at": 3_000},
            {"url": "https://new.example/", "title": "New", "visited_at": 2_500},
            {"url": "http://old.example/", "title": "Old", "visited_at": 4_000},
            {"url": "javascript:alert(1)", "title": "Script", "visited_at": 9_999},
            {"url": "chrome://settings", "title": "Settings", "visited_at": 9_999},
            {"url": "ftp://ftp.example/", "title": "FTP", "visited_at": 9_999},
        ]
        added = browser_import.import_history(self.base, entries)
        self.assertEqual(added, 2)
        self.assertEqual(
            prefs.load_history_entries(self.base),
            [
                (2_000, "file:///local-file.html"),
                (2_500, "https://new.example/"),
                (3_000, "https://existing.example/"),
                (4_000, "http://old.example/"),
            ],
        )
        with open(prefs.history_path(self.base), "r", encoding="utf-8") as f:
            self.assertEqual(
                f.read().splitlines(),
                [
                    "2000\tfile:///local-file.html",
                    "2500\thttps://new.example/",
                    "3000\thttps://existing.example/",
                    "4000\thttp://old.example/",
                ],
            )
        # Same batch again adds nothing and leaves the file untouched.
        self.assertEqual(browser_import.import_history(self.base, entries), 0)
        self.assertEqual(len(prefs.load_history_entries(self.base)), 4)

    def test_import_caps_to_newest_entries(self):
        prefs.save_history_entries(
            self.base,
            [
                (1_000, "https://e1.example/"),
                (2_000, "https://e2.example/"),
            ],
        )
        with mock.patch.object(browser_import, "HISTORY_MAX_ENTRIES", 3):
            added = browser_import.import_history(
                self.base,
                [
                    {"url": "https://old.example/", "title": "Old", "visited_at": 500},
                    {"url": "https://n3.example/", "title": "N3", "visited_at": 3_000},
                    {"url": "https://n4.example/", "title": "N4", "visited_at": 4_000},
                    {"url": "https://e2.example/", "title": "E2", "visited_at": 2_000},
                ],
            )
        self.assertEqual(added, 2)
        self.assertEqual(
            prefs.load_history_entries(self.base),
            [
                (2_000, "https://e2.example/"),
                (3_000, "https://n3.example/"),
                (4_000, "https://n4.example/"),
            ],
        )


class TestPasswordCsvParsing(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_parse_text_case_insensitive_headers_and_filters(self):
        text = (
            "\ufeffname,URL,UserName,PassWord,note\n"
            "Login,https://example.com/login,alice,secret1,my note\n"
            "NoUrl,,alice,secret2,\n"
            "Bad,javascript:alert(1),bob,pw,\n"
            "Bad2,chrome://settings,bob,pw,\n"
            "EmptyPass,https://empty.example/,eve,,\n"
            "EmptyUrl,,eve,secret3,\n"
            "FTP,ftp://files.example/,carol,pw2,\n"
            "Plain,http://plain.example/, ,space pass,\n"
        )
        self.assertEqual(
            browser_import.parse_password_csv_text(text),
            [
                {"url": "https://example.com/login", "username": "alice", "password": "secret1"},
                {"url": "http://plain.example/", "username": "", "password": "space pass"},
            ],
        )
        self.assertEqual(browser_import.parse_password_csv_text(""), [])
        self.assertEqual(browser_import.parse_password_csv_text(" \n"), [])

    def test_parse_text_missing_required_columns_raises(self):
        with self.assertRaises(ValueError):
            browser_import.parse_password_csv_text("url,username\nhttps://example.com/,alice\n")
        with self.assertRaises(ValueError):
            browser_import.parse_password_csv_text("name,password\nx,secret\n")

    def test_parse_text_row_cap(self):
        text = "url,username,password\n" + "".join(
            f"https://site{i}.example/,user{i},pw{i}\n" for i in range(5)
        )
        with mock.patch.object(browser_import, "MAX_PASSWORD_CSV_ROWS", 2):
            entries = browser_import.parse_password_csv_text(text)
        self.assertEqual([entry["username"] for entry in entries], ["user0", "user1"])

    def test_parse_file_with_bom_and_missing_file(self):
        csv_path = os.path.join(self.root, "passwords.csv")
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            f.write("name,url,username,password,note\n")
            f.write("Example,https://example.com/,alice,secret,note\n")
        self.assertEqual(
            browser_import.parse_password_csv(csv_path),
            [{"url": "https://example.com/", "username": "alice", "password": "secret"}],
        )
        with self.assertRaises(ValueError):
            browser_import.parse_password_csv(os.path.join(self.root, "missing.csv"))


class TestPasswordImport(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "mei-profile"))

    def tearDown(self):
        self._tmp.cleanup()

    def _vault_bytes(self):
        with open(password_manager._passwords_path(self.base), "rb") as f:
            return f.read()

    def test_missing_master_or_backend_raises_value_error(self):
        entries = [{"url": "https://example.com/", "username": "alice", "password": "secret"}]
        with self.assertRaises(ValueError):
            browser_import.import_passwords(self.base, entries, "")
        with self.assertRaises(ValueError):
            browser_import.import_passwords(self.base, entries, None)
        with mock.patch.object(password_manager, "HAS_CRYPTO", False):
            with self.assertRaises(ValueError):
                browser_import.import_passwords(self.base, entries, "master")
        self.assertFalse(os.path.exists(password_manager._passwords_path(self.base)))

    @unittest.skipUnless(password_manager.HAS_CRYPTO, "cryptography is required")
    def test_import_encrypts_dedupes_and_preserves_existing(self):
        self.assertTrue(
            password_manager.add_password(
                self.base, "https://existing.example/login", "dave", "existing-pw", "master"
            )
        )
        entries = [
            {"url": "https://example.com/login", "username": "alice", "password": "secret1"},
            # Same normalized origin + username: duplicate, skipped.
            {"url": "https://example.com/account", "username": "alice", "password": "secret2"},
            {"url": "https://example.com/login", "username": "bob", "password": "secret3"},
            {"url": "https://other.example/", "username": "carol", "password": "secret4"},
            # Same origin as a pre-existing vault entry: duplicate, skipped.
            {"url": "https://existing.example/other", "username": "dave", "password": "overwrite"},
            {"url": "javascript:alert(1)", "username": "evil", "password": "x"},
            {"url": "https://empty-password.example/", "username": "eve", "password": ""},
            {"url": "https://batch-dup.example/", "username": "frank", "password": "pw"},
            {"url": "https://batch-dup.example/", "username": "frank", "password": "pw2"},
        ]
        added = browser_import.import_passwords(self.base, entries, "master")
        self.assertEqual(added, 4)

        status, stored = password_manager.load_passwords_status(self.base, "master")
        self.assertEqual(status, "ok")
        self.assertEqual(
            sorted((e["url"], e["username"], e["password"]) for e in stored),
            sorted(
                [
                    ("https://existing.example", "dave", "existing-pw"),
                    ("https://example.com/login", "alice", "secret1"),
                    ("https://example.com/login", "bob", "secret3"),
                    ("https://other.example/", "carol", "secret4"),
                    ("https://batch-dup.example/", "frank", "pw"),
                ]
            ),
        )
        raw = self._vault_bytes()
        self.assertNotIn(b"secret1", raw)
        self.assertNotIn(b"existing-pw", raw)

        # Re-importing the same entries changes nothing.
        before = self._vault_bytes()
        self.assertEqual(browser_import.import_passwords(self.base, entries, "master"), 0)
        self.assertEqual(self._vault_bytes(), before)

    @unittest.skipUnless(password_manager.HAS_CRYPTO, "cryptography is required")
    def test_wrong_master_raises_without_touching_vault(self):
        entries = [{"url": "https://example.com/", "username": "alice", "password": "secret"}]
        self.assertEqual(browser_import.import_passwords(self.base, entries, "correct"), 1)
        before = self._vault_bytes()
        with self.assertRaises(password_manager.VaultUnlockError):
            browser_import.import_passwords(
                self.base,
                [{"url": "https://other.example/", "username": "bob", "password": "new"}],
                "wrong",
            )
        self.assertEqual(self._vault_bytes(), before)
        status, stored = password_manager.load_passwords_status(self.base, "correct")
        self.assertEqual(status, "ok")
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["username"], "alice")

    @unittest.skipUnless(password_manager.HAS_CRYPTO, "cryptography is required")
    def test_save_failure_raises_runtime_error(self):
        entries = [{"url": "https://example.com/", "username": "alice", "password": "secret"}]
        with mock.patch.object(password_manager, "save_passwords", return_value=False):
            with self.assertRaises(RuntimeError):
                browser_import.import_passwords(self.base, entries, "master")


class TestImportFromChromiumProfile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.base = prefs.ensure_profile_layout(os.path.join(self.root, "mei-profile"))
        self.profile_dir = os.path.join(self.root, "chromium-profile")
        os.makedirs(self.profile_dir, exist_ok=True)
        with open(os.path.join(self.profile_dir, "Bookmarks"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "roots": {
                        "bookmark_bar": {
                            "children": [
                                {"type": "url", "title": "Bookmark A", "url": "https://a.example/"},
                                {"type": "url", "title": "Script", "url": "javascript:alert(1)"},
                            ]
                        }
                    }
                },
                f,
            )
        _create_history_db(
            os.path.join(self.profile_dir, "History"),
            [
                ("https://visited.example/", "Visited", _chromium_micros(1_700_000_000)),
                ("chrome://settings", "Settings", _chromium_micros(1_700_000_100)),
            ],
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_summary_imports_selected_sections(self):
        summary = browser_import.import_from_chromium_profile(
            self.base, self.profile_dir, include_passwords=False
        )
        self.assertEqual(summary, {"bookmarks": 1, "history": 1, "passwords": 0, "errors": []})
        self.assertEqual(
            prefs.load_bookmarks(self.base),
            [{"title": "Bookmark A", "url": "https://a.example/"}],
        )
        self.assertEqual(
            prefs.load_history_entries(self.base),
            [(1_700_000_000, "https://visited.example/")],
        )
        # Second run is idempotent.
        summary = browser_import.import_from_chromium_profile(self.base, self.profile_dir)
        self.assertEqual(summary, {"bookmarks": 0, "history": 0, "passwords": 0, "errors": []})

    def test_sections_can_be_disabled(self):
        summary = browser_import.import_from_chromium_profile(
            self.base,
            self.profile_dir,
            include_bookmarks=False,
            include_history=True,
        )
        self.assertEqual(summary, {"bookmarks": 0, "history": 1, "passwords": 0, "errors": []})
        self.assertEqual(prefs.load_bookmarks(self.base), [])

    def test_section_errors_are_reported_without_blocking_others(self):
        with open(os.path.join(self.profile_dir, "Bookmarks"), "w", encoding="utf-8") as f:
            f.write("{broken")
        summary = browser_import.import_from_chromium_profile(
            self.base,
            self.profile_dir,
            include_passwords=True,
            master_password="master",
            password_csv_path="",
        )
        self.assertEqual(summary["bookmarks"], 0)
        self.assertEqual(summary["history"], 1)
        self.assertEqual(summary["passwords"], 0)
        self.assertEqual(len(summary["errors"]), 2)
        self.assertTrue(summary["errors"][0].startswith("Bookmarks:"))
        self.assertTrue(summary["errors"][1].startswith("Passwords:"))

    def test_missing_profile_folder_is_reported(self):
        summary = browser_import.import_from_chromium_profile(
            self.base, os.path.join(self.root, "does-not-exist")
        )
        self.assertEqual(summary["bookmarks"], 0)
        self.assertEqual(summary["history"], 0)
        self.assertEqual(summary["passwords"], 0)
        self.assertEqual(len(summary["errors"]), 1)
        self.assertIn("Profile folder not found", summary["errors"][0])

    @unittest.skipUnless(password_manager.HAS_CRYPTO, "cryptography is required")
    def test_passwords_section_reads_csv_and_never_reports_values(self):
        csv_path = os.path.join(self.root, "passwords.csv")
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            f.write("name,url,username,password,note\n")
            f.write("Example,https://example.com/login,alice,top-secret-value,\n")
        summary = browser_import.import_from_chromium_profile(
            self.base,
            self.profile_dir,
            include_passwords=True,
            master_password="master",
            password_csv_path=csv_path,
        )
        self.assertEqual(summary, {"bookmarks": 1, "history": 1, "passwords": 1, "errors": []})
        self.assertNotIn("top-secret-value", repr(summary))
        status, stored = password_manager.load_passwords_status(self.base, "master")
        self.assertEqual(status, "ok")
        self.assertEqual(
            stored,
            [{"url": "https://example.com/login", "username": "alice", "password": "top-secret-value"}],
        )

        # Wrong master password on the second run reports a safe error only.
        summary = browser_import.import_from_chromium_profile(
            self.base,
            self.profile_dir,
            include_bookmarks=False,
            include_history=False,
            include_passwords=True,
            master_password="wrong",
            password_csv_path=csv_path,
        )
        self.assertEqual(summary["passwords"], 0)
        self.assertEqual(len(summary["errors"]), 1)
        self.assertTrue(summary["errors"][0].startswith("Passwords:"))
        self.assertNotIn("top-secret-value", repr(summary))


if __name__ == "__main__":
    unittest.main()
