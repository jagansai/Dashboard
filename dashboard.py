"""A small, local notes and tasks dashboard."""

import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QDate, QDateTime, QLocale, QTime, QTimer, Qt
from PyQt6.QtGui import QIcon, QTextCharFormat
from PyQt6.QtWidgets import (
    QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDateEdit, QDialog,
    QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QTextEdit, QTimeEdit, QToolButton, QVBoxLayout, QWidget,
)

import sqlconstants as sql


DATE_FORMAT = "%Y-%m-%d %H:%M"
CHECK_INTERVAL_MS = 15_000


def parse_due(value):
    """Return a normalized local date and time, or None for a plain note."""
    value = value.strip()
    if not value:
        return None
    try:
        parsed = datetime.strptime(value, DATE_FORMAT)
    except ValueError as exc:
        raise ValueError("Use a valid due date and time in YYYY-MM-DD HH:MM format.") from exc
    if parsed.strftime(DATE_FORMAT) != value:
        raise ValueError("Use a valid due date and time in YYYY-MM-DD HH:MM format.")
    return value


def data_path():
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / "NotesDashboard" / "dashboard.sqlite3"


class Store:
    def __init__(self, path):
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        _ = self.connection.execute(sql.ENABLE_FOREIGN_KEYS)
        with self.connection:
            _ = self.connection.execute(sql.BEGIN_MIGRATION)
            _ = self.connection.execute(sql.CREATE_STUDENTS)
            _ = self.connection.execute(sql.CREATE_ITEMS)
            columns = self.connection.execute(sql.ITEM_COLUMNS).fetchall()
            if not any(column["name"] == "assigned_student_id" for column in columns):
                _ = self.connection.execute(sql.ADD_ASSIGNED_STUDENT)

    def add_student(self, name):
        name = name.strip()
        if not name:
            raise ValueError("Enter a student name.")
        try:
            with self.connection:
                cursor = self.connection.execute(sql.INSERT_STUDENT, (name,))
        except sqlite3.IntegrityError as exc:
            raise ValueError("A student with that name already exists.") from exc
        return cursor.lastrowid

    def list_students(self):
        return self.connection.execute(sql.LIST_STUDENTS).fetchall()

    def save(self, title, notes, due, item_id=None, assigned_student_id=None):
        title = title.strip()
        if not title:
            raise ValueError("Enter a title.")
        due = parse_due(due)
        with self.connection:
            if item_id is None:
                _ = self.connection.execute(
                    sql.INSERT_ITEM,
                    (title, notes.strip(), due, assigned_student_id),
                )
            else:
                _ = self.connection.execute(
                    sql.UPDATE_ITEM,
                    (title, notes.strip(), due, assigned_student_id, due, item_id),
                )

    def list_items(self, query=""):
        # Escape LIKE metacharacters so search treats the user's text literally.
        text = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{text}%"
        return self.connection.execute(
            sql.LIST_ITEMS,
            (pattern, pattern, pattern, pattern, pattern),
        ).fetchall()

    def due_items(self, now):
        return self.connection.execute(
            sql.DUE_ITEMS,
            (now.strftime(DATE_FORMAT),),
        ).fetchall()

    def mark_alerted(self, items):
        with self.connection:
            _ = self.connection.executemany(
                sql.MARK_ALERTED,
                [(item["id"], item["due_at"]) for item in items],
            )

    def set_completed(self, item_id, completed):
        with self.connection:
            _ = self.connection.execute(
                sql.SET_COMPLETED, (int(completed), item_id)
            )

    def delete(self, item_id):
        with self.connection:
            _ = self.connection.execute(sql.DELETE_ITEM, (item_id,))

    def close(self):
        self.connection.close()


