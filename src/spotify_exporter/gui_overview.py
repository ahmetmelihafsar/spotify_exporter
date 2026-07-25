"""Accessible Qt widgets for the local listening overview."""

from collections.abc import Sequence
from typing import cast

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.insight_models import ArchiveOverview, RankedPlay, TimeBucket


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

    def __init__(self, title: str) -> None:
        """Create a chart panel that remains meaningful without color."""
        super().__init__(title)
        layout = QVBoxLayout(self)
        self.bars_widget = QWidget()
        self.bars = QHBoxLayout(self.bars_widget)
        self.bars.setContentsMargins(0, 4, 0, 0)
        self.bars.setSpacing(3)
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
        for bucket in buckets:
            unit = "play" if bucket.plays == 1 else "plays"
            column = QVBoxLayout()
            bar = QProgressBar()
            bar.setOrientation(Qt.Orientation.Vertical)
            bar.setRange(0, max(maximum, 1))
            bar.setValue(bucket.plays)
            bar.setTextVisible(False)
            bar.setMinimumHeight(74)
            bar.setAccessibleName(bucket.label)
            bar.setAccessibleDescription(f"{bucket.plays} {unit}")
            bar.setToolTip(f"{bucket.label}: {bucket.plays} {unit}")
            short_label = bucket.label[:2] if ":00" in bucket.label else bucket.label[:3]
            label = QLabel(short_label)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            label.setToolTip(bucket.label)
            column.addWidget(bar, 1, Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(label)
            self.bars.addLayout(column, 1)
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
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setAccessibleName("Listening overview")
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(12)

        metrics = QGridLayout()
        metrics.setSpacing(8)
        self.total_plays = MetricCard("Total archived plays")
        self.unique_tracks = MetricCard("Unique tracks")
        self.listening_hours = MetricCard("Estimated listening hours")
        self.repeat_ratio = MetricCard("Repeat ratio")
        metrics.addWidget(self.total_plays, 0, 0)
        metrics.addWidget(self.unique_tracks, 0, 1)
        metrics.addWidget(self.listening_hours, 1, 0)
        metrics.addWidget(self.repeat_ratio, 1, 1)
        content_layout.addLayout(metrics)

        rankings = QHBoxLayout()
        rankings.setSpacing(8)
        self.top_tracks = RankedList("Top tracks")
        self.top_artists = RankedList("Top artists")
        rankings.addWidget(self.top_tracks, 1)
        rankings.addWidget(self.top_artists, 1)
        content_layout.addLayout(rankings)

        self.hour_chart = BucketChart("Plays by local hour")
        self.weekday_chart = BucketChart("Plays by weekday")
        content_layout.addWidget(self.hour_chart)
        content_layout.addWidget(self.weekday_chart)

        self.dataset_counts = RankedList("Archive records by dataset")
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
        self.top_tracks.set_items(listening.top_tracks)
        self.top_artists.set_items(listening.top_artists)
        self.hour_chart.set_buckets(listening.plays_by_hour)
        self.weekday_chart.set_buckets(listening.plays_by_weekday)
        dataset_items = tuple(
            RankedPlay(name=item.dataset.replace("_", " ").title(), plays=item.records)
            for item in overview.dataset_counts
        )
        self.dataset_counts.set_items(dataset_items, unit="records")
        self.generated_at.setText(f"Calculated locally · {overview.generated_at}")
        self.setAccessibleName(
            f"Listening overview, {listening.total_plays} plays, "
            f"{listening.unique_tracks} unique tracks"
        )
        self.stack.setCurrentWidget(self.content_page)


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
