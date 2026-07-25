"""Accessible export-run history and change inspection for Qt."""

import json
from itertools import pairwise
from typing import Any, cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.gui_workers import RunPageRequest
from spotify_exporter.insight_models import (
    DatasetChanges,
    ExportRunItem,
    ExportRunPage,
    RunChanges,
)

RUN_PAGE_SIZE = 25
MAX_VISIBLE_CHANGES = 100


class ExportHistoryPanel(QWidget):
    """Paginated run history with per-dataset change details."""

    run_page_requested = Signal(object)
    changes_requested = Signal(str)

    def __init__(self) -> None:
        """Build run and change regions with explicit privacy semantics."""
        super().__init__()
        self.current_page: ExportRunPage | None = None
        self.run_items: tuple[ExportRunItem, ...] = ()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 8)
        layout.setSpacing(8)

        self.append_only_note = QLabel(
            "Recent plays are append-only: earlier plays stay in the archive, "
            "and later exports add newly observed plays."
        )
        self.append_only_note.setObjectName("insightsNote")
        self.append_only_note.setWordWrap(True)
        self.append_only_note.setAccessibleName("Recent plays archive behavior")
        layout.addWidget(self.append_only_note)

        splitter = QSplitter(Qt.Orientation.Vertical)
        history_widget = QWidget()
        history_layout = QVBoxLayout(history_widget)
        history_layout.setContentsMargins(0, 0, 0, 0)
        history_label = QLabel("Export runs")
        history_label.setObjectName("emptyStateTitle")
        history_layout.addWidget(history_label)
        self.run_table = QTableWidget(0, 4)
        self.run_table.setHorizontalHeaderLabels(
            ("Started", "Status", "Datasets", "Output directory")
        )
        self.run_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.run_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.run_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.run_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.run_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.run_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.run_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.run_table.setAlternatingRowColors(True)
        self.run_table.currentCellChanged.connect(self._run_selected)
        history_layout.addWidget(self.run_table)

        pagination = QGridLayout()
        self.previous_button = QPushButton("Previous")
        self.previous_button.clicked.connect(self.previous_page)
        self.run_status = QLabel("No archive loaded.")
        self.run_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.next_button = QPushButton("Next")
        self.next_button.clicked.connect(self.next_page)
        pagination.addWidget(self.previous_button, 0, 0)
        pagination.addWidget(self.run_status, 0, 1)
        pagination.addWidget(self.next_button, 0, 2)
        pagination.setColumnStretch(1, 1)
        history_layout.addLayout(pagination)
        splitter.addWidget(history_widget)

        changes_widget = QWidget()
        changes_layout = QVBoxLayout(changes_widget)
        changes_layout.setContentsMargins(0, 4, 0, 0)
        changes_label = QLabel("Changes in selected run")
        changes_label.setObjectName("emptyStateTitle")
        self.changes_status = QLabel("Select an export run to inspect its changes.")
        self.changes_status.setObjectName("mutedText")
        self.changes_status.setWordWrap(True)
        self.change_tree = QTreeWidget()
        self.change_tree.setHeaderLabels(("Dataset or item", "Change", "Before", "After"))
        self.change_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 4):
            self.change_tree.header().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self.change_tree.setAlternatingRowColors(True)
        changes_layout.addWidget(changes_label)
        changes_layout.addWidget(self.changes_status)
        changes_layout.addWidget(self.change_tree)
        splitter.addWidget(changes_widget)
        splitter.setSizes((240, 260))
        layout.addWidget(splitter, 1)

        self.run_table.setAccessibleName("Local export run history")
        self.run_table.setAccessibleDescription(
            "Select a run to inspect local additions, removals, updates, and rank movement."
        )
        self.run_status.setAccessibleName("Export run result count")
        self.changes_status.setAccessibleName("Selected run change status")
        self.change_tree.setAccessibleName("Changes in selected export run")
        focus_order = (
            self.run_table,
            self.previous_button,
            self.next_button,
            self.change_tree,
        )
        for widget in focus_order:
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for current, following in pairwise(focus_order):
            QWidget.setTabOrder(current, following)
        self.clear("Open a local archive to inspect export history.")

    def request_first_page(self) -> None:
        """Request the newest bounded run page."""
        self._request_page(0)

    def previous_page(self) -> None:
        """Request the preceding run page."""
        if self.current_page is not None:
            self._request_page(max(self.current_page.offset - RUN_PAGE_SIZE, 0))

    def next_page(self) -> None:
        """Request the following run page."""
        if self.current_page is not None and self.current_page.has_next:
            self._request_page(self.current_page.offset + self.current_page.limit)

    def set_runs_loading(self) -> None:
        """Announce run loading and prevent duplicate pagination."""
        self.run_table.setEnabled(False)
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)
        self.run_status.setText("Loading local export history…")

    def set_run_page(self, page: ExportRunPage) -> None:
        """Render one typed chronological run page."""
        self.current_page = page
        self.run_items = page.items
        self.run_table.setCurrentCell(-1, -1)
        self.run_table.clearContents()
        self.run_table.setRowCount(len(page.items))
        for row, run in enumerate(page.items):
            values = (
                _display_timestamp(run.started_at),
                run.status.title(),
                ", ".join(_display_dataset(item) for item in run.datasets) or "No datasets",
                run.output_directory or "—",
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                self.run_table.setItem(row, column, cell)

        if page.items:
            first = page.offset + 1
            last = page.offset + len(page.items)
            self.run_status.setText(f"{first:,}–{last:,} of {page.total:,} runs")
        else:
            self.run_status.setText("No export runs in this archive.")
            self.changes_status.setText("Run an export to create change history.")
            self.change_tree.clear()
        self.run_table.setEnabled(True)
        self.previous_button.setEnabled(page.offset > 0)
        self.next_button.setEnabled(page.has_next)
        if page.items:
            self.run_table.setCurrentCell(0, 0)

    def set_changes_loading(self) -> None:
        """Announce change loading and hold run selection stable."""
        self.run_table.setEnabled(False)
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)
        self.changes_status.setText("Comparing local run snapshots…")
        self.change_tree.clear()

    def set_changes(self, changes: RunChanges) -> None:
        """Render bounded visible details for all typed dataset comparisons."""
        self.change_tree.clear()
        for dataset in changes.datasets:
            self.change_tree.addTopLevelItem(_dataset_change_item(dataset))
        self.change_tree.expandAll()
        self.changes_status.setText(
            f"{changes.run_status.title()} run · {_display_timestamp(changes.run_started_at)}"
        )
        if not changes.datasets:
            self.changes_status.setText(
                f"{changes.run_status.title()} run · No dataset snapshots were retained."
            )
        self._restore_run_controls()

    def set_run_error(self, message: str) -> None:
        """Show a history read error without discarding the archive."""
        self.current_page = None
        self.run_items = ()
        self.run_table.setRowCount(0)
        self.run_status.setText(f"Could not load export history: {message}")
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)
        self.run_table.setEnabled(True)

    def set_changes_error(self, message: str) -> None:
        """Show a selected-run comparison error."""
        self.change_tree.clear()
        self.changes_status.setText(f"Could not compare this run: {message}")
        self._restore_run_controls()

    def clear(self, message: str) -> None:
        """Reset history for a missing or newly selected archive."""
        self.current_page = None
        self.run_items = ()
        self.run_table.setRowCount(0)
        self.change_tree.clear()
        self.run_status.setText(message)
        self.changes_status.setText("Select an export run to inspect its changes.")
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)

    def _request_page(self, offset: int) -> None:
        """Emit a typed bounded run-page request."""
        self.run_page_requested.emit(RunPageRequest(limit=RUN_PAGE_SIZE, offset=offset))

    def _run_selected(
        self,
        current_row: int,
        current_column: int,
        previous_row: int,
        previous_column: int,
    ) -> None:
        """Request comparisons for the newly selected run."""
        del current_column, previous_row, previous_column
        if 0 <= current_row < len(self.run_items):
            self.changes_requested.emit(self.run_items[current_row].run_id)

    def _restore_run_controls(self) -> None:
        """Restore selection and pagination after a comparison."""
        self.run_table.setEnabled(True)
        if self.current_page is not None:
            self.previous_button.setEnabled(self.current_page.offset > 0)
            self.next_button.setEnabled(self.current_page.has_next)


