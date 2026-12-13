"""SQLite statements used by the dashboard."""

ENABLE_FOREIGN_KEYS = "PRAGMA foreign_keys = ON"
BEGIN_MIGRATION = "BEGIN IMMEDIATE"

CREATE_STUDENTS = """
    CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE
    )
"""

CREATE_ITEMS = """
    CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        due_at TEXT,
        completed INTEGER NOT NULL DEFAULT 0,
        alerted INTEGER NOT NULL DEFAULT 0,
        assigned_student_id INTEGER REFERENCES students(id)
    )
"""

ITEM_COLUMNS = "PRAGMA table_info(items)"
ADD_ASSIGNED_STUDENT = (
    "ALTER TABLE items ADD COLUMN assigned_student_id INTEGER REFERENCES students(id)"
)
INSERT_STUDENT = "INSERT INTO students (name) VALUES (?)"
LIST_STUDENTS = "SELECT id, name FROM students ORDER BY name COLLATE NOCASE, id"
INSERT_ITEM = "INSERT INTO items (title, notes, due_at, assigned_student_id) VALUES (?, ?, ?, ?)"
UPDATE_ITEM = """
    UPDATE items SET title = ?, notes = ?, due_at = ?, assigned_student_id = ?,
        alerted = CASE WHEN due_at IS NOT ? THEN 0 ELSE alerted END
    WHERE id = ?
"""

LIST_ITEMS = """
    SELECT items.*, students.name AS assigned_student
    FROM items LEFT JOIN students ON items.assigned_student_id = students.id
    WHERE items.title LIKE ? ESCAPE '\\' OR items.notes LIKE ? ESCAPE '\\'
        OR COALESCE(items.due_at, '') LIKE ? ESCAPE '\\'
        OR (CASE WHEN items.completed THEN 'Completed' ELSE 'Open' END) LIKE ? ESCAPE '\\'
        OR COALESCE(students.name, '') LIKE ? ESCAPE '\\'
    ORDER BY items.completed, items.due_at IS NULL, items.due_at, items.id DESC
"""

DUE_ITEMS = """
    SELECT * FROM items WHERE due_at IS NOT NULL AND due_at <= ?
        AND completed = 0 AND alerted = 0 ORDER BY due_at, id
"""

MARK_ALERTED = "UPDATE items SET alerted = 1 WHERE id = ? AND due_at = ?"
SET_COMPLETED = "UPDATE items SET completed = ? WHERE id = ?"
DELETE_ITEM = "DELETE FROM items WHERE id = ?"
