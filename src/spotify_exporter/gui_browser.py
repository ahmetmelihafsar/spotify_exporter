"""Searchable, accessible local archive browser for the Qt application."""

import json
from itertools import pairwise
from typing import cast

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.gui_workers import RecordPageRequest
from spotify_exporter.insight_models import (
    ArchiveRecordItem,
    ArchiveRecordPage,
    LinkFilter,
    RecordKind,
    RecordSort,
)

PAGE_SIZE = 25


class ArchiveBrowserPanel(QWidget):
    """Bounded archive search, result table, and selected-record detail."""

    page_requested = Signal(object)

    def __init__(self) -> None:
        """Build the browser controls and accessible result regions."""
        super().__init__()
        self.current_page: ArchiveRecordPage | None = None
        self.page_items: tuple[ArchiveRecordItem, ...] = ()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 8)
        layout.setSpacing(8)

        self.browser_note = QLabel(
            "Collection tells you where an item came from. The same song can appear "
            "in more than one collection; select an item to inspect it or open its "
            "verified Spotify link."
        )
        self.browser_note.setObjectName("insightsNote")
        self.browser_note.setWordWrap(True)
        self.browser_note.setAccessibleName("Archive browser explanation")
        layout.addWidget(self.browser_note)

        filters = QGridLayout()
        filters.setHorizontalSpacing(8)
        filters.setVerticalSpacing(5)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search titles, artists, albums, or Spotify IDs")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.returnPressed.connect(self.search)
        filters.addWidget(self.search_input, 0, 0, 1, 4)

        filters.addWidget(QLabel("Collection"), 1, 0, 1, 2)
        self.dataset_combo = QComboBox()
        self.dataset_combo.addItem("All collections", None)
        filters.addWidget(self.dataset_combo, 2, 0, 1, 2)

        filters.addWidget(QLabel("Item type"), 1, 2, 1, 2)
        self.kind_combo = QComboBox()
        for label, value in (
            ("All item types", None),
            ("Tracks", "track"),
            ("Artists", "artist"),
            ("Albums", "album"),
            ("Playlists", "playlist"),
            ("Shows", "show"),
            ("Episodes", "episode"),
            ("Audiobooks", "audiobook"),
        ):
            self.kind_combo.addItem(label, value)
        filters.addWidget(self.kind_combo, 2, 2, 1, 2)

        filters.addWidget(QLabel("Spotify link"), 3, 0, 1, 2)
        self.link_combo = QComboBox()
        self.link_combo.addItem("Any link status", "any")
        self.link_combo.addItem("Can open in Spotify", "available")
        self.link_combo.addItem("No Spotify link", "missing")
        filters.addWidget(self.link_combo, 4, 0, 1, 2)

        filters.addWidget(QLabel("Sort by"), 3, 2)
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Recently archived", "newest")
        self.sort_combo.addItem("First observed", "oldest")
        self.sort_combo.addItem("Collection name", "dataset")
        filters.addWidget(self.sort_combo, 4, 2)

        self.search_button = QPushButton("Apply")
        self.search_button.setObjectName("primaryButton")
        self.search_button.clicked.connect(self.search)
        filters.addWidget(self.search_button, 4, 3)
        for column in range(4):
            filters.setColumnStretch(column, 1)
        layout.addLayout(filters)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(("Collection", "Item", "Last archived"))
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.currentCellChanged.connect(self._show_selected_record)
        splitter.addWidget(self.table)

        detail_widget = QWidget()
        detail_layout = QVBoxLayout(detail_widget)
        detail_layout.setContentsMargins(0, 4, 0, 0)
        detail_header = QHBoxLayout()
        detail_label = QLabel("Item details")
        detail_label.setObjectName("emptyStateTitle")
        detail_header.addWidget(detail_label)
        detail_header.addStretch()
        self.open_spotify_button = QPushButton("Open in Spotify")
        self.open_spotify_button.setEnabled(False)
        self.open_spotify_button.clicked.connect(self.open_in_spotify)
        detail_header.addWidget(self.open_spotify_button)
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("Select an item to see its available details.")
        detail_layout.addLayout(detail_header)
        detail_layout.addWidget(self.detail)
        splitter.addWidget(detail_widget)
        splitter.setSizes((260, 150))
        layout.addWidget(splitter, 1)

        pagination = QGridLayout()
        self.previous_button = QPushButton("Previous")
        self.previous_button.clicked.connect(self.previous_page)
        self.results_status = QLabel("No archive loaded.")
        self.results_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.next_button = QPushButton("Next")
        self.next_button.clicked.connect(self.next_page)
        pagination.addWidget(self.previous_button, 0, 0)
        pagination.addWidget(self.results_status, 0, 1)
        pagination.addWidget(self.next_button, 0, 2)
        pagination.setColumnStretch(1, 1)
        layout.addLayout(pagination)

        self.search_input.setAccessibleName("Search archive items")
        self.dataset_combo.setAccessibleName("Archive collection")
        self.kind_combo.setAccessibleName("Archive item type")
        self.link_combo.setAccessibleName("Spotify link availability")
        self.sort_combo.setAccessibleName("Archive item sort order")
        self.table.setAccessibleName("Archive items")
        self.table.setAccessibleDescription(
            "Select an item row to inspect its details and available Spotify link."
        )
        self.detail.setAccessibleName("Selected archive item details")
        self.open_spotify_button.setAccessibleDescription(
            "Open the selected item on open.spotify.com."
        )
        self.results_status.setAccessibleName("Archive result count")
        focus_order = (
            self.search_input,
            self.dataset_combo,
            self.kind_combo,
            self.link_combo,
            self.sort_combo,
            self.search_button,
            self.table,
            self.open_spotify_button,
            self.detail,
            self.previous_button,
            self.next_button,
        )
        for widget in focus_order:
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for current, following in pairwise(focus_order):
            QWidget.setTabOrder(current, following)
        self.clear("Open a local archive to browse its items.")

    def set_datasets(self, datasets: tuple[str, ...]) -> None:
        """Replace filter choices while preserving the selected dataset."""
        selected = self.dataset_combo.currentData()
        self.dataset_combo.blockSignals(True)
        self.dataset_combo.clear()
        self.dataset_combo.addItem("All collections", None)
        for dataset in datasets:
            self.dataset_combo.addItem(_display_dataset(dataset), dataset)
        selected_index = self.dataset_combo.findData(selected)
        self.dataset_combo.setCurrentIndex(max(selected_index, 0))
        self.dataset_combo.blockSignals(False)

    def search(self) -> None:
        """Request the first page for the current filters."""
        self._request_page(0)

    def previous_page(self) -> None:
        """Request the preceding bounded page."""
        if self.current_page is not None:
            self._request_page(max(self.current_page.offset - PAGE_SIZE, 0))

    def next_page(self) -> None:
        """Request the following bounded page."""
        if self.current_page is not None and self.current_page.has_next:
            self._request_page(self.current_page.offset + self.current_page.limit)

    def set_loading(self) -> None:
        """Disable duplicate requests and announce local loading."""
        self._set_controls_enabled(False)
        self.results_status.setText("Loading local archive…")

    def set_page(self, page: ArchiveRecordPage) -> None:
        """Render one typed record page without exposing data to logs."""
        self.current_page = page
        self.page_items = page.items
        self.set_datasets(page.datasets)
        self.table.clearContents()
        self.table.setRowCount(len(page.items))
        for row, item in enumerate(page.items):
            dataset_cell = QTableWidgetItem(_display_dataset(item.dataset))
            record_cell = QTableWidgetItem(_record_title(item))
            updated_cell = QTableWidgetItem(_display_timestamp(item.last_seen_at))
            for cell in (dataset_cell, record_cell, updated_cell):
                cell.setData(Qt.ItemDataRole.UserRole, row)
                cell.setToolTip(cell.text())
            self.table.setItem(row, 0, dataset_cell)
            self.table.setItem(row, 1, record_cell)
            self.table.setItem(row, 2, updated_cell)
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.detail.clear()
        self.detail.setPlaceholderText("Select an item to see its available details.")
        self.open_spotify_button.setEnabled(False)
        self.open_spotify_button.setProperty("spotifyUrl", None)

        if page.items:
            first = page.offset + 1
            last = page.offset + len(page.items)
            self.results_status.setText(f"{first:,}–{last:,} of {page.total:,} items")
        elif page.total:
            self.results_status.setText(f"No items on this page · {page.total:,} total")
        else:
            self.results_status.setText("No items match these filters.")
        self._set_controls_enabled(True)
        self.previous_button.setEnabled(page.offset > 0)
        self.next_button.setEnabled(page.has_next)
        self.table.setAccessibleDescription(
            f"{self.results_status.text()}. Select a row to inspect item details."
        )

    def set_error(self, message: str) -> None:
        """Show a local read error while preserving filter inputs."""
        self.current_page = None
        self.page_items = ()
        self.table.setRowCount(0)
        self.results_status.setText(f"Could not load items: {message}")
        self.detail.clear()
        self.open_spotify_button.setEnabled(False)
        self._set_controls_enabled(True)
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)

    def clear(self, message: str) -> None:
        """Reset results for a missing or newly selected archive."""
        self.current_page = None
        self.page_items = ()
        self.table.setRowCount(0)
        self.detail.clear()
        self.open_spotify_button.setEnabled(False)
        self.results_status.setText(message)
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)

    def _request_page(self, offset: int) -> None:
        """Emit a typed, bounded request for the workspace controller."""
        sort = cast(RecordSort, self.sort_combo.currentData())
        request = RecordPageRequest(
            query=self.search_input.text(),
            dataset=cast(str | None, self.dataset_combo.currentData()),
            kind=cast(RecordKind | None, self.kind_combo.currentData()),
            link=cast(LinkFilter, self.link_combo.currentData()),
            limit=PAGE_SIZE,
            offset=offset,
            sort=sort,
        )
        self.page_requested.emit(request)

    def _show_selected_record(
        self,
        current_row: int,
        current_column: int,
        previous_row: int,
        previous_column: int,
    ) -> None:
        """Show normalized JSON only after a result row is selected."""
        del current_column, previous_row, previous_column
        if not 0 <= current_row < len(self.page_items):
            self.detail.clear()
            self.open_spotify_button.setEnabled(False)
            self.open_spotify_button.setProperty("spotifyUrl", None)
            return
        item = self.page_items[current_row]
        self.detail.setPlainText(_format_record_detail(item))
        self.detail.setAccessibleDescription(f"Local details for {_record_title(item)}")
        spotify_url = _spotify_url(item.record)
        self.open_spotify_button.setProperty("spotifyUrl", spotify_url)
        self.open_spotify_button.setEnabled(spotify_url is not None)
        self.open_spotify_button.setToolTip(
            "Open this item on Spotify."
            if spotify_url is not None
            else "This archived item does not include a Spotify link."
        )

    def open_in_spotify(self) -> None:
        """Open the selected, validated Spotify URL in the default browser or app."""
        value = self.open_spotify_button.property("spotifyUrl")
        if not isinstance(value, str):
            return
        url = QUrl(value)
        if url.scheme() != "https" or url.host() != "open.spotify.com":
            return
        QDesktopServices.openUrl(url)

    def _set_controls_enabled(self, enabled: bool) -> None:
        """Toggle request controls while keeping loaded results readable."""
        for control in (
            self.search_input,
            self.dataset_combo,
            self.kind_combo,
            self.link_combo,
            self.sort_combo,
            self.search_button,
        ):
            control.setEnabled(enabled)


