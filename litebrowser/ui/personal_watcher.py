"""Notes filesystem watcher for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
import hashlib
import os

from litebrowser.qt import QtCore

QFileSystemWatcher = QtCore.QFileSystemWatcher
QTimer = QtCore.QTimer

from litebrowser.services import (personal_service)
from litebrowser.ui.personal_support import (MAX_NOTE_WATCH_DIRS)


class NotesWatcherMixin:
    """Keep the on-disk notes list in sync with outside edits."""

    def _setup_notes_fs_watcher(self):
        self._notes_fs_watcher = QFileSystemWatcher(self)
        self._notes_fs_watcher.directoryChanged.connect(self._on_notes_directory_changed)
        self._notes_refresh_debounce = QTimer(self)
        self._notes_refresh_debounce.setSingleShot(True)
        self._notes_refresh_debounce.setInterval(300)
        self._notes_refresh_debounce.timeout.connect(self._refresh_notes_from_fs)
        self._notes_watch_hashes = set()
        self._sync_notes_watcher_paths()

    def _get_notes_dirs_checksum(self):
        nd = personal_service.notes_dir(self.base_dir)
        hasher = hashlib.md5()
        if os.path.isdir(nd):
            for root, subdirs, _files in os.walk(nd):
                for d in sorted(subdirs):
                    hasher.update(os.path.join(root, d).encode("utf-8"))
        return hasher.hexdigest()

    def _sync_notes_watcher_paths(self):
        if not hasattr(self, "_notes_fs_watcher"):
            return
        nd = personal_service.notes_dir(self.base_dir)
        current_hash = self._get_notes_dirs_checksum()
        if current_hash in self._notes_watch_hashes:
            return
        for p in list(self._notes_fs_watcher.directories()):
            self._notes_fs_watcher.removePath(p)
        dirs_to_watch = []
        if os.path.isdir(nd):
            dirs_to_watch.append(nd)
            for root, subdirs, _files in os.walk(nd):
                for d in subdirs:
                    dirs_to_watch.append(os.path.join(root, d))
                    if len(dirs_to_watch) >= MAX_NOTE_WATCH_DIRS:
                        break
                if len(dirs_to_watch) >= MAX_NOTE_WATCH_DIRS:
                    break
        if len(dirs_to_watch) > MAX_NOTE_WATCH_DIRS:
            dirs_to_watch = [nd] if os.path.isdir(nd) else []
        for d in dirs_to_watch:
            if os.path.isdir(d):
                self._notes_fs_watcher.addPath(d)
        self._notes_watch_hashes.add(current_hash)
        if len(self._notes_watch_hashes) > 10:
            self._notes_watch_hashes = set(list(self._notes_watch_hashes)[-5:])

    def _on_notes_directory_changed(self, _path: str):
        self._notes_refresh_debounce.start()

    def _refresh_notes_from_fs(self):
        self._sync_notes_watcher_paths()
        if hasattr(self, "notes_list"):
            self._refresh_notes()