def _dataset_change_item(changes: DatasetChanges) -> QTreeWidgetItem:
    """Build one dataset summary and bounded detail children."""
    summary = (
        f"{changes.added_count} added · {changes.removed_count} removed · "
        f"{changes.updated_count} updated · {changes.ranking_change_count} rank moves"
    )
    dataset_name = _display_dataset(changes.dataset)
    if changes.dataset == "recently_played":
        dataset_name += " (append-only)"
    parent = QTreeWidgetItem((dataset_name, summary, "", ""))
    _add_record_children(parent, changes.added, "Added", changes.added_count)
    _add_record_children(parent, changes.removed, "Removed", changes.removed_count)
    _add_updated_children(parent, changes.updated, changes.updated_count)
    for movement in changes.ranking_changes[:MAX_VISIBLE_CHANGES]:
        name = movement.name or movement.item_id or "Unknown item"
        child = QTreeWidgetItem(
            (
                name,
                "Rank movement",
                _display_rank(movement.before),
                _display_rank(movement.after),
            )
        )
        parent.addChild(child)
    hidden = max(changes.ranking_change_count - len(changes.ranking_changes), 0)
    if hidden:
        parent.addChild(QTreeWidgetItem((f"{hidden} more rank movements", "Use reports", "", "")))
    return parent


