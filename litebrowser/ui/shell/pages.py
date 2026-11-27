"""Shell dashboard pages (Home, Library, Settings, History).

Every page lives in its own module since the R4 decomposition; this module keeps
the pre-split import surface alive, one re-export per extraction.
"""
from litebrowser.core.log import get_logger

_log = get_logger("shell_pages")

from litebrowser.ui.shell._page_support import _activity_item, _chart_tokens, _dedupe_library_items, _format_ts, _panel, _repolish, _ui_versions  # noqa: F401  facade re-exports
from litebrowser.ui.shell.history_page import HistoryPage  # noqa: F401  facade re-export
from litebrowser.ui.shell.home_page import (  # noqa: F401  facade re-exports
    HomeDashboardPage,
    _DomainWeekChart,
    _EditorialSplit,
    _WeekActivityChart,
)
from litebrowser.ui.shell.library_page import LibraryPage  # noqa: F401  facade re-export
from litebrowser.ui.shell.settings_page import (  # noqa: F401  facade re-exports
    QDesktopServices,
    QFileDialog,
    QMessageBox,
    SettingsPage,
    google_auth,
)
