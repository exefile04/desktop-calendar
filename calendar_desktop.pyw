"""Simple offline desktop calendar with a notes panel.
Click any date -> add one or more events, each with its own color.
A day shows the colors of all its events. Hover a day -> see its events.
Click the month title -> pick a month; click again -> pick a year.
Drag the title bar to move it. Right-click -> notes, transparency, size, theme, week start, time format (24h EU / 12h US), exit.
Events can have a time: a start ("at 9"), a start and end ("9 to 10"), or none (all day). Type it or pick it.
Small events (timers): pick "Small event", type how long it takes (e.g. 12 h). It lands on the day it
finishes, shows as a colored underline, and you get a reminder 5 minutes before it is done.
On Windows it lives inside the desktop itself: on every virtual desktop, never over programs.
Data is saved in your home folder: desktop_calendar_data.json and desktop_calendar_notes.txt
Errors (if any) go to: desktop_calendar_error.log  (the app keeps running)
"""
import calendar
import datetime
import json
import os
import re
import socket
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
import traceback
import uuid

HOME = os.path.expanduser("~")
DATA = os.path.join(HOME, "desktop_calendar_data.json")
NOTES = os.path.join(HOME, "desktop_calendar_notes.txt")
LOG = os.path.join(HOME, "desktop_calendar_error.log")
APP = "DesktopCalendar"
IS_WIN = os.name == "nt"
FONT = "Segoe UI" if IS_WIN else "Arial"
COLORS = {
    "Red": "#ff8a80",
    "Orange": "#ffcc80",
    "Yellow": "#fff59d",
    "Green": "#a5d6a7",
    "Blue": "#90caf9",
    "Purple": "#ce93d8",
}
# small events (timers) are drawn as an underline, so they use stronger colors that stand out
# on the dark and light themes and on top of a big event's pastel stripes
TIMER_COLORS = {
    "Red": "#ff3d3d",
    "Orange": "#ff9100",
    "Yellow": "#ffd600",
    "Green": "#00c853",
    "Blue": "#2979ff",
    "Purple": "#d500f9",
}
WARN_SECONDS = 5 * 60  # reminder this long before a timer is done
MAX_TIMER_DAYS = 365
THEMES = {
    "dark": dict(bg="#16181c", fg="#e9eaee", dim="#70747d", hover="#262a31", line="#2b2f36",
                 today="#ffffff", sel="#30353f",
                 wkend="#ff6b6b", wkend_dim="#7d4545"),
    "light": dict(bg="#f4f5f7", fg="#1b1d22", dim="#80848c", hover="#e2e5ea", line="#c9cdd3",
                  today="#1b1d22", sel="#d3d8e0",
                  wkend="#d43c3c", wkend_dim="#e6a8a8"),
}
DEFAULT_SETTINGS = {"theme": "dark", "alpha": 0.85, "size": 9, "notes": True,
                    "week_start": 0,  # 0 = Monday, 6 = Sunday
                    "time_format": "24"}  # "24" = EU (21:00), "12" = US (9:00 PM)
DAY_ABBR = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
MONTHS = [calendar.month_abbr[i] for i in range(1, 13)]

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    # Sharp text at any display scale, and the same pixel units as the desktop it lives in.
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def log_error(text):
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 200000:
            os.remove(LOG)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(datetime.datetime.now().isoformat() + "\n" + text + "\n")
    except Exception:
        pass


# ---- crash guard: this process only watches; the calendar itself runs as a child ----
# If the calendar ever dies (even a hard crash inside Tk), it is started again in 2 seconds.
# A normal Exit (code 0) ends the guard too. Run with --child to skip the guard.
CHILD = "--child" in sys.argv or os.environ.get("CALENDAR_NO_GUARD") == "1"


def guard():
    import subprocess
    import time
    flags = 0x08000000 if IS_WIN else 0  # CREATE_NO_WINDOW
    crashes = []
    while True:
        try:
            code = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--child"],
                                    creationflags=flags).wait()
        except Exception:
            log_error(traceback.format_exc())
            code = 1
        if code == 0:
            return
        now = time.time()
        crashes = [t for t in crashes if now - t < 120] + [now]
        log_error("calendar stopped (exit code %s), starting it again" % code)
        time.sleep(2 if len(crashes) < 5 else 60)  # crashing over and over: slow down


if not CHILD:
    guard()
    sys.exit(0)


# ---- only one calendar at a time ----
try:
    _lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    _lock.bind(("127.0.0.1", 47391))
except OSError:
    sys.exit(0)


# ---- auto-start with Windows ----
def startup_command():
    exe = sys.executable
    folder, name = os.path.split(exe)
    low = name.lower()
    if low.startswith("python") and not low.startswith("pythonw"):
        w = os.path.join(folder, "pythonw" + name[len("python"):])
        if os.path.exists(w):
            exe = w
    return '"%s" "%s"' % (exe, os.path.abspath(__file__))


def set_autostart(on):
    if not IS_WIN:
        return
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
        if on:
            winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(k, APP)
            except FileNotFoundError:
                pass
        winreg.CloseKey(k)
    except Exception:
        log_error(traceback.format_exc())
    try:  # launcher from the very first version
        os.remove(os.path.join(os.environ.get("APPDATA", ""),
                               r"Microsoft\Windows\Start Menu\Programs\Startup\DesktopCalendar.vbs"))
    except Exception:
        pass


# ---- times (stored as 24h "HH:MM", shown in the chosen format) ----
_STORED = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_TYPED = re.compile(r"^(\d{1,2})(?:\s*[:.h]?\s*(\d{2}))?\s*(am|pm|a|p)?$")


def parse_time(text):
    """What the user typed -> "HH:MM", or None when empty. Raises ValueError when not a time.
    Accepts 9, 9:30, 9.30, 0930, 21:00, 9am, 9:30 pm ..."""
    s = (text or "").strip().lower()
    if not s:
        return None
    m = _TYPED.match(s)
    if not m:
        raise ValueError(text)
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if mi > 59:
        raise ValueError(text)
    if ap:
        if not 1 <= h <= 12:
            raise ValueError(text)
        h = h % 12 + (12 if ap.startswith("p") else 0)
    elif h > 23:
        raise ValueError(text)
    return "%02d:%02d" % (h, mi)


def fmt_time(hhmm):
    if not hhmm:
        return ""
    if settings.get("time_format") == "12":
        h, mi = int(hhmm[:2]), hhmm[3:]
        return "%d:%s %s" % (h % 12 or 12, mi, "AM" if h < 12 else "PM")
    return hhmm


def time_label(e):
    a, b = e.get("start"), e.get("end")
    if a and b:
        return fmt_time(a) + "–" + fmt_time(b)
    return fmt_time(a)


# ---- small events (timers) ----
def parse_duration(days, hours, minutes):
    """Three boxes -> seconds. Empty box = 0. Raises ValueError with a message for the user.
    Any box can be over its normal range (e.g. 90 minutes or 36 hours)."""
    total = 0
    for text, unit, name in ((days, 86400, "Days"), (hours, 3600, "Hours"), (minutes, 60, "Minutes")):
        s = (text or "").strip()
        if not s:
            continue
        if not s.isdigit():
            raise ValueError("%s: whole numbers only." % name)
        total += int(s) * unit
    if total <= 0:
        raise ValueError("Type how long it takes.")
    if total > MAX_TIMER_DAYS * 86400:
        raise ValueError("At most %d days." % MAX_TIMER_DAYS)
    return total


