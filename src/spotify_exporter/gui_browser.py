"""Searchable, accessible local archive browser for the Qt application."""

import json
from itertools import pairwise
from typing import cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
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

        filters = QGridLayout()
        filters.setHorizontalSpacing(8)
        filters.setVerticalSpacing(7)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search names, artists, IDs, and other fields")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.returnPressed.connect(self.search)
        filters.addWidget(self.search_input, 0, 0, 1, 4)

        self.dataset_combo = QComboBox()
        self.dataset_combo.addItem("All datasets", None)
        filters.addWidget(self.dataset_combo, 1, 0, 1, 2)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Newest update", "newest")
        self.sort_combo.addItem("Oldest first seen", "oldest")
        self.sort_combo.addItem("Dataset", "dataset")
        filters.addWidget(self.sort_combo, 1, 2)

        self.search_button = QPushButton("Search")
        self.search_button.setObjectName("primaryButton")
        self.search_button.clicked.connect(self.search)
        filters.addWidget(self.search_button, 1, 3)
        filters.setColumnStretch(0, 1)
        filters.setColumnStretch(1, 1)
        layout.addLayout(filters)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(("Dataset", "Record", "Last updated"))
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
        detail_label = QLabel("Selected record detail")
        detail_label.setObjectName("emptyStateTitle")
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("Select a result to inspect its local normalized data.")
        detail_layout.addWidget(detail_label)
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

        self.search_input.setAccessibleName("Search archive records")
        self.dataset_combo.setAccessibleName("Archive dataset")
        self.sort_combo.setAccessibleName("Record sort order")
        self.table.setAccessibleName("Archive search results")
        self.table.setAccessibleDescription(
            "Select a record row to inspect its normalized local JSON."
        )
        self.detail.setAccessibleName("Selected archive record detail")
        self.results_status.setAccessibleName("Archive result count")
        focus_order = (
            self.search_input,
            self.dataset_combo,
            self.sort_combo,
            self.search_button,
            self.table,
            self.detail,
            self.previous_button,
            self.next_button,
        )
        for widget in focus_order:
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for current, following in pairwise(focus_order):
            QWidget.setTabOrder(current, following)
        self.clear("Open a local archive to browse its records.")

    def set_datasets(self, datasets: tuple[str, ...]) -> None:
        """Replace filter choices while preserving the selected dataset."""
        selected = self.dataset_combo.currentData()
        self.dataset_combo.blockSignals(True)
        self.dataset_combo.clear()
        self.dataset_combo.addItem("All datasets", None)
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
        self.detail.setPlaceholderText("Select a result to inspect its local normalized data.")

        if page.items:
            first = page.offset + 1
            last = page.offset + len(page.items)
            self.results_status.setText(f"{first:,}–{last:,} of {page.total:,} records")
        elif page.total:
            self.results_status.setText(f"No records on this page · {page.total:,} total")
        else:
            self.results_status.setText("No records match these filters.")
        self._set_controls_enabled(True)
        self.previous_button.setEnabled(page.offset > 0)
        self.next_button.setEnabled(page.has_next)
        self.table.setAccessibleDescription(
            f"{self.results_status.text()}. Select a row to inspect local normalized JSON."
        )

    def set_error(self, message: str) -> None:
        """Show a local read error while preserving filter inputs."""
        self.current_page = None
        self.page_items = ()
        self.table.setRowCount(0)
        self.results_status.setText(f"Could not load records: {message}")
        self.detail.clear()
        self._set_controls_enabled(True)
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)

    def clear(self, message: str) -> None:
        """Reset results for a missing or newly selected archive."""
        self.current_page = None
        self.page_items = ()
        self.table.setRowCount(0)
        self.detail.clear()
        self.results_status.setText(message)
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)

    def _request_page(self, offset: int) -> None:
        """Emit a typed, bounded request for the workspace controller."""
        sort = cast(RecordSort, self.sort_combo.currentData())
        request = RecordPageRequest(
            query=self.search_input.text(),
            dataset=cast(str | None, self.dataset_combo.currentData()),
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
            return
        item = self.page_items[current_row]
        self.detail.setPlainText(
            json.dumps(item.record, ensure_ascii=False, indent=2, sort_keys=True)
        )
        self.detail.setAccessibleDescription(f"Local normalized detail for {_record_title(item)}")

    def _set_controls_enabled(self, enabled: bool) -> None:
        """Toggle request controls while keeping loaded results readable."""
        for control in (
            self.search_input,
            self.dataset_combo,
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
    return f"Record {item.record_key[:12]}"


def _display_dataset(dataset: str) -> str:
    """Format a normalized dataset identifier for display."""
    return dataset.replace("_", " ").title()


def _display_timestamp(value: str) -> str:
    """Keep an archive timestamp compact without changing its meaning."""
    return value.replace("T", " ").removesuffix("Z")