def _add_record_children(
    parent: QTreeWidgetItem,
    records: tuple[dict[str, Any], ...],
    kind: str,
    total_count: int,
) -> None:
    """Add a bounded set of named record changes."""
    for record in records[:MAX_VISIBLE_CHANGES]:
        parent.addChild(QTreeWidgetItem((_record_name(record), kind, "", "")))
    hidden = max(total_count - len(records), 0)
    if hidden:
        parent.addChild(QTreeWidgetItem((f"{hidden} more {kind.lower()}", "Use Browse", "", "")))


def _add_updated_children(
    parent: QTreeWidgetItem,
    records: tuple[dict[str, Any], ...],
    total_count: int,
) -> None:
    """Add readable names for before/after record updates."""
    for record in records[:MAX_VISIBLE_CHANGES]:
        before = cast(object, record.get("before"))
        after = cast(object, record.get("after"))
        current = after if isinstance(after, dict) else before
        name = (
            _record_name(cast(dict[str, Any], current))
            if isinstance(current, dict)
            else "Updated record"
        )
        before_values, after_values = _updated_values(
            before,
            cast(object, after),
        )
        child = QTreeWidgetItem((name, "Updated", before_values, after_values))
        child.setToolTip(2, before_values)
        child.setToolTip(3, after_values)
        parent.addChild(child)
    hidden = max(total_count - len(records), 0)
    if hidden:
        parent.addChild(QTreeWidgetItem((f"{hidden} more updates", "Use Browse", "", "")))


def _record_name(record: dict[str, Any]) -> str:
    """Return a resilient name for a changed normalized record."""
    for key in ("name", "track_name", "title", "show_name", "episode_name"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for key in ("id", "uri"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "Unnamed record"


def _updated_values(before: object, after: object) -> tuple[str, str]:
    """Summarize changed fields without rendering unbounded record payloads."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return "", ""
    before_record = cast(dict[str, Any], before)
    after_record = cast(dict[str, Any], after)
    changed_keys = [
        key
        for key in sorted(before_record.keys() | after_record.keys())
        if before_record.get(key) != after_record.get(key)
    ][:3]
    return (
        _field_values(before_record, changed_keys),
        _field_values(after_record, changed_keys),
    )


def _field_values(record: dict[str, Any], keys: list[str]) -> str:
    """Format a compact, bounded set of normalized field values."""
    values: list[str] = []
    for key in keys:
        serialized = json.dumps(record.get(key), ensure_ascii=False)
        if len(serialized) > 48:
            serialized = f"{serialized[:45]}…"
        values.append(f"{key}={serialized}")
    return "; ".join(values)


def _display_dataset(dataset: str) -> str:
    """Format a normalized dataset identifier."""
    return dataset.replace("_", " ").title()


def _display_timestamp(value: str) -> str:
    """Keep an archive timestamp compact."""
    return value.replace("T", " ").removesuffix("Z")


def _display_rank(value: int | None) -> str:
    """Format an optional one-based ranking."""
    return f"#{value}" if value is not None else "—"