def fmt_left(seconds):
    """Seconds -> '1d 4h', '11h 52m', '4m', 'under 1m'."""
    s = int(seconds)
    if s < 60:
        return "under 1m"
    m = (s + 59) // 60  # round up: 4m 10s left -> "5m"
    d, m = divmod(m, 1440)
    h, m = divmod(m, 60)
    if d:
        return "%dd %dh" % (d, h) if h else "%dd" % d
    if h:
        return "%dh %dm" % (h, m) if m else "%dh" % h
    return "%dm" % m


def fmt_finish(ts, now=None):
    """Timestamp -> 'today 04:00', 'tomorrow 04:00' or 'Sat 20 Dec 04:00'."""
    dt = datetime.datetime.fromtimestamp(ts)
    day = datetime.datetime.fromtimestamp(now if now is not None else time.time()).date()
    hhmm = fmt_time(dt.strftime("%H:%M"))
    if dt.date() == day:
        return "today " + hhmm
    if dt.date() == day + datetime.timedelta(days=1):
        return "tomorrow " + hhmm
    return dt.strftime("%a %d %b ") + hhmm


def timer_name(t):
    return t.get("text") or "Timer"


def running_timers(now=None):
    now = time.time() if now is None else now
    return sorted((t for t in timers if t["end"] > now), key=lambda t: t["end"])


def timers_by_date(now=None):
    out = {}
    for t in running_timers(now):
        out.setdefault(datetime.date.fromtimestamp(t["end"]), []).append(t)
    return out


# The pick-lists are created once and never destroyed. The ttk.Combobox version crashed Tk 9
# (tcl9tk90.dll access violation), and destroying popup menus with the editor window crashed it
# in tests, so these menus live for the whole run.
_pick_menus = {}
_pick_target = {"entry": None}


def _pick_menu(kind, values, per_col):
    key = (kind, values[0], len(values))
    if key not in _pick_menus:
        menu = tk.Menu(root, tearoff=0)

        def put(v):
            try:
                e = _pick_target["entry"]
                e.delete(0, "end")
                e.insert(0, v)
            except Exception:
                pass
        for i, v in enumerate(values):
            menu.add_command(label=v, columnbreak=bool(i and i % per_col == 0),
                             command=lambda v=v: put(v))
        _pick_menus[key] = menu
    return _pick_menus[key]


class TimeBox:
    """Hour : minute (and AM/PM in 12-hour mode). Type it, or press the arrow and pick any
    hour / any minute from the list. Empty hour = no time.
    (Plain Entry + shared Menu on purpose, see _pick_menus.)"""

    def __init__(self, parent, hhmm, on_return):
        self.twelve = settings.get("time_format") == "12"
        self.frame = tk.Frame(parent)
        self.hours = ["%d" % h for h in range(1, 13)] if self.twelve else ["%02d" % h for h in range(24)]
        self.minutes = ["%02d" % m for m in range(60)]
        self.h = tk.Entry(self.frame, width=3, justify="center", font=(FONT, 10))
        self.m = tk.Entry(self.frame, width=3, justify="center", font=(FONT, 10))
        self.h.pack(side="left")
        self.hb = tk.Button(self.frame, text="▾", padx=2, pady=0, command=lambda: self.popup(self.hb, self.h, self.hours, 6))
        self.hb.pack(side="left")
        tk.Label(self.frame, text=":").pack(side="left")
        self.m.pack(side="left")
        self.mb = tk.Button(self.frame, text="▾", padx=2, pady=0, command=lambda: self.popup(self.mb, self.m, self.minutes, 10))
        self.mb.pack(side="left")
        self.ap = None
        if self.twelve:
            self.ap = tk.Button(self.frame, text="AM", width=3, pady=0,
                                command=lambda: self.ap.config(text="PM" if self.ap["text"] == "AM" else "AM"))
            self.ap.pack(side="left", padx=(4, 0))
        self.set(hhmm)
        for w in (self.h, self.m):
            w.bind("<Return>", on_return)

    @staticmethod
    def _put(entry, value):
        entry.delete(0, "end")
        entry.insert(0, value)

    def popup(self, button, entry, values, per_col):
        menu = _pick_menu("h" if values is self.hours else "m", values, per_col)
        _pick_target["entry"] = entry
        try:
            menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        finally:
            menu.grab_release()

    def set(self, hhmm):
        if not hhmm:
            self._put(self.h, "")
            self._put(self.m, "")
            if self.ap:
                self.ap.config(text="AM")
            return
        hh, mm = int(hhmm[:2]), hhmm[3:]
        if self.twelve:
            self._put(self.h, str(hh % 12 or 12))
            self.ap.config(text="AM" if hh < 12 else "PM")
        else:
            self._put(self.h, "%02d" % hh)
        self._put(self.m, mm)

    def get(self):
        """-> text for parse_time"""
        h, m = self.h.get().strip(), self.m.get().strip()
        if not h and not m:
            return ""
        if m.isdigit() and len(m) == 1:
            m = "0" + m  # "9" : "5" -> 9:05
        if h and not h.isdigit():
            text = h  # the whole time was typed in the hour box, e.g. "9:30pm"
        else:
            text = h + (":" + m if m else "")
        if self.twelve and not re.search(r"[ap]", text.lower()):
            lead = re.match(r"\d+", text)
            digits = lead.group() if lead else ""
            hour = int(digits if len(digits) <= 2 else digits[:-2]) if digits else -1
            if 1 <= hour <= 12:  # 13-23 or 0 typed in 12-hour mode: already unambiguous
                text += " " + self.ap["text"]
        return text

    def mark(self, bad):
        for w in (self.h, self.m):
            w.config(fg="#d32f2f" if bad else "black")

    def focus_set(self):
        self.h.focus_set()


def sort_events(evs):
    return sorted(evs, key=lambda e: e.get("start") or "99:99")  # timed first, in time order


# ---- saving ----
def normalize(v):
    """Any old or new format -> list of {"text", "color"}."""
    if isinstance(v, str):  # very first version: just a color
        v = {"color": v, "text": ""}
    if not isinstance(v, dict):
        return []
    items = v["events"] if isinstance(v.get("events"), list) else [v]
    out = []
    for e in items:
        if not isinstance(e, dict):
            continue
        text = str(e.get("text") or "").strip()
        color = e.get("color") if e.get("color") in COLORS else None
        if text or color:
            ev = {"text": text, "color": color}
            start, end = e.get("start"), e.get("end")
            if isinstance(start, str) and _STORED.match(start):
                ev["start"] = start
                if isinstance(end, str) and _STORED.match(end):
                    ev["end"] = end
            out.append(ev)
    return sort_events(out)


def normalize_timer(t):
    """Saved timer -> {"id", "text", "color", "start", "end", "warned"} or None.
    start / end are Unix timestamps, so a timer stays right across restarts and clock changes."""
    if not isinstance(t, dict):
        return None
    try:
        end = float(t["end"])
        start = float(t.get("start", end))
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < end < 4102444800 and 0 < start <= end):  # sane range, up to the year 2100
        return None
    return {"id": str(t.get("id") or uuid.uuid4().hex),
            "text": str(t.get("text") or "").strip()[:200],
            "color": t.get("color") if t.get("color") in TIMER_COLORS else "Orange",
            "start": start, "end": end,
            "warned": bool(t.get("warned"))}


def load():
    marks, settings, timers = {}, dict(DEFAULT_SETTINGS), []
    if not os.path.exists(DATA):
        return marks, settings, timers
    try:
        with open(DATA, "r", encoding="utf-8") as f:
            raw = json.load(f)
        src = {}
        if isinstance(raw, dict) and isinstance(raw.get("marks"), dict):
            src = raw["marks"]
            if isinstance(raw.get("settings"), dict):
                settings.update(raw["settings"])
            for t in raw.get("timers") if isinstance(raw.get("timers"), list) else []:
                t = normalize_timer(t)
                if t:
                    timers.append(t)
        elif isinstance(raw, dict):
            src = raw
        for k, v in src.items():
            evs = normalize(v)
            if evs:
                marks[k] = {"events": evs}
    except Exception:
        log_error(traceback.format_exc())
        try:
            os.replace(DATA, DATA + ".broken")
        except Exception:
            pass
    if settings.get("theme") not in THEMES:
        settings["theme"] = "dark"
    if settings.get("time_format") not in ("24", "12"):
        settings["time_format"] = "24"
    return marks, settings, timers