class ItemDialog(QDialog):
    def __init__(self, parent, store, item=None):
        super().__init__(parent)
        self.store = store
        self.item = item
        self.setWindowTitle("Edit item" if item else "New item")
        self.resize(520, 390)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.title_input = QLineEdit()
        self.notes_input = QTextEdit()
        self.due_enabled = QCheckBox("Set due date and time")
        self.date_input = QDateEdit()
        self.date_input.setDateRange(QDate(1, 1, 1), QDate(9999, 12, 31))
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.date_input.setCalendarPopup(True)
        calendar = self.date_input.calendarWidget()
        if calendar is None:
            raise RuntimeError("The date editor has no calendar.")
        weekend_format = QTextCharFormat()
        calendar.setWeekdayTextFormat(Qt.DayOfWeek.Saturday, weekend_format)
        calendar.setWeekdayTextFormat(Qt.DayOfWeek.Sunday, weekend_format)
        self.date_input.setDate(QDate.currentDate())
        self.time_input = QTimeEdit()
        self.time_input.setLocale(QLocale("en_US"))
        self.time_input.setDisplayFormat("hh:mm AP")
        self.time_input.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        now = QTime.currentTime()
        self.time_input.setTime(QTime(now.hour(), now.minute()))
        self.time_up = QToolButton()
        self.time_up.setObjectName("timeUp")
        self.time_up.setAccessibleName("Increase selected time section")
        self.time_up.setArrowType(Qt.ArrowType.UpArrow)
        self.time_down = QToolButton()
        self.time_down.setObjectName("timeDown")
        self.time_down.setAccessibleName("Decrease selected time section")
        self.time_down.setArrowType(Qt.ArrowType.DownArrow)
        for button in (self.time_up, self.time_down):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setFixedSize(24, 18)
            button.setAutoRepeat(True)
            button.setEnabled(False)
            _ = self.due_enabled.toggled.connect(button.setEnabled)
        _ = self.time_up.clicked.connect(self.time_input.stepUp)
        _ = self.time_down.clicked.connect(self.time_input.stepDown)
        time_buttons = QVBoxLayout()
        time_buttons.setSpacing(0)
        time_buttons.addWidget(self.time_up)
        time_buttons.addWidget(self.time_down)
        self.date_input.setEnabled(False)
        self.time_input.setEnabled(False)
        _ = self.due_enabled.toggled.connect(self.date_input.setEnabled)
        _ = self.due_enabled.toggled.connect(self.time_input.setEnabled)
        due_controls = QHBoxLayout()
        due_controls.addWidget(self.date_input)
        due_controls.addWidget(self.time_input)
        due_controls.addLayout(time_buttons)
        self.assigned_input = QComboBox()
        self.load_students()
        add_student_button = QPushButton("Add student")
        _ = add_student_button.clicked.connect(self.add_student)
        student_controls = QHBoxLayout()
        student_controls.addWidget(self.assigned_input, 1)
        student_controls.addWidget(add_student_button)
        form.addRow("Title", self.title_input)
        form.addRow("Assigned to", student_controls)
        form.addRow("Notes", self.notes_input)
        form.addRow("Due (local time)", self.due_enabled)
        form.addRow("", due_controls)
        layout.addLayout(form)
        layout.addWidget(QLabel("Leave the due date unchecked for a note without a reminder."))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        _ = buttons.accepted.connect(self.save)
        _ = buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if item:
            self.title_input.setText(item["title"])
            self.notes_input.setPlainText(item["notes"])
            if item["due_at"]:
                due = QDateTime.fromString(item["due_at"], "yyyy-MM-dd HH:mm")
                if not due.isValid():
                    raise ValueError(f"Invalid stored due date: {item['due_at']}")
                self.date_input.setDate(due.date())
                self.time_input.setTime(due.time())
                self.due_enabled.setChecked(True)
            self.assigned_input.setCurrentIndex(
                self.assigned_input.findData(item["assigned_student_id"])
            )
        self.title_input.setFocus()

    def load_students(self, selected_id=None):
        self.assigned_input.clear()
        self.assigned_input.addItem("Unassigned", None)
        for student in self.store.list_students():
            self.assigned_input.addItem(student["name"], student["id"])
        self.assigned_input.setCurrentIndex(self.assigned_input.findData(selected_id))

    def add_student(self):
        name, accepted = QInputDialog.getText(self, "Add student", "Student name:")
        if not accepted:
            return
        try:
            student_id = self.store.add_student(name)
            self.load_students(student_id)
        except ValueError as exc:
            _ = QMessageBox.warning(self, "Check student name", str(exc))
        except sqlite3.Error as exc:
            _ = QMessageBox.critical(self, "Could not save student", str(exc))

    def save(self):
        try:
            due = ""
            if self.due_enabled.isChecked():
                self.date_input.interpretText()
                self.time_input.interpretText()
                due = (f"{self.date_input.date().toString('yyyy-MM-dd')} "
                       f"{self.time_input.time().toString('HH:mm')}")
            self.store.save(
                self.title_input.text(), self.notes_input.toPlainText(), due,
                self.item["id"] if self.item else None, self.assigned_input.currentData(),
            )
        except ValueError as exc:
            _ = QMessageBox.warning(self, "Check your entry", str(exc))
            return
        except sqlite3.Error as exc:
            _ = QMessageBox.critical(self, "Could not save", str(exc))
            return
        self.accept()


