"""Core/service error surfacing (F-32): failures that used to vanish now log."""
import logging
import os
from contextlib import contextmanager
from unittest import mock

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from litebrowser.core import secret_store
from litebrowser.services import history_service


@contextmanager
def _capture(caplog, logger):
    logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.DEBUG, logger=logger.name):
            yield
    finally:
        logger.removeHandler(caplog.handler)


def test_secret_store_permission_failure_is_logged(caplog, tmp_path):
    base = str(tmp_path / "profile")
    os.makedirs(base, exist_ok=True)
    with _capture(caplog, secret_store._log), mock.patch.object(
        secret_store.os, "chmod", side_effect=PermissionError("locked")
    ):
        secret_store._write(base, {"api_key": {"value": "x" * 16}})
    assert "could not restrict the secret store permissions" in caplog.text
    assert os.path.isfile(secret_store.path(base)), "the store is still written; only the hardening was reported"


def test_clear_notes_cleanup_failure_is_logged(caplog, tmp_path):
    notes = tmp_path / "SafeVault" / "notes"
    notes.mkdir(parents=True)
    (notes / "old.md").write_text("text", encoding="utf-8")
    with _capture(caplog, history_service._log), mock.patch.object(
        history_service.os, "remove", side_effect=PermissionError("locked")
    ), mock.patch.object(history_service.shutil, "rmtree", side_effect=PermissionError("locked")):
        history_service._clear_notes_directory(str(notes))
    assert "could not clear" in caplog.text