def write_atomic(path, text):
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        log_error(traceback.format_exc())


def save():
    write_atomic(DATA, json.dumps({"marks": marks, "settings": settings, "timers": timers},
                                  ensure_ascii=False))


def load_notes():
    try:
        with open(NOTES, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""
    except Exception:
        log_error(traceback.format_exc())
        return ""


def events_for(d):
    return (marks.get(d.isoformat()) or {}).get("events", [])


marks, settings, timers = load()
for _k, _v in DEFAULT_SETTINGS.items():
    settings.setdefault(_k, _v)
if IS_WIN and not settings.get("dpi_aware"):
    # older versions saved the position in scaled (100%) pixels
    try:
        _f = ctypes.windll.user32.GetDpiForSystem() / 96.0
        for _k in ("x", "y"):
            if _k in settings:
                settings[_k] = int(round(int(settings[_k]) * _f))
    except Exception:
        pass
    settings["dpi_aware"] = True
today = datetime.date.today()
# mode: "days" (normal), "months" (pick a month), "years" (pick a year)
view = {"y": today.year, "m": today.month, "mode": "days", "ystart": today.year - today.year % 12}

root = tk.Tk()
root.title("Calendar")
root.resizable(False, False)
root.report_callback_exception = lambda *a: log_error("".join(traceback.format_exception(*a)))
root.protocol("WM_DELETE_WINDOW", lambda: None)
if IS_WIN:
    root.overrideredirect(True)

# layout: [notes | divider | calendar]
cal = tk.Frame(root)
cal.pack(side="right", fill="y")
divider = tk.Frame(root, width=1)
notes = tk.Frame(root)

header = tk.Frame(cal)
header.pack(fill="x", pady=(4, 0))
btn_prev = tk.Label(header, text="‹", cursor="hand2", padx=8)
btn_prev.pack(side="left")
btn_next = tk.Label(header, text="›", cursor="hand2", padx=8)
btn_next.pack(side="right")
title = tk.Label(header, text="", cursor="hand2")
title.pack(side="left", expand=True, fill="x")

grid = tk.Frame(cal)
grid.pack(padx=6, pady=(2, 6))

day_names = []
for i in range(7):
    lb = tk.Label(grid)
    lb.grid(row=0, column=i, pady=(0, 2))
    day_names.append(lb)

cells = []
for i in range(42):
    cv = tk.Canvas(grid, highlightthickness=0, bd=0, cursor="hand2")
    cv.grid(row=i // 7 + 1, column=i % 7, padx=1, pady=1)
    cv._date = None
    cv._plain = True
    cells.append(cv)

# month / year picker, laid over the day grid so the window keeps its size
picker = tk.Frame(cal)
pick_cells = []
for i in range(12):
    lb = tk.Label(picker, cursor="hand2")
    lb.grid(row=i // 3, column=i % 3, sticky="nsew", padx=2, pady=2)
    lb._value = None
    lb._base = None
    pick_cells.append(lb)
for c in range(3):
    picker.columnconfigure(c, weight=1, uniform="pc")
for r in range(4):
    picker.rowconfigure(r, weight=1, uniform="pr")

# notes panel
notes_head = tk.Label(notes, text="Notes", anchor="w", padx=10)
notes_head.pack(fill="x", pady=(6, 0))
notes_text = tk.Text(notes, width=24, height=1, wrap="word", relief="flat", bd=0,
                     padx=10, pady=6, undo=True, highlightthickness=0)
notes_text.pack(fill="both", expand=True, pady=(2, 6))
notes_text.insert("1.0", load_notes())
notes_text.edit_reset()
notes_text.edit_modified(False)

cell = {"w": 30, "h": 22, "bar": 3}


def theme():
    return THEMES[settings["theme"]]


def render_days():
    t = theme()
    s = int(settings["size"])
    ws = int(settings.get("week_start", 0))
    for i, lb in enumerate(day_names):
        wd = (ws + i) % 7
        lb.config(text=DAY_ABBR[wd], fg=t["wkend"] if wd >= 5 else t["fg"])
    first = calendar.Calendar(ws).monthdatescalendar(view["y"], view["m"])[0][0]
    W, H = cell["w"], cell["h"]
    bar = cell["bar"]
    small = timers_by_date()
    for i, cv in enumerate(cells):
        d = first + datetime.timedelta(days=i)
        cv._date = d
        evs = events_for(d)
        tl = small.get(d, [])
        colors = [COLORS[e["color"]] for e in evs if e.get("color") in COLORS]
        in_month = d.month == view["m"]
        is_today = d == today
        cv.delete("all")
        cv._plain = not colors
        cv.config(bg=t["bg"])
        # one stripe per colored event
        n = len(colors)
        for j, c in enumerate(colors):
            x0 = round(j * W / n)
            x1 = round((j + 1) * W / n)
            cv.create_rectangle(x0, 0, x1, H, fill=c, outline="")
        # small events: a thick underline at the bottom, one piece per timer.
        # On a colored (big event) day a dark edge goes around it, so it always stands out.
        if tl:
            y0 = H - bar
            if colors:
                cv.create_rectangle(0, y0 - 2, W, H, fill="#16181c", outline="")
            n = len(tl)
            for j, tm in enumerate(tl):
                x0 = round(j * W / n) + (1 if j else 0)  # 1px gap between timers
                x1 = round((j + 1) * W / n)
                cv.create_rectangle(x0, y0, x1, H, fill=TIMER_COLORS[tm["color"]], outline="")
        if is_today:
            cv.create_rectangle(0, 0, W - 1, H - 1, outline=t["today"], width=1)
        style = []
        if is_today:
            style.append("bold")
        if any(e.get("text") for e in evs):
            style.append("underline")  # underlined number = has named event(s)
        if colors:
            fg = "#000000" if in_month else "#555555"
        else:
            if d.weekday() >= 5:  # Saturday / Sunday in red
                fg = t["wkend"] if in_month else t["wkend_dim"]
            else:
                fg = t["fg"] if in_month else t["dim"]
        cv.create_text(W / 2, (H - bar) / 2, text=str(d.day), fill=fg,
                       font=(FONT, s, " ".join(style) or "normal"))


def render_picker():
    t = theme()
    s = int(settings["size"])
    if view["mode"] == "months":
        values = list(range(1, 13))
        labels = MONTHS
        current = view["m"]
        now = today.month if view["y"] == today.year else None
    else:
        values = list(range(view["ystart"], view["ystart"] + 12))
        labels = [str(v) for v in values]
        current = view["y"]
        now = today.year
    for lb, v, text in zip(pick_cells, values, labels):
        lb._value = v
        sel = v == current
        bg = t["sel"] if sel else t["bg"]
        ring = t["today"] if v == now else bg
        lb.config(text=text, bg=bg, fg=t["fg"],
                  font=(FONT, s + 1, "bold" if v == now else "normal"),
                  highlightthickness=1, highlightbackground=ring, highlightcolor=ring)
        lb._base = bg


def render():
    mode = view["mode"]
    if mode == "days":
        title.config(text=calendar.month_name[view["m"]] + " " + str(view["y"]))
        picker.place_forget()
        render_days()
    else:
        if mode == "months":
            title.config(text=str(view["y"]))
        else:
            title.config(text="%d – %d" % (view["ystart"], view["ystart"] + 11))
        render_picker()
        picker.place(in_=grid, x=0, y=0, relwidth=1, relheight=1)
        picker.lift()


def apply_look():
    t = theme()
    s = int(settings["size"])
    f = tkfont.Font(root=root, family=FONT, size=s, weight="bold")
    cell["w"] = f.measure("00") + 14
    cell["bar"] = max(4, s // 2)  # thickness of a small event's underline
    cell["h"] = f.metrics("linespace") + 8 + cell["bar"]
    for cv in cells:
        cv.config(width=cell["w"], height=cell["h"])
    for w in (root, cal, grid, header, notes, picker):
        w.config(bg=t["bg"])
    divider.config(bg=t["line"])
    title.config(bg=t["bg"], fg=t["fg"], font=(FONT, s + 1, "bold"))
    for w in (btn_prev, btn_next):
        w.config(bg=t["bg"], fg=t["dim"], font=(FONT, s + 4))
    for lb in day_names:
        lb.config(bg=t["bg"], font=(FONT, s, "bold"))
    notes_head.config(bg=t["bg"], fg=t["dim"], font=(FONT, s - 1, "bold"))
    notes_text.config(bg=t["bg"], fg=t["fg"], insertbackground=t["fg"],
                      selectbackground=t["sel"], selectforeground=t["fg"],
                      font=(FONT, s + 1))
    show_notes(settings.get("notes", True), keep_right=False)
    try:
        root.attributes("-alpha", float(settings["alpha"]))
    except Exception:
        pass
    render()
    place_top_right()
    relayer()


_hwnd = {}


def frame_hwnd():
    if "root" not in _hwnd:
        _hwnd["root"] = int(root.wm_frame(), 16)
    return _hwnd["root"]


# ---- notes ----
notes_job = {"id": None}


def save_notes_now():
    if notes_job["id"]:
        root.after_cancel(notes_job["id"])
        notes_job["id"] = None
    write_atomic(NOTES, notes_text.get("1.0", "end-1c"))


def on_notes_change(event=None):
    if notes_text.edit_modified():
        notes_text.edit_modified(False)
        if notes_job["id"]:
            root.after_cancel(notes_job["id"])
        notes_job["id"] = root.after(700, save_notes_now)


def notes_focus(event=None):
    hide_tip()
    try:
        root.focus_force()
    except Exception:
        pass
    notes_text.focus_set()


def select_all(event=None):
    notes_text.tag_add("sel", "1.0", "end-1c")
    return "break"


notes_text.bind("<<Modified>>", on_notes_change)
notes_text.bind("<Button-1>", notes_focus, add="+")
notes_text.bind("<Control-a>", select_all)
notes_text.bind("<Control-A>", select_all)


def show_notes(on, keep_right=True):
    visible = bool(notes.winfo_manager())
    if on == visible:
        return
    root.update_idletasks()
    old_w = root.winfo_reqwidth()
    if on:
        notes.pack(side="left", fill="both", expand=True)
        divider.pack(side="left", fill="y", pady=10)
    else:
        save_notes_now()
        notes.pack_forget()
        divider.pack_forget()
    root.update_idletasks()
    # keep the calendar's right edge where it was: the notes grow to the left
    if keep_right and "x" in settings:
        settings["x"] = int(settings["x"]) - (root.winfo_reqwidth() - old_w)


def toggle_notes():
    settings["notes"] = notes_var.get()
    show_notes(settings["notes"])
    save()
    place_top_right()


# ---- hover tooltip (one window, reused) ----
tip = tk.Toplevel(root)
tip.overrideredirect(True)
tip.withdraw()
tip.attributes("-topmost", True)
tip_box = tk.Frame(tip, bd=0, highlightthickness=1)
tip_box.pack()
tip_job = {"id": None}


def hide_tip(event=None):
    if tip_job["id"]:
        root.after_cancel(tip_job["id"])
        tip_job["id"] = None
    tip.withdraw()


def show_tip(w):
    tip_job["id"] = None
    d = w._date
    evs = events_for(d)
    now = time.time()
    tl = timers_by_date(now).get(d, [])
    if not evs and not tl:
        return
    t = theme()
    tip_box.config(bg=t["bg"], highlightbackground=t["line"])
    for ch in tip_box.winfo_children():
        ch.destroy()
    tk.Label(tip_box, text=d.strftime("%A, %d %B"), bg=t["bg"], fg=t["fg"],
             font=(FONT, 9, "bold")).pack(anchor="w", padx=8, pady=(5, 2))
    for e in evs:
        row = tk.Frame(tip_box, bg=t["bg"])
        row.pack(anchor="w", padx=8, pady=1)
        tk.Label(row, text="", width=1, bg=COLORS.get(e.get("color"), t["dim"])).pack(side="left")
        tm = time_label(e)
        tk.Label(row, text=(tm + "  " if tm else "") + (e.get("text") or "(no name)"), bg=t["bg"], fg=t["fg"],
                 font=(FONT, 9), justify="left", wraplength=240).pack(side="left", padx=(6, 0))
    for tm in tl:  # small events: an underline-shaped swatch, finish time and time left
        row = tk.Frame(tip_box, bg=t["bg"])
        row.pack(anchor="w", padx=8, pady=1)
        tk.Frame(row, width=12, height=4, bg=TIMER_COLORS[tm["color"]]).pack(side="left", anchor="s", pady=(0, 3))
        hhmm = fmt_time(datetime.datetime.fromtimestamp(tm["end"]).strftime("%H:%M"))
        tk.Label(row, text="%s  %s  (in %s)" % (hhmm, timer_name(tm), fmt_left(tm["end"] - now)),
                 bg=t["bg"], fg=t["fg"], font=(FONT, 9), justify="left", wraplength=240
                 ).pack(side="left", padx=(6, 0))
    tk.Frame(tip_box, bg=t["bg"], height=5).pack()
    tip.update_idletasks()
    tw = tip.winfo_reqwidth()
    x = min(w.winfo_rootx(), root.winfo_screenwidth() - tw - 5)
    y = w.winfo_rooty() + w.winfo_height() + 2
    tip.geometry("+%d+%d" % (x, y))
    tip.deiconify()
    tip.lift()


hov = {"w": None}


def pointer_inside(w):
    px, py = root.winfo_pointerxy()
    x, y = w.winfo_rootx(), w.winfo_rooty()
    return x <= px < x + w.winfo_width() and y <= py < y + w.winfo_height()


def on_enter(event):
    w = event.widget
    if hov["w"] is w:
        return
    hov["w"] = w
    if w._plain:
        w.config(bg=theme()["hover"])
    hide_tip()
    tip_job["id"] = root.after(250, lambda w=w: show_tip(w))


def on_leave(event):
    w = event.widget
    if pointer_inside(w):
        return
    if hov["w"] is w:
        hov["w"] = None
    if w._plain:
        w.config(bg=theme()["bg"])
    hide_tip()


# ---- editor window (click a date) ----
editor = {"win": None}


def close_editor():
    if editor["win"] is not None:
        try:
            editor["win"].destroy()
        except Exception:
            pass
        editor["win"] = None


def open_editor(d, x, y, mode=None):
    """mode: "big" (events on this date), "small" (a timer: lands on the day it finishes),
    or None = small when this date only has timers, else big."""
    hide_tip()
    close_editor()
    k = d.isoformat()
    if mode is None:
        mode = "small" if not events_for(d) and timers_by_date().get(d) else "big"
    win = tk.Toplevel(root)
    editor["win"] = win
    win.title(d.strftime("%d %B %Y"))
    win.resizable(False, False)
    win.attributes("-topmost", True)
    if IS_WIN:
        win.attributes("-toolwindow", True)  # no taskbar button
    win.protocol("WM_DELETE_WINDOW", close_editor)

    head = tk.Label(win, text=d.strftime("%A, %d %B %Y"), font=(FONT, 10, "bold"))
    head.pack(padx=8, pady=(8, 4), anchor="w")

    # Big event = on this date, colors the whole day. Small event = a timer, underline only.
    kind = tk.StringVar(value=mode)
    bar = tk.Frame(win)
    bar.pack(padx=8, pady=(0, 6), anchor="w")
    big = tk.Frame(win)
    small = tk.Frame(win)
    for text, value in (("Big event", "big"), ("Small event (timer)", "small")):
        tk.Radiobutton(bar, text=text, value=value, variable=kind, indicatoron=False,
                       padx=10, pady=2, font=(FONT, 9), command=lambda: show_kind()
                       ).pack(side="left", padx=(0, 4))

    lst = tk.Frame(big)
    lst.pack(padx=8, fill="x")
    rows = []

    def pick(r, name):
        r["color"] = name
        for n, sw in r["sw"].items():
            sw.config(relief="solid" if n == name else "flat", bd=2 if n == name else 1)

    def remove_row(r):
        r["frame"].destroy()
        rows.remove(r)

    def next_color():
        used = {r["color"] for r in rows}
        for name in COLORS:
            if name not in used:
                return name
        return list(COLORS)[len(rows) % len(COLORS)]

    def add_row(text="", color="auto", start=None, end=None):
        if color == "auto":
            color = next_color()
        box = tk.Frame(lst)
        box.pack(fill="x", pady=3)
        fr = tk.Frame(box)
        fr.pack(fill="x")
        var = tk.StringVar(value=text)
        ent = tk.Entry(fr, textvariable=var, width=24, font=(FONT, 10))
        ent.pack(side="left", padx=(0, 6))
        ent.bind("<Return>", do_save)
        r = {"frame": box, "ent": ent, "var": var, "color": color, "sw": {}}
        for name in [None] + list(COLORS):
            sw = tk.Label(fr, text="x" if name is None else "", width=2,
                          bg=COLORS.get(name, "#f0f0f0"), cursor="hand2")
            sw.pack(side="left", padx=1)
            sw.bind("<Button-1>", lambda e, n=name, r=r: pick(r, n))
            r["sw"][name] = sw
        tk.Button(fr, text="Remove", command=lambda r=r: remove_row(r)).pack(side="left", padx=(6, 0))
        # time: type it or pick it. Start only = "at 9". Start + end = "9 - 10". Empty = all day.
        tf = tk.Frame(box)
        tf.pack(fill="x", pady=(2, 0))
        tk.Label(tf, text="Start").pack(side="left")
        r["start"] = TimeBox(tf, start, do_save)
        r["start"].frame.pack(side="left", padx=(3, 10))
        tk.Label(tf, text="End").pack(side="left")
        r["end"] = TimeBox(tf, end, do_save)
        r["end"].frame.pack(side="left", padx=(3, 8))
        tk.Button(tf, text="Clear time", command=lambda r=r: (r["start"].set(None), r["end"].set(None))
                  ).pack(side="left")
        rows.append(r)
        pick(r, color)
        ent.focus_set()
        return ent

    def do_save(event=None):
        evs = []
        bad = None
        problem = ""
        for r in rows:
            text = r["var"].get().strip()
            times = []
            for key in ("start", "end"):
                r[key].mark(False)
                try:
                    times.append(parse_time(r[key].get()))
                except ValueError:
                    r[key].mark(True)
                    bad = bad or r[key]
                    problem = problem or "Time not valid: hour 0-23 (or 1-12 with AM/PM), minute 00-59."
                    times.append(None)
            if times[1] and not times[0]:
                r["start"].mark(True)
                bad = bad or r["start"]
                problem = problem or "An end time needs a start time."
            elif times[0] and times[1] and times[1] <= times[0]:
                r["end"].mark(True)
                bad = bad or r["end"]
                problem = problem or "The end time must be after the start time (check AM/PM)."
            if text or r["color"]:
                ev = {"text": text, "color": r["color"]}
                if times[0]:
                    ev["start"] = times[0]
                    if times[1]:
                        ev["end"] = times[1]
                evs.append(ev)
        if bad is not None:
            bad.focus_set()  # nothing is saved until every time is a real time
            err.config(text=problem)
            return
        evs = sort_events(evs)
        if evs:
            marks[k] = {"events": evs}
        else:
            marks.pop(k, None)
        save()
        render()
        close_editor()

    def do_delete_all():
        marks.pop(k, None)
        save()
        render()
        close_editor()

    existing = events_for(d)
    for e in existing:
        add_row(e.get("text", ""), e.get("color"), e.get("start"), e.get("end"))
    if not existing:
        add_row()

    tk.Button(big, text="+ Add event", command=lambda: add_row()).pack(padx=8, pady=6, anchor="w")
    err = tk.Label(big, text="", fg="#d32f2f", font=(FONT, 9))
    err.pack(padx=8, anchor="w")

    btns = tk.Frame(big)
    btns.pack(padx=8, pady=(0, 8), fill="x")
    tk.Button(btns, text="Save", width=8, command=do_save).pack(side="left")
    tk.Button(btns, text="Delete all", width=9, command=do_delete_all).pack(side="left", padx=4)
    tk.Button(btns, text="Cancel", width=8, command=close_editor).pack(side="right")

    # ---- small event (timer) ----
    tk.Label(small, text="How long does it take? It goes on the day it finishes,\n"
                         "and you get a reminder 5 minutes before.",
             font=(FONT, 9), justify="left", fg="#555555").pack(padx=8, anchor="w")
    nf = tk.Frame(small)
    nf.pack(padx=8, pady=(6, 0), fill="x")
    t_name = tk.StringVar()
    t_ent = tk.Entry(nf, textvariable=t_name, width=24, font=(FONT, 10))
    t_ent.pack(side="left", padx=(0, 6))
    t_state = {"color": None, "sw": {}}

    def t_pick(name):
        t_state["color"] = name
        for n, sw in t_state["sw"].items():
            sw.config(relief="solid" if n == name else "flat", bd=2 if n == name else 1)

    for name, c in TIMER_COLORS.items():
        sw = tk.Label(nf, text="", width=2, bg=c, cursor="hand2")
        sw.pack(side="left", padx=1)
        sw.bind("<Button-1>", lambda e, n=name: t_pick(n))
        t_state["sw"][name] = sw
    used = {t["color"] for t in running_timers()}
    t_pick(next((n for n in TIMER_COLORS if n not in used), "Orange"))  # a new color per builder

    df = tk.Frame(small)
    df.pack(padx=8, pady=(6, 0), anchor="w")
    t_boxes = []
    for label in ("days", "hours", "min"):
        var = tk.StringVar()
        ent = tk.Entry(df, textvariable=var, width=4, justify="center", font=(FONT, 10))
        ent.pack(side="left")
        ent.bind("<Return>", lambda e: t_save())
        tk.Label(df, text=label, font=(FONT, 9)).pack(side="left", padx=(2, 10))
        var.trace_add("write", lambda *a: t_preview())
        t_boxes.append(var)
    t_ent.bind("<Return>", lambda e: t_save())

    t_info = tk.Label(small, text="", font=(FONT, 9), justify="left")
    t_info.pack(padx=8, pady=(4, 0), anchor="w")

    def t_preview():
        try:
            secs = parse_duration(*[v.get() for v in t_boxes])
        except ValueError as ex:
            empty = not any(v.get().strip() for v in t_boxes)
            t_info.config(text="" if empty else str(ex), fg="#d32f2f")
            return None
        now = time.time()
        t_info.config(text="Finishes " + fmt_finish(now + secs, now), fg="#2e7d32")
        return secs

    def t_save():
        secs = t_preview()
        if secs is None:
            if not t_info["text"]:
                t_info.config(text="Type how long it takes.", fg="#d32f2f")
            return
        now = time.time()
        timers.append({"id": uuid.uuid4().hex, "text": t_name.get().strip()[:200],
                       "color": t_state["color"] or "Orange", "start": now, "end": now + secs,
                       "warned": secs <= WARN_SECONDS})  # shorter than 5 min: only the "done" one
        save()
        render()
        close_editor()

    # every timer that is still running, so a finished build can be removed early
    run_box = tk.Frame(small)
    run_box.pack(padx=8, pady=(8, 0), fill="x")

    def t_remove(tid):
        timers[:] = [t for t in timers if t["id"] != tid]
        save()
        render()
        fill_running()

    def fill_running():
        for ch in run_box.winfo_children():
            ch.destroy()
        rt = running_timers()
        if not rt:
            return
        tk.Label(run_box, text="Running", font=(FONT, 9, "bold")).pack(anchor="w")
        now = time.time()
        for tm in rt:
            r = tk.Frame(run_box)
            r.pack(fill="x", pady=1)
            tk.Frame(r, width=12, height=4, bg=TIMER_COLORS[tm["color"]]).pack(side="left", pady=(6, 0))
            tk.Label(r, text="%s  –  %s  (in %s)" % (timer_name(tm), fmt_finish(tm["end"], now),
                                                     fmt_left(tm["end"] - now)),
                     font=(FONT, 9)).pack(side="left", padx=(6, 0))
            tk.Button(r, text="Remove", pady=0, font=(FONT, 8),
                      command=lambda tid=tm["id"]: t_remove(tid)).pack(side="right")
    fill_running()

    sb = tk.Frame(small)
    sb.pack(padx=8, pady=8, fill="x")
    tk.Button(sb, text="Start timer", width=10, command=t_save).pack(side="left")
    tk.Button(sb, text="Cancel", width=8, command=close_editor).pack(side="right")

    def show_kind():
        if kind.get() == "small":
            big.pack_forget()
            small.pack(fill="x")
            head.config(text="Small event – timer")
            t_ent.focus_set()
        else:
            small.pack_forget()
            big.pack(fill="x")
            head.config(text=d.strftime("%A, %d %B %Y"))
            if rows:
                rows[-1]["ent"].focus_set()

    win.bind("<Escape>", lambda e: close_editor())

    show_kind()
    win.update_idletasks()
    ww, wh = win.winfo_reqwidth(), win.winfo_reqheight()
    x = max(5, min(x - ww // 2, root.winfo_screenwidth() - ww - 10))
    y = max(5, min(y + 10, root.winfo_screenheight() - wh - 60))
    win.geometry("+%d+%d" % (x, y))
    win.focus_force()
    show_kind()  # focus the right box again after focus_force


def on_click(event):
    d = getattr(event.widget, "_date", None)
    if d:
        open_editor(d, event.x_root, event.y_root)


# ---- navigation ----
def shift(delta):
    mode = view["mode"]
    if mode == "days":
        m = view["m"] + delta
        y = view["y"]
        if m < 1:
            m, y = 12, y - 1
        elif m > 12:
            m, y = 1, y + 1
        view["m"], view["y"] = m, y
    elif mode == "months":
        view["y"] += delta
    else:
        view["ystart"] += 12 * delta
    hide_tip()
    render()


def title_clicked():
    hide_tip()
    if view["mode"] == "days":
        view["mode"] = "months"
    elif view["mode"] == "months":
        view["ystart"] = view["y"] - view["y"] % 12
        view["mode"] = "years"
    else:
        view["mode"] = "days"
    render()


def on_pick(event):
    v = event.widget._value
    if v is None:
        return
    if view["mode"] == "months":
        view["m"] = v
        view["mode"] = "days"
    else:
        view["y"] = v
        view["mode"] = "months"
    render()


def pick_hover(event, on):
    w = event.widget
    if w._base:
        w.config(bg=theme()["hover"] if on else w._base)


def go_today():
    view.update(y=today.year, m=today.month, mode="days")
    render()


state = {"quitting": False}


def quit_app():
    state["quitting"] = True
    try:
        save_notes_now()
    except Exception:
        pass
    if "--child" in sys.argv:
        # leave at once with code 0, so the crash guard never mistakes Exit for a crash
        # (Tk can crash while tearing windows down)
        os._exit(0)
    root.destroy()


def exit_and_disable():
    set_autostart(False)
    quit_app()


# ---- position & dragging ----
def screen_area():
    """Whole desktop area (all monitors on Windows)."""
    if IS_WIN:
        try:
            gm = ctypes.windll.user32.GetSystemMetrics
            left, top, w, h = gm(76), gm(77), gm(78), gm(79)
            if w > 0 and h > 0:
                ox, oy = desk_origin()
                return left - ox, top - oy, left - ox + w, top - oy + h
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


drag = {"on": False, "dx": 0, "dy": 0}
press = {"x": 0, "y": 0, "down": False}


def place_top_right():
    if drag["on"]:
        return
    root.update_idletasks()
    w, h = root.winfo_reqwidth(), root.winfo_reqheight()
    left, top, right, bottom = screen_area()
    if "x" in settings and "y" in settings:
        x = min(max(left, int(settings["x"])), right - w)
        y = min(max(top, int(settings["y"])), bottom - h)
    else:
        x = root.winfo_screenwidth() - w - 30
        y = 50
    if root.winfo_x() != x or root.winfo_y() != y:
        root.geometry("+%d+%d" % (x, y))


def drag_begin(x_root, y_root):
    hide_tip()
    drag["on"] = True
    drag["dx"] = x_root - root.winfo_x()
    drag["dy"] = y_root - root.winfo_y()


def drag_start(event):
    drag_begin(event.x_root, event.y_root)


def drag_move(event):
    if drag["on"]:
        root.geometry("+%d+%d" % (event.x_root - drag["dx"], event.y_root - drag["dy"]))


def drag_end(event):
    if drag["on"]:
        drag["on"] = False
        settings["x"], settings["y"] = root.winfo_x(), root.winfo_y()
        save()
        place_top_right()


# the title is both a button (click) and a drag handle (press and move)
def title_press(event):
    press.update(x=event.x_root, y=event.y_root, down=True)


def title_motion(event):
    if not press["down"]:
        return
    if not drag["on"] and (abs(event.x_root - press["x"]) > 4 or abs(event.y_root - press["y"]) > 4):
        drag_begin(press["x"], press["y"])
    drag_move(event)


def title_release(event):
    was_down = press["down"]
    press["down"] = False
    if drag["on"]:
        drag_end(event)
    elif was_down:
        title_clicked()


def reset_position():
    settings.pop("x", None)
    settings.pop("y", None)
    save()
    place_top_right()


# ---- reminders for small events ----
# One popup of our own in the bottom-right corner, with a sound. It stays until clicked,
# Windows Do Not Disturb does not hide it, and it does not take the keyboard away from a
# game or a program. (No Windows notification as well: that showed every reminder twice.)


def work_area():
    """Screen area without the taskbar (main monitor)."""
    if IS_WIN:
        try:
            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):
                return r.left, r.top, r.right, r.bottom
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 60


popups = []


def place_popups():
    left, top, right, bottom = work_area()
    y = bottom - 12
    for p in popups:
        p.update_idletasks()
        y -= p.winfo_reqheight()
        p.geometry("+%d+%d" % (right - p.winfo_reqwidth() - 12, max(top, y)))
        y -= 8


FADE_MS, FADE_STEPS = 500, 20  # a clicked popup fades out over half a second


def close_popup(p):
    if getattr(p, "_fading", False):
        return  # already fading: a second click does nothing
    p._fading = True

    def step(i):
        try:
            if i < FADE_STEPS:
                p.attributes("-alpha", 1 - (i + 1) / FADE_STEPS)
                root.after(FADE_MS // FADE_STEPS, step, i + 1)
                return
        except Exception:
            pass  # no fading on this system: just close it
        if p in popups:
            popups.remove(p)
        try:
            p.destroy()
        except Exception:
            pass
        place_popups()  # the others move down into the free space

    step(0)


def show_popup(title, body, color):
    t = theme()
    p = tk.Toplevel(root)
    p.overrideredirect(True)  # also means Windows shows it without taking the keyboard focus
    p.attributes("-topmost", True)
    box = tk.Frame(p, bg=t["bg"], highlightthickness=2, highlightbackground=color, highlightcolor=color)
    box.pack()
    tk.Frame(box, height=4, bg=color).pack(fill="x")
    widgets = [box,
               tk.Label(box, text=title, bg=t["bg"], fg=t["fg"], font=(FONT, 11, "bold"),
                        justify="left", wraplength=300),
               tk.Label(box, text=body, bg=t["bg"], fg=t["fg"], font=(FONT, 10),
                        justify="left", wraplength=300),
               tk.Label(box, text="click to close", bg=t["bg"], fg=t["dim"], font=(FONT, 8))]
    widgets[1].pack(anchor="w", padx=14, pady=(8, 2))
    widgets[2].pack(anchor="w", padx=14)
    widgets[3].pack(anchor="e", padx=10, pady=(4, 6))
    for w in widgets:
        w.config(cursor="hand2")
        w.bind("<Button-1>", lambda e, p=p: close_popup(p))
    popups.append(p)
    place_popups()


def notify(title, body, color):
    try:
        show_popup(title, body, color)
    except Exception:
        log_error(traceback.format_exc())
    if IS_WIN:
        try:
            import winsound
            winsound.MessageBeep(0x40)
        except Exception:
            pass


def check_timers():
    """Every few seconds: the 5-minute reminder, then the 'done' one. Works after a restart too:
    a reminder that came due while the calendar was off is shown as soon as it starts."""
    now = time.time()
    changed = finished = False
    for tm in sorted(timers, key=lambda t: t["end"]):
        name, color = timer_name(tm), TIMER_COLORS[tm["color"]]
        at = fmt_time(datetime.datetime.fromtimestamp(tm["end"]).strftime("%H:%M"))
        if not tm["warned"] and now >= tm["end"] - WARN_SECONDS:
            tm["warned"] = True
            changed = True
            if now < tm["end"]:
                notify("%s – %s left" % (name, fmt_left(tm["end"] - now)),
                       "Finishes at %s." % at, color)
        if now >= tm["end"]:
            late = now - tm["end"] > 120
            notify("%s – done" % name,
                   ("Finished at %s." % at) if late else "Finished just now (%s)." % at, color)
            timers.remove(tm)
            changed = finished = True
    if changed:
        save()
    if finished:
        render()  # its underline goes away


def timer_loop():
    try:
        check_timers()
    except Exception:
        log_error(traceback.format_exc())
    root.after(5000, timer_loop)


# ---- right-click menu ----
theme_var = tk.StringVar(value=settings["theme"])
time_var = tk.StringVar(value=settings.get("time_format", "24"))
week_var = tk.IntVar(value=int(settings.get("week_start", 0)))
alpha_var = tk.DoubleVar(value=float(settings["alpha"]))
size_var = tk.IntVar(value=int(settings["size"]))
notes_var = tk.BooleanVar(value=bool(settings.get("notes", True)))


def set_setting(name, value):
    settings[name] = value
    save()
    apply_look()


menu_at = {"x": 0, "y": 0}
menu = tk.Menu(root, tearoff=0)
menu.add_command(label="+ Small event (timer)…",
                 command=lambda: open_editor(today, menu_at["x"], menu_at["y"], "small"))
menu.add_command(label="Go to this month", command=go_today)
menu.add_checkbutton(label="Show notes", variable=notes_var, command=toggle_notes)
menu.add_separator()
m_alpha = tk.Menu(menu, tearoff=0)
for label, v in [("100% (solid)", 1.0), ("92%", 0.92), ("85%", 0.85), ("75%", 0.75),
                 ("65%", 0.65), ("50%", 0.5)]:
    m_alpha.add_radiobutton(label=label, variable=alpha_var, value=v,
                            command=lambda v=v: set_setting("alpha", v))
menu.add_cascade(label="Transparency", menu=m_alpha)
m_size = tk.Menu(menu, tearoff=0)
for label, v in [("Tiny", 7), ("Small", 9), ("Medium", 11), ("Large", 13)]:
    m_size.add_radiobutton(label=label, variable=size_var, value=v,
                           command=lambda v=v: set_setting("size", v))
menu.add_cascade(label="Size", menu=m_size)
m_theme = tk.Menu(menu, tearoff=0)
for label, v in [("Dark", "dark"), ("Light", "light")]:
    m_theme.add_radiobutton(label=label, variable=theme_var, value=v,
                            command=lambda v=v: set_setting("theme", v))
menu.add_cascade(label="Theme", menu=m_theme)
m_week = tk.Menu(menu, tearoff=0)
for label, v in [("Monday", 0), ("Sunday", 6)]:
    m_week.add_radiobutton(label=label, variable=week_var, value=v,
                           command=lambda v=v: set_setting("week_start", v))
menu.add_cascade(label="Week starts on", menu=m_week)
m_time = tk.Menu(menu, tearoff=0)
for label, v in [("24-hour (EU)  21:00", "24"), ("12-hour (US)  9:00 PM", "12")]:
    m_time.add_radiobutton(label=label, variable=time_var, value=v,
                           command=lambda v=v: set_setting("time_format", v))
menu.add_cascade(label="Time format", menu=m_time)
menu.add_command(label="Move back to top-right", command=reset_position)
menu.add_separator()
menu.add_command(label="Exit (starts again next login)", command=quit_app)
menu.add_command(label="Exit and turn off auto-start", command=exit_and_disable)


def show_menu(event):
    hide_tip()
    menu_at.update(x=event.x_root, y=event.y_root)
    try:
        menu.tk_popup(event.x_root, event.y_root)
    finally:
        menu.grab_release()


for cv in cells:
    cv.bind("<Button-1>", on_click)
    cv.bind("<Enter>", on_enter)
    cv.bind("<Leave>", on_leave)
for lb in pick_cells:
    lb.bind("<Button-1>", on_pick)
    lb.bind("<Enter>", lambda e: pick_hover(e, True))
    lb.bind("<Leave>", lambda e: pick_hover(e, False))
btn_prev.bind("<Button-1>", lambda e: shift(-1))
btn_next.bind("<Button-1>", lambda e: shift(1))
for b in (btn_prev, btn_next):
    b.bind("<Enter>", lambda e: e.widget.config(fg=theme()["fg"]))
    b.bind("<Leave>", lambda e: e.widget.config(fg=theme()["dim"]))
title.bind("<Button-1>", title_press)
title.bind("<B1-Motion>", title_motion)
title.bind("<ButtonRelease-1>", title_release)
for w in (header, notes_head):
    w.config(cursor="fleur")
    w.bind("<Button-1>", drag_start)
    w.bind("<B1-Motion>", drag_move)
    w.bind("<ButtonRelease-1>", drag_end)
for w in [header, title, grid, btn_prev, btn_next, picker, notes_head] + day_names + cells + pick_cells:
    w.bind("<Button-3>", show_menu)
    w.bind("<Button-2>", show_menu)  # macOS right-click
root.bind("<Escape>", lambda e: go_today() if view["mode"] != "days" else None)


# ---- Windows: sit on the desktop, behind every program ----
if IS_WIN:
    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetTopWindow.restype = wintypes.HWND
    user32.GetTopWindow.argtypes = [wintypes.HWND]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    HWND_TOPMOST, HWND_NOTOPMOST, HWND_BOTTOM = -1, -2, 1
    FLAGS = 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
    GW_HWNDNEXT = 2
    GWL_EXSTYLE = -20
    WS_EX_TOPMOST = 0x8
    WS_EX_TOOLWINDOW = 0x80
    DESKTOP_CLASSES = ("WorkerW", "Progman")
    MY_PID = os.getpid()
    _cls = ctypes.create_unicode_buffer(64)
    _pid = wintypes.DWORD()
    z = {"mode": None}

    def class_of(h):
        user32.GetClassNameW(h, _cls, 64)
        return _cls.value

    def pid_of(h):
        user32.GetWindowThreadProcessId(h, ctypes.byref(_pid))
        return _pid.value

    def cloaked(h):
        # windows on another virtual desktop (or hidden store apps) are "cloaked"
        val = ctypes.c_int(0)
        try:
            dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            return False
        return val.value != 0

    def covered_by_program(my_hwnd):
        """True if a real program window on this virtual desktop overlaps the calendar."""
        me = wintypes.RECT()
        user32.GetWindowRect(my_hwnd, ctypes.byref(me))
        r = wintypes.RECT()
        h = user32.GetTopWindow(None)
        guard = 0
        while h and guard < 3000:
            guard += 1
            if class_of(h) in DESKTOP_CLASSES:
                break  # everything below this is behind the desktop
            if (h != my_hwnd and user32.IsWindowVisible(h) and not user32.IsIconic(h)
                    and pid_of(h) != MY_PID):
                ex = user32.GetWindowLongW(h, GWL_EXSTYLE)
                if not (ex & (WS_EX_TOPMOST | WS_EX_TOOLWINDOW)) and not cloaked(h):
                    user32.GetWindowRect(h, ctypes.byref(r))
                    if (r.right - r.left > 0 and r.bottom - r.top > 0 and
                            r.left < me.right and r.right > me.left and
                            r.top < me.bottom and r.bottom > me.top):
                        return True
            h = user32.GetWindow(h, GW_HWNDNEXT)
        return False

    def go_front(hwnd):
        if z["mode"] != "front":
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, FLAGS)
            if editor["win"] is not None:
                editor["win"].attributes("-topmost", True)
            z["mode"] = "front"

    def go_back(hwnd, fg):
        if z["mode"] != "back":
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, FLAGS)
            hide_tip()
            if editor["win"] is not None:
                editor["win"].attributes("-topmost", False)
            z["mode"] = "back"
            z["fg"] = None
        if fg != z.get("fg"):  # sink again only when the user switches window
            user32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, FLAGS)
            z["fg"] = fg

    GA_PARENT = 1
    user32.FindWindowW.restype = wintypes.HWND
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.SetParent.restype = wintypes.HWND
    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    desk = {"parent": None}

    def no_taskbar(h):
        ex = user32.GetWindowLongW(h, GWL_EXSTYLE) & 0xFFFFFFFF
        want = (ex | WS_EX_TOOLWINDOW) & ~0x40000  # tool window, not WS_EX_APPWINDOW
        if want != ex:
            user32.SetWindowLongW(h, GWL_EXSTYLE, ctypes.c_long(want - (1 << 32) if want >= 1 << 31 else want).value)

    def embed():
        """Make the calendar part of the desktop (a child of Progman, above the icons).
        The desktop is shared by every virtual desktop and always sits under programs."""
        hwnd = frame_hwnd()
        prog = user32.FindWindowW("Progman", None)
        if not prog:
            return False
        if desk["parent"] == prog and user32.GetAncestor(hwnd, GA_PARENT) == prog:
            return True
        st = user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
        st = (st & ~0x80000000) | 0x40000000  # WS_POPUP -> WS_CHILD
        user32.SetWindowLongW(hwnd, -16, ctypes.c_long(st - (1 << 32) if st >= 1 << 31 else st).value)
        no_taskbar(hwnd)
        if not user32.SetParent(hwnd, prog) and user32.GetAncestor(hwnd, GA_PARENT) != prog:
            return False
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, FLAGS | 0x0020)  # top of the desktop's layers
        desk["parent"] = prog
        relayer()
        place_top_right()
        return True

    def relayer():
        """The Windows 11 desktop only paints 'layered' children, and the layer is
        lost when the window moves into the desktop (or Tk sets 100% opacity)."""
        if not desk["parent"]:
            return
        hwnd = frame_hwnd()
        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex & ~0x80000)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | 0x80000)
        alpha = max(26, min(255, int(round(float(settings["alpha"]) * 255))))
        user32.SetLayeredWindowAttributes(wintypes.HWND(hwnd), 0, alpha, 2)
        user32.RedrawWindow(wintypes.HWND(hwnd), None, None, 0x1 | 0x4 | 0x80 | 0x100)

    def desk_origin():
        if desk["parent"]:
            r = wintypes.RECT()
            user32.GetWindowRect(desk["parent"], ctypes.byref(r))
            return r.left, r.top
        return 0, 0

    def keep_on_desktop():
        hwnd = frame_hwnd()
        if desk["parent"]:
            return  # embedded: Windows keeps it on the desktop for us
        no_taskbar(hwnd)
        fg = user32.GetForegroundWindow()
        if fg and pid_of(fg) == MY_PID:
            return  # user is using the calendar / notes / editor / menu
        # Show on top only when the desktop itself is what the user sees.
        # Clicking the desktop (or switching virtual desktops) while program
        # windows are still open must NOT pull the calendar over them.
        if fg and class_of(fg) in DESKTOP_CLASSES and not covered_by_program(hwnd):
            go_front(hwnd)
        else:
            go_back(hwnd, fg)
