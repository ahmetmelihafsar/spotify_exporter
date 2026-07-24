import sys

from loguru import logger
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.core import ExportRequest, SpotifyExporterCore


class ExportWorker(QThread):
    """
    Background worker thread to run the core export logic
    without blocking the GUI.
    """

    log_signal = Signal(str)
    finished_signal = Signal()

    def __init__(self, request: ExportRequest, core: SpotifyExporterCore) -> None:
        super().__init__()
        self.request = request
        self.core = core

    def run(self) -> None:
        self.log_signal.emit("Authenticating and fetching data... (This may take a moment)")
        try:
            messages = self.core.execute_export(self.request)
            for msg in messages:
                self.log_signal.emit(msg)
        except Exception as e:
            self.log_signal.emit(f"Error during export: {e}")
            logger.exception("GUI Export Worker Failed")
        finally:
            self.finished_signal.emit()


class SpotifyExporterGUI(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Spotify Data Exporter")
        self.setMinimumSize(500, 400)
        self.core = SpotifyExporterCore()

        self._init_ui()

    def _init_ui(self) -> None:
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        setup_note = QLabel(
            "First run: configure a Spotify Developer Web API app, add "
            "http://127.0.0.1:8080/callback, and set SPOTIPY_CLIENT_ID."
        )
        setup_note.setWordWrap(True)
        main_layout.addWidget(setup_note)

        # Form Layout for inputs
        form_layout = QFormLayout()

        self.data_combo = QComboBox()
        self.data_combo.addItems(["liked_songs", "playlists", "top_tracks", "top_artists", "all"])
        form_layout.addRow("Data Type:", self.data_combo)

        self.format_combo = QComboBox()
        self.format_combo.addItems(["csv", "json", "both"])
        form_layout.addRow("Format:", self.format_combo)

        self.time_range_combo = QComboBox()
        self.time_range_combo.addItems(["short_term", "medium_term", "long_term"])
        self.time_range_combo.setCurrentText("medium_term")
        form_layout.addRow("Time Range:", self.time_range_combo)

        self.out_dir_input = QLineEdit("exports")
        form_layout.addRow("Output Directory:", self.out_dir_input)

        main_layout.addLayout(form_layout)

        # Export Button
        btn_layout = QHBoxLayout()
        self.export_btn = QPushButton("Export Data")
        self.export_btn.clicked.connect(self.start_export)
        btn_layout.addStretch()
        btn_layout.addWidget(self.export_btn)
        main_layout.addLayout(btn_layout)

        # Log Output
        self.log_output = QTextEdit()
        self.log_output.setReadOnly(True)
        main_layout.addWidget(self.log_output)

    def start_export(self) -> None:
        data_type = self.data_combo.currentText()
        export_format = self.format_combo.currentText()
        time_range = self.time_range_combo.currentText()
        out_dir = self.out_dir_input.text()

        req = ExportRequest(
            data_type=data_type,  # type: ignore
            format=export_format,  # type: ignore
            time_range=time_range,  # type: ignore
            out_dir=out_dir,
        )

        self.export_btn.setEnabled(False)
        self.log_output.clear()

        # Create and start the worker thread
        self.worker = ExportWorker(req, self.core)
        self.worker.log_signal.connect(self.append_log)
        self.worker.finished_signal.connect(self.on_export_finished)
        self.worker.start()

    def append_log(self, message: str) -> None:
        self.log_output.append(message)

    def on_export_finished(self) -> None:
        self.export_btn.setEnabled(True)


def main() -> None:
    app = QApplication(sys.argv)

    # Configure app style
    app.setStyle("Fusion")

    window = SpotifyExporterGUI()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
