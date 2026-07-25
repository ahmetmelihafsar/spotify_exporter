"""Accessible Qt widgets for the local listening overview."""

from collections.abc import Sequence
from datetime import datetime
from typing import cast

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QLabel,
    QLayout,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.insight_models import (
    ArchiveOverview,
    ListeningOverview,
    RankedPlay,
    TimeBucket,
)


class MetricCard(QFrame):
    """Compact, screen-reader-labeled summary metric."""

    def __init__(self, label: str) -> None:
        """Create a metric card with a stable semantic label."""
        super().__init__()
        self.setObjectName("metricCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)
        self.value_label = QLabel("—")
        self.value_label.setObjectName("metricValue")
        description = QLabel(label)
        description.setObjectName("mutedText")
        layout.addWidget(self.value_label)
        layout.addWidget(description)
        self.setAccessibleName(label)

    def set_value(self, value: str) -> None:
        """Display and announce the current metric value."""
        self.value_label.setText(value)
        self.setAccessibleDescription(value)


class RankedList(QGroupBox):
    """Ranked values rendered as labeled native progress bars."""

    def __init__(self, title: str) -> None:
        """Create an empty ranked list."""
        super().__init__(title)
        self.rows = QVBoxLayout(self)
        self.rows.setSpacing(7)
        self.setAccessibleName(title)

    def set_items(
        self,
        items: Sequence[RankedPlay],
        *,
        unit: str = "plays",
    ) -> None:
        """Replace the ranked list while preserving textual value equivalents."""
        _clear_layout(self.rows)
        if not items:
            empty = QLabel("No listening history yet.")
            empty.setObjectName("mutedText")
            self.rows.addWidget(empty)
            self.setAccessibleDescription("No listening history yet.")
            return

        maximum = max(item.plays for item in items)
        descriptions: list[str] = []
        for item in items:
            display_unit = unit[:-1] if item.plays == 1 and unit.endswith("s") else unit
            label = QLabel(item.name)
            label.setToolTip(item.name)
            progress = QProgressBar()
            progress.setRange(0, maximum)
            progress.setValue(item.plays)
            progress.setFormat(f"{item.plays} {display_unit}")
            progress.setAccessibleName(item.name)
            progress.setAccessibleDescription(f"{item.plays} {display_unit}")
            self.rows.addWidget(label)
            self.rows.addWidget(progress)
            descriptions.append(f"{item.name}: {item.plays} {display_unit}")
        self.setAccessibleDescription("; ".join(descriptions))


class BucketChart(QGroupBox):
    """Native vertical-bar chart with a complete visible text equivalent."""

    def __init__(self, title: str, *, columns: int) -> None:
        """Create a chart panel that remains meaningful without color."""
        super().__init__(title)
        self.columns = columns
        layout = QVBoxLayout(self)
        self.bars_widget = QWidget()
        self.bars = QGridLayout(self.bars_widget)
        self.bars.setContentsMargins(0, 4, 0, 0)
        self.bars.setHorizontalSpacing(3)
        self.bars.setVerticalSpacing(8)
        layout.addWidget(self.bars_widget)
        self.values_label = QLabel("No listening history yet.")
        self.values_label.setObjectName("chartValues")
        self.values_label.setWordWrap(True)
        layout.addWidget(self.values_label)
        self.setAccessibleName(title)

    def set_buckets(self, buckets: Sequence[TimeBucket]) -> None:
        """Render ordered time buckets and expose every value as text."""
        _clear_layout(self.bars)
        maximum = max((bucket.plays for bucket in buckets), default=0)
        descriptions: list[str] = []
        for index, bucket in enumerate(buckets):
            unit = "play" if bucket.plays == 1 else "plays"
            column_widget = QWidget()
            column = QVBoxLayout(column_widget)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(3)
            bar = QProgressBar()
            bar.setOrientation(Qt.Orientation.Vertical)
            bar.setRange(0, max(maximum, 1))
            bar.setValue(bucket.plays)
            bar.setTextVisible(False)
            bar.setMinimumHeight(74)
            bar.setMinimumWidth(8)
            bar.setMaximumWidth(28)
            bar.setAccessibleName(bucket.label)
            bar.setAccessibleDescription(f"{bucket.plays} {unit}")
            bar.setToolTip(f"{bucket.label}: {bucket.plays} {unit}")
            short_label = bucket.label[:2] if ":00" in bucket.label else bucket.label[:3]
            label = QLabel(short_label)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            label.setMinimumWidth(0)
            label.setSizePolicy(
                QSizePolicy.Policy.Ignored,
                QSizePolicy.Policy.Preferred,
            )
            label.setToolTip(bucket.label)
            column.addWidget(bar, 1, Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(label)
            self.bars.addWidget(
                column_widget,
                index // self.columns,
                index % self.columns,
            )
            self.bars.setColumnStretch(index % self.columns, 1)
            descriptions.append(f"{bucket.label}: {bucket.plays}")

        text = " · ".join(descriptions) if descriptions else "No listening history yet."
        self.values_label.setText(text)
        self.values_label.setAccessibleName(f"{self.title()} values")
        self.setAccessibleDescription(text)


class OverviewPanel(QWidget):
    """Scrollable overview with metrics, rankings, and time charts."""

    def __init__(self) -> None:
        """Build the loading/empty and populated overview states."""
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack)

        self.message_page = QWidget()
        message_layout = QVBoxLayout(self.message_page)
        message_layout.addStretch()
        heading = QLabel("Overview")
        heading.setObjectName("emptyStateTitle")
        self.message = QLabel("Your local listening overview will appear here.")
        self.message.setObjectName("mutedText")
        self.message.setWordWrap(True)
        self.message.setAccessibleName("Overview status")
        message_layout.addWidget(heading)
        message_layout.addWidget(self.message)
        message_layout.addStretch()
        self.stack.addWidget(self.message_page)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setAccessibleName("Listening overview")
        content = QWidget()
        content.setMinimumWidth(0)
        content.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(8, 10, 8, 8)
        content_layout.setSpacing(12)

        metrics = QGridLayout()
        metrics.setSpacing(8)
        self.total_plays = MetricCard("Observed plays")
        self.unique_tracks = MetricCard("Unique tracks")
        self.listening_hours = MetricCard("Estimated hours in observed plays")
        self.repeat_ratio = MetricCard("Repeat ratio")
        metrics.addWidget(self.total_plays, 0, 0)
        metrics.addWidget(self.unique_tracks, 0, 1)
        metrics.addWidget(self.listening_hours, 1, 0)
        metrics.addWidget(self.repeat_ratio, 1, 1)
        content_layout.addLayout(metrics)

        self.coverage_note = QLabel()
        self.coverage_note.setObjectName("insightsNote")
        self.coverage_note.setWordWrap(True)
        self.coverage_note.setAccessibleName("Listening data coverage")
        content_layout.addWidget(self.coverage_note)

        rankings = QGridLayout()
        rankings.setSpacing(8)
        self.top_tracks = RankedList("Top tracks in observed plays")
        self.top_artists = RankedList("Top artists in observed plays")
        rankings.addWidget(self.top_tracks, 0, 0)
        rankings.addWidget(self.top_artists, 0, 1)
        rankings.setColumnStretch(0, 1)
        rankings.setColumnStretch(1, 1)
        content_layout.addLayout(rankings)

        self.hour_chart = BucketChart("Observed plays by local hour", columns=12)
        self.weekday_chart = BucketChart("Observed plays by weekday", columns=7)
        content_layout.addWidget(self.hour_chart)
        content_layout.addWidget(self.weekday_chart)

        self.dataset_note = QLabel(
            "Collection counts can overlap: the same Spotify item may appear in "
            "Liked Songs, Playlist Tracks, and Top Tracks. These totals count items "
            "separately within each collection, not unique songs."
        )
        self.dataset_note.setObjectName("insightsNote")
        self.dataset_note.setWordWrap(True)
        self.dataset_note.setAccessibleName("Archive collection count explanation")
        content_layout.addWidget(self.dataset_note)
        self.dataset_counts = RankedList("Archive items by collection")
        content_layout.addWidget(self.dataset_counts)
        self.generated_at = QLabel()
        self.generated_at.setObjectName("mutedText")
        content_layout.addWidget(self.generated_at)
        content_layout.addStretch()
        scroll.setWidget(content)
        self.content_page = scroll
        self.stack.addWidget(self.content_page)

    def set_message(self, message: str) -> None:
        """Show a loading, empty, or error message."""
        self.message.setText(message)
        self.stack.setCurrentWidget(self.message_page)

    def set_overview(self, overview: ArchiveOverview) -> None:
        """Populate all overview controls from the typed core result."""
        listening = overview.listening
        self.total_plays.set_value(f"{listening.total_plays:,}")
        self.unique_tracks.set_value(f"{listening.unique_tracks:,}")
        self.listening_hours.set_value(f"{listening.estimated_listening_hours:,.2f}")
        self.repeat_ratio.set_value(f"{listening.repeat_ratio:.0%}")
        self.coverage_note.setText(_coverage_text(listening))
        self.coverage_note.setAccessibleDescription(self.coverage_note.text())
        self.top_tracks.set_items(listening.top_tracks)
        self.top_artists.set_items(listening.top_artists)
        self.hour_chart.set_buckets(listening.plays_by_hour)
        self.weekday_chart.set_buckets(listening.plays_by_weekday)
        dataset_items = tuple(
            RankedPlay(name=item.dataset.replace("_", " ").title(), plays=item.records)
            for item in overview.dataset_counts
        )
        self.dataset_counts.set_items(dataset_items, unit="items")
        self.generated_at.setText(f"Calculated locally · {overview.generated_at}")
        self.setAccessibleName(
            f"Listening overview, {listening.total_plays} plays, "
            f"{listening.unique_tracks} unique tracks"
        )
        self.stack.setCurrentWidget(self.content_page)


def _coverage_text(listening: ListeningOverview) -> str:
    """Describe the exact observed range and Spotify API sampling limit."""
    first = listening.first_played_at
    latest = listening.latest_played_at
    total = listening.total_plays
    if first is None or latest is None or total == 0:
        return "No Spotify Recently Played events have been observed yet."
    return (
        f"Based on {total:,} play events observed from "
        f"{_display_local_timestamp(first)} to {_display_local_timestamp(latest)}. "
        "This is not a complete multi-month listening history: Spotify Recently "
        "Played returns at most 50 events per request, and later exports append newly "
        "observed plays. The Export time range applies to Spotify Top Tracks and Top "
        "Artists—not to this overview. Estimated hours sum full track durations because "
        "Spotify does not report how many seconds of each play were heard."
    )


def _display_local_timestamp(value: str) -> str:
    """Render one Spotify timestamp in the user's local time zone."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return value
    return parsed.strftime("%b %d, %Y %H:%M")


def _clear_layout(layout: QLayout) -> None:
    """Remove dynamic widgets and nested layouts from a Qt layout."""
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        child_layout = cast(QLayout | None, item.layout())
        if child_layout is not None:
            _clear_layout(child_layout)