def _record_title(item: ArchiveRecordItem) -> str:
    """Choose a resilient human-readable title from normalized record fields."""
    record = item.record
    for key in (
        "name",
        "track_name",
        "title",
        "show_name",
        "episode_name",
        "playlist_name",
    ):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            artists = record.get("artists")
            if isinstance(artists, str) and artists.strip():
                return f"{value.strip()} — {artists.strip()}"
            return value.strip()
    for key in ("id", "uri"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return f"Archived item {item.record_key[:12]}"


def _display_dataset(dataset: str) -> str:
    """Format a normalized dataset identifier for display."""
    return dataset.replace("_", " ").title()


def _spotify_url(record: dict[str, object]) -> str | None:
    """Return only a trusted Spotify web URL from normalized record fields."""
    for key in ("track_url", "url"):
        value = record.get(key)
        if not isinstance(value, str):
            continue
        url = QUrl(value.strip())
        if url.scheme() == "https" and url.host() == "open.spotify.com":
            return url.toString()
    return None


def _format_record_detail(item: ArchiveRecordItem) -> str:
    """Render normalized fields as readable labels instead of raw JSON."""
    preferred_keys = (
        "name",
        "track_name",
        "artists",
        "album",
        "playlist_name",
        "show_name",
        "episode_name",
        "genres",
        "played_at",
        "added_at",
        "rank",
        "popularity",
        "duration_ms",
        "track_url",
        "url",
        "id",
        "track_id",
    )
    ordered_keys = [
        *[key for key in preferred_keys if key in item.record],
        *[key for key in sorted(item.record) if key not in preferred_keys],
    ]
    lines = [
        f"Collection: {_display_dataset(item.dataset)}",
        f"First archived: {_display_timestamp(item.first_seen_at)}",
        f"Last archived: {_display_timestamp(item.last_seen_at)}",
        "",
    ]
    rank_scope = _rank_scope(item.dataset)
    if "rank" in item.record and rank_scope is not None:
        lines.extend(
            (
                f"Rank meaning: Position in {rank_scope} at export time; "
                "this is not global popularity.",
                "",
            )
        )
    for key in ordered_keys:
        value = item.record[key]
        if value in (None, "", [], {}):
            continue
        rendered = (
            json.dumps(value, ensure_ascii=False, sort_keys=True)
            if isinstance(value, (dict, list))
            else str(value)
        )
        lines.append(f"{_display_field(key)}: {rendered}")
    return "\n".join(lines)


def _display_field(key: str) -> str:
    """Translate normalized field names into concise user-facing labels."""
    labels = {
        "duration_ms": "Duration (ms)",
        "id": "Spotify ID",
        "track_id": "Track ID",
        "track_url": "Spotify URL",
        "url": "URL",
        "played_at": "Played at",
        "added_at": "Added at",
    }
    return labels.get(key, key.replace("_", " ").title())


def _rank_scope(dataset: str) -> str | None:
    """Describe the Spotify affinity list represented by a ranked collection."""
    if dataset.startswith("top_tracks_"):
        item_type = "Spotify Top Tracks"
    elif dataset.startswith("top_artists_"):
        item_type = "Spotify Top Artists"
    else:
        return None
    range_label = {
        "short_term": "approximately the last 4 weeks",
        "medium_term": "approximately the last 6 months",
        "long_term": "approximately the last year",
    }
    suffix = next((key for key in range_label if dataset.endswith(key)), "")
    return (
        f"{item_type} for {range_label[suffix]}" if suffix else f"the exported {item_type} period"
    )


def _display_timestamp(value: str) -> str:
    """Keep an archive timestamp compact without changing its meaning."""
    return value.replace("T", " ").removesuffix("Z")