class Dashboard(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.items = []
        self.showing_reminders = False
        self.setWindowTitle("Notes Dashboard")
        self.resize(1000, 650)
        self.setMinimumSize(720, 480)

        page = QWidget()
        page.setObjectName("page")
        self.setCentralWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(12)
        heading = QLabel("Notes Dashboard")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        subtitle = QLabel("Your tasks, notes, and reminders in one place.")
        subtitle.setObjectName("muted")
        layout.addWidget(subtitle)

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, student, notes, due date, or status")
        _ = self.search.textChanged.connect(lambda: self.run_action(self.refresh))
        toolbar.addWidget(self.search)
        add_button = QPushButton("New item")
        add_button.setObjectName("primary")
        _ = add_button.clicked.connect(lambda: self.run_action(self.add_item))
        toolbar.addWidget(add_button)
        layout.addLayout(toolbar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Title", "Assigned to", "Due (local)", "Status", "Notes"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        vertical_header = self.table.verticalHeader()
        header = self.table.horizontalHeader()
        if vertical_header is None or header is None:
            raise RuntimeError("The dashboard table headers could not be created.")
        vertical_header.setVisible(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((220, 125, 145, 95, 300)):
            self.table.setColumnWidth(column, width)
        _ = header.sectionHandleDoubleClicked.connect(self.table.resizeColumnToContents)
        _ = self.table.cellDoubleClicked.connect(lambda _row, _column: self.run_action(self.edit_item))
        layout.addWidget(self.table)

        actions = QHBoxLayout()
        for label, action in (
            ("Edit", self.edit_item), ("Complete / reopen", self.toggle_completed),
            ("Delete", self.delete_item),
        ):
            button = QPushButton(label)
            _ = button.clicked.connect(lambda _checked=False, fn=action: self.run_action(fn))
            actions.addWidget(button)
        actions.addStretch()
        self.count = QLabel()
        actions.addWidget(self.count)
        layout.addLayout(actions)
        hint = QLabel("Reminders appear while this app is open. Missed reminders appear on reopening.")
        hint.setObjectName("muted")
        layout.addWidget(hint)
        style_path = Path(__file__).resolve().with_name("dashboard.qss")
        self.setStyleSheet(style_path.read_text(encoding="utf-8"))

        self.refresh()
        self.timer = QTimer(self)
        _ = self.timer.timeout.connect(lambda: self.run_action(self.check_reminders))
        self.timer.start(CHECK_INTERVAL_MS)
        QTimer.singleShot(500, lambda: self.run_action(self.check_reminders))

    def run_action(self, action):
        try:
            action()
        except sqlite3.Error as exc:
            _ = QMessageBox.critical(self, "Database error", str(exc))
        except ValueError as exc:
            _ = QMessageBox.critical(self, "Dashboard error", str(exc))

    def refresh(self):
        selected = self.selected_item(show_message=False)
        selected_id = selected["id"] if selected else None
        self.items = self.store.list_items(self.search.text())
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.table.setRowCount(len(self.items))
        for row_number, row in enumerate(self.items):
            values = (
                row["title"], row["assigned_student"] or "", row["due_at"] or "",
                "Completed" if row["completed"] else "Open", " ".join(row["notes"].split()),
            )
            for column, value in enumerate(values):
                self.table.setItem(row_number, column, QTableWidgetItem(value))
            if row["id"] == selected_id:
                self.table.selectRow(row_number)
        self.count.setText(f"{len(self.items)} item{'s' if len(self.items) != 1 else ''}")

    def selected_item(self, show_message=True):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.items):
            if show_message:
                _ = QMessageBox.information(self, "Select an item", "Select an item first.")
            return None
        return self.items[row]

    def add_item(self):
        if ItemDialog(self, self.store).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.check_reminders()

    def edit_item(self):
        item = self.selected_item()
        if item and ItemDialog(self, self.store, item).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.check_reminders()

    def toggle_completed(self):
        item = self.selected_item()
        if item:
            self.store.set_completed(item["id"], not item["completed"])
            self.refresh()
            self.check_reminders()

    def delete_item(self):
        item = self.selected_item()
        if item and QMessageBox.question(
            self, "Delete item", f"Delete '{item['title']}'? This cannot be undone."
        ) == QMessageBox.StandardButton.Yes:
            self.store.delete(item["id"])
            self.refresh()

    def check_reminders(self):
        if self.showing_reminders:
            return
        self.showing_reminders = True
        try:
            due = self.store.due_items(datetime.now())
            if due:
                lines = [f"{item['due_at']}  -  {item['title']}" for item in due]
                _ = QMessageBox.information(self, "Due reminders", "\n".join(lines))
                self.store.mark_alerted(due)
        finally:
            self.showing_reminders = False


def main():
    app = QApplication(sys.argv)
    icon_path = Path(__file__).resolve().with_name("dashboard.ico")
    icon = QIcon(str(icon_path))
    if icon.isNull():
        _ = QMessageBox.critical(None, "Could not open dashboard", f"Could not load icon: {icon_path}")
        return 1
    app.setWindowIcon(icon)
    path = data_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        store = Store(path)
    except (OSError, sqlite3.Error) as exc:
        _ = QMessageBox.critical(None, "Could not open dashboard", f"Database: {path}\n\n{exc}")
        return 1
    try:
        try:
            window = Dashboard(store)
        except OSError as exc:
            _ = QMessageBox.critical(None, "Could not open dashboard", f"Could not load stylesheet: {exc}")
            return 1
        window.show()
        return app.exec()
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