else:
    def keep_on_desktop():
        pass

    def embed():
        return False

    def relayer():
        pass

    def desk_origin():
        return 0, 0


def fast_loop():
    try:
        keep_on_desktop()
        if root.state() != "normal":
            root.deiconify()
    except Exception:
        log_error(traceback.format_exc())
    root.after(300, fast_loop)


def slow_loop():
    global today
    try:
        now = datetime.date.today()
        if now != today:
            today = now
            render()
        if IS_WIN and desk["parent"]:
            embed()  # Explorer restarted -> join the new desktop
        place_top_right()
    except Exception:
        log_error(traceback.format_exc())
    root.after(30000, slow_loop)


set_autostart(True)
apply_look()
try:
    embed()
except Exception:
    log_error(traceback.format_exc())
fast_loop()
slow_loop()
root.after(1500, timer_loop)  # first check soon after start: catches up on missed reminders
try:
    root.mainloop()
finally:
    if not state["quitting"]:
        # the window went away without Exit (e.g. Explorer restarted): start again
        try:
            save_notes_now()
        except Exception:
            pass
        if "--child" in sys.argv:
            sys.exit(3)  # the guard starts a fresh copy
        try:
            import subprocess
            import time
            _lock.close()
            time.sleep(3)
            subprocess.Popen([sys.executable, os.path.abspath(__file__)])
        except Exception:
            log_error(traceback.format_exc())
