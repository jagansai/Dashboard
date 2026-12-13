import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtCore import QDate, QPoint, QTime, Qt
from PyQt6.QtGui import QColor, QPalette, QValidator
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QDateTimeEdit, QHeaderView,
)

from dashboard import Dashboard, ItemDialog, Store, parse_due


class DashboardStoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "dashboard.sqlite3"
        self.store = Store(self.path)

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_persistence_search_and_delete(self):
        self.store.save("Buy milk", "Get 100% whole milk", "2027-01-15 09:30")
        self.store.save("Project", "first_line", "")
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(len(self.store.list_items()), 2)
        self.assertEqual(self.store.list_items("MILK")[0]["title"], "Buy milk")
        self.assertEqual(self.store.list_items("2027-01")[0]["title"], "Buy milk")
        self.assertEqual(self.store.list_items("%")[0]["title"], "Buy milk")
        self.assertEqual(self.store.list_items("_")[0]["title"], "Project")
        self.assertEqual(len(self.store.list_items("missing")), 0)
        self.store.delete(self.store.list_items("Project")[0]["id"])
        self.assertEqual(len(self.store.list_items()), 1)

    def test_reminders_are_persistent_and_due_date_edits_rearm_them(self):
        now = datetime(2027, 1, 15, 9, 30)
        self.store.save("Due", "details", "2027-01-15 09:30")
        self.store.save("Later", "", "2027-01-15 09:31")
        self.store.save("Note", "", "")
        due = self.store.due_items(now)
        self.assertEqual([item["title"] for item in due], ["Due"])
        item_id = due[0]["id"]
        self.store.mark_alerted(due)
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(self.store.due_items(now), [])
        self.store.save("Edited title", "", "2027-01-15 09:30", item_id)
        self.assertEqual(self.store.due_items(now), [])
        self.store.save("Edited title", "", "2027-01-15 09:29", item_id)
        self.assertEqual([item["id"] for item in self.store.due_items(now)], [item_id])
        self.store.set_completed(item_id, True)
        self.assertEqual(self.store.due_items(now), [])
        self.assertEqual(self.store.list_items("completed")[0]["id"], item_id)
        self.store.set_completed(item_id, False)
        self.assertEqual([item["id"] for item in self.store.due_items(now)], [item_id])

    def test_mark_alerted_does_not_acknowledge_changed_due_date(self):
        self.store.save("Task", "", "2027-01-15 09:00")
        due = self.store.due_items(datetime(2027, 1, 15, 10))
        self.store.save("Task", "", "2027-01-15 09:30", due[0]["id"])
        self.store.mark_alerted(due)
        self.assertEqual(len(self.store.due_items(datetime(2027, 1, 15, 10))), 1)

    def test_invalid_input_is_rejected(self):
        for value in ("2027-02-29 10:00", "2027-1-01 10:00", "2027-01-01", "tomorrow"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _ = parse_due(value)
        with self.assertRaises(ValueError):
            self.store.save("  ", "note", "")
        self.assertEqual(self.store.list_items(), [])

    def test_students_are_saved_assigned_searchable_and_reusable(self):
        ada_id = self.store.add_student("  Ada  ")
        bob_id = self.store.add_student("Bob")
        for invalid in ("", "  ", "ada"):
            with self.subTest(name=invalid), self.assertRaises(ValueError):
                _ = self.store.add_student(invalid)
        self.store.save("Homework", "read", "2027-01-15 09:30", assigned_student_id=ada_id)
        self.store.save("Project", "", "", assigned_student_id=ada_id)
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual([student["name"] for student in self.store.list_students()], ["Ada", "Bob"])
        self.assertEqual(len(self.store.list_items("ADA")), 2)
        homework = self.store.list_items("Homework")[0]
        self.assertEqual(homework["assigned_student"], "Ada")
        self.store.save("Homework", "read", "2027-01-15 09:30", homework["id"], bob_id)
        self.assertEqual(self.store.list_items("Bob")[0]["title"], "Homework")
        self.store.save("Homework", "read", "2027-01-15 09:30", homework["id"])
        self.assertIsNone(self.store.list_items("Homework")[0]["assigned_student"])
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.save("Invalid", "", "", assigned_student_id=999)

    def test_existing_database_is_migrated_without_losing_items(self):
        old_path = Path(self.directory.name) / "old.sqlite3"
        with closing(sqlite3.connect(old_path)) as connection, connection:
            _ = connection.execute(
                """CREATE TABLE items (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                    due_at TEXT, completed INTEGER NOT NULL DEFAULT 0, alerted INTEGER NOT NULL DEFAULT 0
                )"""
            )
            _ = connection.execute(
                "INSERT INTO items VALUES (1, 'Existing', 'Keep me', '2027-01-15 09:30', 0, 1)"
            )
        migrated = Store(old_path)
        try:
            item = migrated.list_items()[0]
            self.assertEqual((item["title"], item["notes"], item["alerted"]),
                             ("Existing", "Keep me", 1))
            self.assertIsNone(item["assigned_student"])
            self.assertEqual(migrated.due_items(datetime(2028, 1, 1)), [])
            student_id = migrated.add_student("Sam")
            migrated.save(item["title"], item["notes"], item["due_at"], item["id"], student_id)
        finally:
            migrated.close()
        migrated = Store(old_path)
        try:
            self.assertEqual(migrated.list_items()[0]["assigned_student"], "Sam")
        finally:
            migrated.close()

    def test_dialog_uses_light_background_and_saves_student_selection(self):
        app = QApplication.instance()
        if app is None:
            app = QApplication([])
        if not isinstance(app, QApplication):
            raise RuntimeError("The test requires a QApplication.")
        old_palette = app.palette()
        palette = QPalette(old_palette)
        palette.setColor(QPalette.ColorRole.Window, QColor("#202020"))
        app.setPalette(palette)
        window = Dashboard(self.store)
        dialog = ItemDialog(window, self.store)
        try:
            dialog.show()
            app.processEvents()
            self.assertEqual(dialog.grab().toImage().pixelColor(4, 4).name(), "#f3f5f9")
            self.assertIsNone(dialog.assigned_input.currentData())
            with patch("dashboard.QInputDialog.getText", return_value=("Ada", True)):
                dialog.add_student()
            self.assertEqual(dialog.assigned_input.currentText(), "Ada")
            dialog.title_input.setText("Homework")
            dialog.save()
            self.assertEqual(self.store.list_items()[0]["assigned_student"], "Ada")
            edit = ItemDialog(window, self.store, self.store.list_items()[0])
            self.assertEqual(edit.assigned_input.currentText(), "Ada")
            edit.reject()
            canceled = ItemDialog(window, self.store)
            with patch("dashboard.QInputDialog.getText", return_value=("Bob", True)):
                canceled.add_student()
            canceled.reject()
            self.assertEqual([row["name"] for row in self.store.list_students()], ["Ada", "Bob"])
        finally:
            _ = dialog.close()
            _ = window.close()
            app.setPalette(old_palette)

    def test_due_picker_entry_edit_and_removal(self):
        app = QApplication.instance()
        if app is None:
            app = QApplication([])
        if not isinstance(app, QApplication):
            raise RuntimeError("The test requires a QApplication.")
        window = Dashboard(self.store)
        dialog = ItemDialog(window, self.store)
        try:
            dialog.show()
            dialog.activateWindow()
            # PyQt6 stubs describe QTest namespace functions as instance methods.
            QTest.qWait(50)  # pyright: ignore[reportCallIssue]
            self.assertFalse(dialog.due_enabled.isChecked())
            self.assertFalse(dialog.date_input.isEnabled())
            self.assertFalse(dialog.time_input.isEnabled())
            self.assertFalse(dialog.time_up.isEnabled())
            self.assertFalse(dialog.time_down.isEnabled())
            dialog.title_input.setText("Task")
            dialog.due_enabled.setChecked(True)
            self.assertTrue(dialog.date_input.calendarPopup())
            calendar = dialog.date_input.calendarWidget()
            if calendar is None:
                raise RuntimeError("The date editor has no calendar.")
            selected_date = QDate(2030, 3, 5)
            calendar.setSelectedDate(selected_date)
            calendar.clicked.emit(selected_date)
            self.assertEqual(dialog.date_input.date(), selected_date)
            dialog.time_input.setFocus()
            QTest.qWait(20)  # pyright: ignore[reportCallIssue]
            QTest.keyClicks(dialog.time_input, "02:35PM")  # pyright: ignore[reportCallIssue]
            dialog.time_input.interpretText()
            self.assertEqual(dialog.time_input.time().toString("HH:mm"), "14:35")
            self.assertEqual(dialog.time_input.text(), "02:35 PM")
            dialog.time_input.setCurrentSection(QDateTimeEdit.Section.MinuteSection)
            QTest.mouseClick(dialog.time_up, Qt.MouseButton.LeftButton)  # pyright: ignore[reportCallIssue]
            self.assertEqual(dialog.time_input.time().toString("HH:mm"), "14:36")
            QTest.mouseClick(dialog.time_down, Qt.MouseButton.LeftButton)  # pyright: ignore[reportCallIssue]
            dialog.save()
            saved = self.store.list_items()[0]
            self.assertEqual(saved["due_at"], "2030-03-05 14:35")
            self.store.mark_alerted(self.store.due_items(datetime(2031, 1, 1)))

            edit = ItemDialog(window, self.store, self.store.list_items()[0])
            self.assertTrue(edit.due_enabled.isChecked())
            self.assertEqual(edit.date_input.date(), QDate(2030, 3, 5))
            self.assertEqual(edit.time_input.time().toString("HH:mm"), "14:35")
            edit.save()
            self.assertEqual(self.store.list_items()[0]["alerted"], 1)

            edit = ItemDialog(window, self.store, self.store.list_items()[0])
            edit.due_enabled.setChecked(False)
            edit.save()
            self.assertIsNone(self.store.list_items()[0]["due_at"])
            self.assertEqual(self.store.due_items(datetime(2031, 1, 1)), [])

            note = ItemDialog(window, self.store, self.store.list_items()[0])
            self.assertFalse(note.due_enabled.isChecked())
            note.reject()
        finally:
            _ = dialog.close()
            _ = window.close()

    def test_time_am_pm_entry_and_visible_arrows(self):
        app = QApplication.instance()
        if app is None:
            app = QApplication([])
        if not isinstance(app, QApplication):
            raise RuntimeError("The test requires a QApplication.")
        old_palette = app.palette()
        palette = QPalette(old_palette)
        for role, color in (
            (QPalette.ColorRole.Window, "#202020"), (QPalette.ColorRole.Base, "#202020"),
            (QPalette.ColorRole.Text, "#f3f5f9"), (QPalette.ColorRole.WindowText, "#f3f5f9"),
            (QPalette.ColorRole.Button, "#202020"), (QPalette.ColorRole.ButtonText, "#f3f5f9"),
        ):
            palette.setColor(role, QColor(color))
        app.setPalette(palette)
        window = Dashboard(self.store)
        dialog = ItemDialog(window, self.store)
        try:
            window.show()
            dialog.show()
            dialog.activateWindow()
            dialog.due_enabled.setChecked(True)
            QTest.qWait(50)  # pyright: ignore[reportCallIssue]
            for button in (dialog.time_up, dialog.time_down):
                self.assertTrue(button.isVisible())
                self.assertTrue(button.isEnabled())
                image = button.grab().toImage()
                interior = [image.pixelColor(x, y)
                            for y in range(3, image.height() - 3)
                            for x in range(3, image.width() - 3)]
                self.assertTrue(any(max(color.red(), color.green(), color.blue()) < 180
                                    for color in interior))

            for time, text in (
                (QTime(0, 0), "12:00 AM"), (QTime(12, 0), "12:00 PM"),
                (QTime(23, 59), "11:59 PM"),
            ):
                dialog.time_input.setTime(time)
                self.assertEqual(dialog.time_input.text(), text)
            state, _, _ = dialog.time_input.validate("02:35 XM", 8)
            self.assertNotEqual(state, QValidator.State.Acceptable)

            dialog.time_input.setTime(QTime(14, 35))
            dialog.time_input.setFocus()
            QTest.qWait(20)  # pyright: ignore[reportCallIssue]
            QTest.keyClick(dialog.time_input, Qt.Key.Key_Tab)  # pyright: ignore[reportCallIssue]
            QTest.keyClick(dialog.time_input, Qt.Key.Key_Tab)  # pyright: ignore[reportCallIssue]
            self.assertEqual(dialog.time_input.currentSection(), QDateTimeEdit.Section.AmPmSection)
            QTest.keyClicks(dialog.time_input, "AM")  # pyright: ignore[reportCallIssue]
            self.assertEqual(dialog.time_input.time().toString("HH:mm"), "02:35")
            QTest.mouseClick(dialog.time_up, Qt.MouseButton.LeftButton)  # pyright: ignore[reportCallIssue]
            self.assertEqual(dialog.time_input.time().toString("HH:mm"), "14:35")
            QTest.mouseClick(dialog.time_down, Qt.MouseButton.LeftButton)  # pyright: ignore[reportCallIssue]
            self.assertEqual(dialog.time_input.time().toString("HH:mm"), "02:35")

            dialog.title_input.setText("Midnight")
            dialog.date_input.setDate(QDate(2030, 3, 5))
            dialog.time_input.setTime(QTime(0, 5))
            dialog.save()
            item = self.store.list_items()[0]
            self.assertEqual(item["due_at"], "2030-03-05 00:05")
            edit = ItemDialog(window, self.store, item)
            self.assertEqual(edit.time_input.text(), "12:05 AM")
            edit.time_input.setTime(QTime(12, 5))
            edit.save()
            self.assertEqual(self.store.list_items()[0]["due_at"], "2030-03-05 12:05")
        finally:
            _ = dialog.close()
            _ = window.close()
            app.setPalette(old_palette)

    def test_calendar_is_readable_and_selectable_in_dark_mode(self):
        app = QApplication.instance()
        if app is None:
            app = QApplication([])
        if not isinstance(app, QApplication):
            raise RuntimeError("The test requires a QApplication.")
        old_palette = app.palette()
        palette = QPalette(old_palette)
        for role, color in (
            (QPalette.ColorRole.Window, "#202020"), (QPalette.ColorRole.Base, "#202020"),
            (QPalette.ColorRole.Text, "#f3f5f9"), (QPalette.ColorRole.WindowText, "#f3f5f9"),
            (QPalette.ColorRole.Button, "#202020"), (QPalette.ColorRole.ButtonText, "#f3f5f9"),
        ):
            palette.setColor(role, QColor(color))
        app.setPalette(palette)
        window = Dashboard(self.store)
        dialog = ItemDialog(window, self.store)

        def contrast(first, second):
            def luminance(color):
                channels = (color.redF(), color.greenF(), color.blueF())
                linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                          for value in channels]
                return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
            light, dark = sorted((luminance(first), luminance(second)), reverse=True)
            return (light + 0.05) / (dark + 0.05)

        try:
            window.show()
            dialog.show()
            dialog.activateWindow()
            dialog.due_enabled.setChecked(True)
            dialog.date_input.setDate(QDate(2030, 3, 15))
            QTest.qWait(50)  # pyright: ignore[reportCallIssue]
            point = QPoint(dialog.date_input.width() - 8, dialog.date_input.height() // 2)
            QTest.mouseClick(dialog.date_input, Qt.MouseButton.LeftButton, pos=point)  # pyright: ignore[reportCallIssue]
            app.processEvents()
            calendar = dialog.date_input.calendarWidget()
            if calendar is None:
                raise RuntimeError("The date editor has no calendar.")
            self.assertTrue(calendar.isVisible())
            view = calendar.findChild(QAbstractItemView, "qt_calendar_calendarview")
            if view is None:
                raise RuntimeError("The calendar has no date grid.")
            model = view.model()
            if model is None:
                raise RuntimeError("The calendar has no date grid.")
            background = view.palette().color(QPalette.ColorRole.Base)
            for column in range(7):
                index = model.index(2, column)
                foreground = index.data(Qt.ItemDataRole.ForegroundRole)
                self.assertIsInstance(foreground, QColor)
                self.assertGreaterEqual(contrast(foreground, background), 4.5)
            self.assertGreaterEqual(
                contrast(view.palette().color(QPalette.ColorRole.HighlightedText),
                         view.palette().color(QPalette.ColorRole.Highlight)), 4.5
            )
            monday = model.index(2, 1)
            self.assertEqual(monday.data(), 4)
            tuesday = model.index(2, 2)
            viewport = view.viewport()
            if viewport is None:
                raise RuntimeError("The calendar has no viewport.")
            monday_rect = view.visualRect(monday)
            tuesday_rect = view.visualRect(tuesday)
            monday_sample = monday_rect.topLeft() + QPoint(3, 3)
            tuesday_sample = tuesday_rect.topLeft() + QPoint(3, 3)
            before = viewport.grab().toImage()
            QTest.mouseMove(viewport, monday_rect.center(), 20)  # pyright: ignore[reportCallIssue, reportArgumentType]
            app.processEvents()
            hovered = viewport.grab().toImage()
            self.assertNotEqual(hovered.pixelColor(monday_sample), before.pixelColor(monday_sample))
            self.assertGreaterEqual(
                contrast(monday.data(Qt.ItemDataRole.ForegroundRole), hovered.pixelColor(monday_sample)), 4.5
            )
            QTest.mouseMove(viewport, tuesday_rect.center(), 20)  # pyright: ignore[reportCallIssue, reportArgumentType]
            app.processEvents()
            moved = viewport.grab().toImage()
            self.assertEqual(moved.pixelColor(monday_sample), before.pixelColor(monday_sample))
            self.assertNotEqual(moved.pixelColor(tuesday_sample), before.pixelColor(tuesday_sample))
            self.assertEqual(dialog.date_input.date(), QDate(2030, 3, 15))

            selected = view.currentIndex()
            self.assertEqual(selected.data(), 15)
            selected_rect = view.visualRect(selected)
            selected_sample = selected_rect.topLeft() + QPoint(3, 3)
            selected_before = viewport.grab().toImage().pixelColor(selected_sample)
            QTest.mouseMove(viewport, selected_rect.center(), 20)  # pyright: ignore[reportCallIssue, reportArgumentType]
            app.processEvents()
            self.assertEqual(viewport.grab().toImage().pixelColor(selected_sample), selected_before)
            QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton,
                             pos=view.visualRect(monday).center())  # pyright: ignore[reportCallIssue]
            self.assertEqual(dialog.date_input.date(), QDate(2030, 3, 4))
        finally:
            _ = dialog.close()
            _ = window.close()
            app.setPalette(old_palette)

    def test_selected_row_is_dark_with_or_without_table_focus(self):
        app = QApplication.instance()
        if app is None:
            app = QApplication([])
        if not isinstance(app, QApplication):
            raise RuntimeError("The test requires a QApplication.")
        self.store.save("First task", "details", "")
        self.store.save("Second task", "", "")
        window = Dashboard(self.store)
        try:
            window.show()
            window.activateWindow()
            QTest.qWait(50)  # pyright: ignore[reportCallIssue]
            table = window.table
            viewport = table.viewport()
            if viewport is None:
                raise RuntimeError("The table has no viewport.")
            for selected_row in (0, 1):
                item = table.item(selected_row, 0)
                self.assertIsNotNone(item)
                QTest.mouseClick(viewport, Qt.MouseButton.LeftButton,
                                 pos=table.visualItemRect(item).center())  # pyright: ignore[reportCallIssue]
                self.assertEqual(table.currentRow(), selected_row)
                for focus in (True, False):
                    if not focus:
                        window.search.setFocus()
                    app.processEvents()
                    image = viewport.grab().toImage()
                    for row in (0, 1):
                        for column in range(table.columnCount()):
                            cell = table.item(row, column)
                            self.assertIsNotNone(cell)
                            rect = table.visualItemRect(cell)
                            color = image.pixelColor(rect.right() - 10, rect.bottom() - 8)
                            if row == selected_row:
                                self.assertLess(color.lightness(), 130)
                            else:
                                self.assertGreater(color.lightness(), 245)
        finally:
            _ = window.close()

    def test_columns_can_be_dragged_and_double_clicked_to_fit(self):
        app = QApplication.instance()
        if app is None:
            app = QApplication([])
        if not isinstance(app, QApplication):
            raise RuntimeError("The test requires a QApplication.")
        title = "A long task title for the dashboard " * 4
        self.store.save(title, "", "")
        window = Dashboard(self.store)
        try:
            window.show()
            window.activateWindow()
            QTest.qWait(50)  # pyright: ignore[reportCallIssue]
            header = window.table.horizontalHeader()
            if header is None:
                raise RuntimeError("The table has no header.")
            for column in range(window.table.columnCount()):
                self.assertEqual(header.sectionResizeMode(column), QHeaderView.ResizeMode.Interactive)
            initial = header.sectionSize(0)
            border = QPoint(header.sectionViewportPosition(0) + initial - 1, header.height() // 2)
            target = border + QPoint(55, 0)
            QTest.mousePress(header.viewport(), Qt.MouseButton.LeftButton, pos=border)  # pyright: ignore[reportCallIssue]
            QTest.mouseMove(header.viewport(), target, 50)  # pyright: ignore[reportCallIssue, reportArgumentType]
            QTest.mouseRelease(header.viewport(), Qt.MouseButton.LeftButton, pos=target)  # pyright: ignore[reportCallIssue]
            self.assertGreater(header.sectionSize(0), initial)
            border = QPoint(header.sectionViewportPosition(0) + header.sectionSize(0) - 1,
                            header.height() // 2)
            QTest.mouseDClick(header.viewport(), Qt.MouseButton.LeftButton, pos=border)  # pyright: ignore[reportCallIssue]
            app.processEvents()
            self.assertGreaterEqual(header.sectionSize(0),
                                    window.table.fontMetrics().horizontalAdvance(title.strip()))
        finally:
            _ = window.close()


if __name__ == "__main__":
    _ = unittest.main()
