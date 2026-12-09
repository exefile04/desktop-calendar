# Desktop Calendar

A tiny, offline calendar with a notes panel that lives on your Windows desktop.

It becomes part of the desktop itself, like your icons: it never covers your programs, it shows on every virtual desktop, and it has no taskbar button. It starts automatically when you log in.

![Desktop Calendar screenshot](screenshot.png)

## Features

- **Fully offline:** no internet and no account. Everything is saved locally.
- **Part of the desktop:** always under your programs, on every virtual desktop, visible with Win+D, no taskbar button, and Alt+F4 doesn't close it. If Explorer restarts, the calendar restarts too.
- **Starts with Windows** automatically.
- **Several events per day,** each with its own colour. A day with several colours shows them as stripes.
- **Times (optional):** every event has a **Start** and an **End**, each with an hour box and a minute box. Type into them, or press the **▾** arrow to pick from the full list (every hour, every minute). You can also type a whole time in the hour box, like `9`, `9:30`, `21:00` or `9pm`.
  - Start only = "at 9" (when you don't know when it ends). Start and end = "9 to 10:30". Both empty = all day. **Clear time** empties both.
  - The end must be after the start. A time that doesn't make sense turns red and nothing is saved until it's fixed.
  - Timed events are listed in time order, and the hover box shows the time before each event.
- **24-hour (EU) or 12-hour (US) time,** default 24-hour (right-click → Time format). In 12-hour mode each time has an **AM/PM** button.
- **Crash guard:** if the calendar ever crashes, a small watcher process starts it again within 2 seconds (if it keeps crashing, it waits a minute between tries). **Exit** from the right-click menu stays closed. Because of the watcher, Task Manager shows two `pythonw` processes. Restarts are noted in `desktop_calendar_error.log`.
- **Hover a day** to see all its events.
- **Shows the previous and next month's days** faded, and you can click them too.
- **Weekends in red:** Saturday and Sunday stand out.
- **Week starts on Monday or Sunday** (right-click → Week starts on).
- **Drag to move it.** It remembers where you put it.
- **Adjustable:** transparency (100% to 50%), size (Tiny to Large) and theme (Dark or Light).
- **Month / year picker:** click the month title to pick a month, click again to pick a year.
- **Notes panel** next to the calendar. It saves as you type (right-click → Show notes to hide it).
- **Lightweight:** one Python file using only the standard library.

## Requirements

- Windows 10 or 11
- [Python 3](https://www.python.org/downloads/). During install, tick **"Add Python to PATH"**.

## Install

1. Download this repository: **Code → Download ZIP**, then unzip it.
2. Put the folder somewhere permanent, for example `Documents\DesktopCalendar`.
3. Double-click **`install_windows.bat`**.

The calendar appears in the top-right corner and will start every time you log in.

> If you move the folder later: right-click the calendar → **Exit** first, move the folder, then double-click `calendar_desktop.pyw` once from its new place. That updates auto-start. (If the old copy is still running, the new one closes straight away and auto-start keeps pointing at the old place.)

## How to use

| Action | How |
|---|---|
| Add or edit events | Click a date. Type a name, pick a colour, optionally set a start and end time, and use **+ Add event** for more. Press **Enter** or **Save**. |
| See events | Hover over a date. Dates with named events have an underlined number. |
| Change month | Click `‹` or `›` |
| Jump to a month or year | Click the month title (once = months, twice = years) |
| Write notes | Click the Notes panel and type. Saved automatically. |
| Move the calendar | Drag the month title, the bar around it, or the Notes heading |
| Settings | Right-click anywhere on the calendar: Show notes, Transparency, Size, Theme, Week starts on, Time format, Move back to top-right |
| Close | Right-click → **Exit**. It starts again at next login. |
| Stop auto-start | Right-click → **Exit and turn off auto-start** |

## Where your data is stored

Data is kept in your user folder (`C:\Users\<you>\`):

- `desktop_calendar_data.json` holds your events and settings.
- `desktop_calendar_notes.txt` holds your notes.
- `desktop_calendar_error.log` holds error messages and crash-guard restarts, only if something goes wrong. It's capped at 200 KB.

To back up, copy `desktop_calendar_data.json` and `desktop_calendar_notes.txt`.

## Uninstall

Double-click **`uninstall_windows.bat`**. It closes the calendar, removes auto-start and deletes the program files. It asks before deleting your saved events and notes.

## macOS

`install_mac.command` makes it start at login. On macOS it's a normal small window, without the desktop embedding that Windows has.

## License

[MIT](LICENSE)
