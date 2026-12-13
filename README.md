# Notes Dashboard

A Windows desktop dashboard for notes and tasks, built with Python, PyQt6, and SQLite.

## Run

Install Python, then in PowerShell from this folder run:

```powershell
python -m pip install -r requirements.txt
python dashboard.py
```

## Build a Windows executable

Install Python with the `python` command available on PATH, then run in PowerShell:

```powershell
.\build.ps1
```

The script creates a local build environment in `.build`, installs the dependencies
from `requirements.txt`, and builds `dist\NotesDashboard.exe`. Close any running
Notes Dashboard window before building; the script checks and stops if it is running.
The build does not modify the SQLite database.

Open the executable from this folder:

```powershell
.\dist\NotesDashboard.exe
```

Once it is open, right-click its taskbar icon and select **Pin to taskbar**. Keep the
executable at the same path for the pinned shortcut to continue working.
The executable and window use `dashboard.ico`, generated from `dashboard-icon.svg`.

The visual theme is configured in `dashboard.qss`. Changes take effect the next time
the Python app starts; rebuild the executable to include stylesheet changes. SQLite
statements are maintained in `sqlconstants.py`.

Create an item with a title and optional notes. Check **Set due date and time**, choose
a date from the calendar, and enter or adjust the 12-hour time (`HH:MM AM/PM`) for a
reminder in local time. Select the hour, minute, or AM/PM section and use the arrows
or keyboard to change it. Leave it unchecked for a note without a reminder. Use **Add student** in the item
dialog to save a name and select it under **Assigned to**. Student names are saved
immediately, even if the item dialog is canceled, and can be reused for other items.
Search matches the title, assigned student, notes, due date, and status. Select an item
to edit, complete, reopen, or delete it. Drag column borders to resize them, or
double-click a border to fit its contents. Existing items remain unassigned until edited.

While the app is open, it checks for due items every 15 seconds and shows a reminder
dialog. Items that became due while it was closed are shown after reopening. Dismissed
reminders are not repeated unless the due date is changed. Completing an item prevents
its pending reminder; reopening it makes any still-pending reminder eligible again.
The app does not run in the background or issue reminders while closed.

Data is stored in `%LOCALAPPDATA%\NotesDashboard\dashboard.sqlite3` (or in
`NotesDashboard` under your home folder if `LOCALAPPDATA` is unavailable). Keep a copy
of that database to back up your notes.

To run the storage and reminder tests:

```powershell
python -m unittest -v
```
