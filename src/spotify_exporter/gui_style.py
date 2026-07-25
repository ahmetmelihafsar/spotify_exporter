"""Shared Qt stylesheet for the native desktop application."""

APP_STYLESHEET = """
QMainWindow, QWidget {
    background: #121212;
    color: #f5f5f5;
    font-size: 13px;
}
QLabel#appTitle {
    color: #ffffff;
    font-size: 26px;
    font-weight: 700;
}
QLabel#appSubtitle, QLabel#setupNote {
    color: #b3b3b3;
}
QLabel#sectionTitle {
    color: #ffffff;
    font-size: 20px;
    font-weight: 700;
}
QLabel#emptyStateTitle {
    color: #ffffff;
    font-size: 16px;
    font-weight: 700;
}
QLabel#mutedText {
    color: #b3b3b3;
}
QLabel#insightsStatus {
    background: #17221c;
    border: 1px solid #2d4938;
    border-radius: 8px;
    color: #bceacb;
    padding: 9px 11px;
}
QLabel#insightsNote {
    background: #20231d;
    border: 1px solid #4a4d36;
    border-radius: 7px;
    color: #e2dfb0;
    padding: 7px 9px;
}
QFrame#metricCard {
    background: #1b1f1c;
    border: 1px solid #314036;
    border-radius: 9px;
}
QFrame#metricCard QLabel {
    background: transparent;
}
QLabel#metricValue {
    color: #ffffff;
    font-size: 22px;
    font-weight: 700;
}
QLabel#chartValues {
    color: #a9b4ac;
    font-size: 11px;
}
QScrollArea {
    border: none;
}
QTabWidget::pane {
    border: 1px solid #303030;
    border-radius: 9px;
    top: -1px;
}
QTabBar::tab {
    background: #1a1a1a;
    border: 1px solid #303030;
    color: #b3b3b3;
    min-width: 90px;
    padding: 8px 14px;
}
QTabBar::tab:selected {
    background: #243c2c;
    color: #ffffff;
    border-color: #3d6a4c;
}
QGroupBox {
    border: 1px solid #303030;
    border-radius: 10px;
    font-weight: 600;
    margin-top: 10px;
    padding: 12px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}
QLineEdit, QComboBox {
    background: #1e1e1e;
    border: 1px solid #3a3a3a;
    border-radius: 7px;
    color: #ffffff;
    selection-background-color: #1ed760;
    selection-color: #000000;
}
QLineEdit {
    min-height: 18px;
    padding: 6px 9px;
}
QComboBox {
    min-height: 18px;
    padding: 6px 34px 6px 9px;
}
QTextEdit {
    background: #1e1e1e;
    border: 1px solid #3a3a3a;
    border-radius: 7px;
    color: #ffffff;
    padding: 8px;
    selection-background-color: #1ed760;
    selection-color: #000000;
}
QTableWidget, QTreeWidget {
    alternate-background-color: #181818;
    background: #111111;
    border: 1px solid #303030;
    border-radius: 7px;
    color: #f5f5f5;
    gridline-color: #303030;
    selection-background-color: #255b38;
    selection-color: #ffffff;
}
QTreeWidget::item {
    min-height: 24px;
}
QHeaderView::section {
    background: #222222;
    border: none;
    border-bottom: 1px solid #3a3a3a;
    color: #d8d8d8;
    font-weight: 600;
    padding: 7px;
}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #1ed760;
}
QComboBox::drop-down {
    border: none;
    width: 28px;
}
QProgressBar {
    background: #242424;
    border: 1px solid #343434;
    border-radius: 4px;
    color: #ffffff;
    min-height: 16px;
    text-align: center;
}
QProgressBar::chunk {
    background: #1ed760;
    border-radius: 3px;
}
QPushButton {
    background: #2a2a2a;
    border: 1px solid #404040;
    border-radius: 7px;
    color: #ffffff;
    min-height: 18px;
    padding: 6px 11px;
}
QPushButton:hover {
    background: #353535;
    border-color: #606060;
}
QPushButton:disabled {
    color: #777777;
    background: #1b1b1b;
}
QPushButton#primaryButton {
    background: #1ed760;
    border-color: #1ed760;
    color: #07150b;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background: #3be477;
}
"""
