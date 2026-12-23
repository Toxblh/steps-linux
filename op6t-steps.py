#!/usr/bin/python3
"""Steps per day, counted by motiond (/var/lib/motiond/steps.csv). op6t-steps --selftest checks the parser."""
import os, sys, tempfile
from datetime import date, timedelta

FILE = os.environ.get("MOTION_FILE", "/var/lib/motiond/steps.csv")
DAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")


def load(path):
    days = {}
    try:
        with open(path) as f:
            for line in f:
                d, _, n = line.strip().partition(",")
                if n.isdigit():
                    days[d] = int(n)
    except FileNotFoundError:
        pass
    return days


def num(n):
    return f"{n:,}".replace(",", "\u202f")


def last(days, today, n=14):
    """newest first, nothing before the first recorded day"""
    first = min(days, default=today.isoformat())
    return [(d, days.get(d.isoformat(), 0)) for d in (today - timedelta(i) for i in range(n))
            if d == today or d.isoformat() >= first]


def selftest():
    with tempfile.NamedTemporaryFile("w", suffix=".csv") as f:
        f.write("2026-01-01,5\nbroken\n2026-01-03,1234\n")
        f.flush()
        got = [n for _, n in last(load(f.name), date(2026, 1, 3), 9)]
    assert got == [1234, 0, 5] and num(1234) == "1\u202f234" and load("/nonexistent") == {}
    print("selftest ok")


def main():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gio, GLib, Gtk

    def activate(app):
        win = app.get_active_window()
        if win:
            return win.present()
        big = Gtk.Label(css_classes=["title-1", "numeric"], margin_top=18)
        note = Gtk.Label(css_classes=["dim-label"], wrap=True, justify=Gtk.Justification.CENTER)
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"], margin_top=18)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=12, margin_bottom=24,
                      margin_start=12, margin_end=12)
        for w in (big, note, rows):
            box.append(w)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(
            child=Adw.Clamp(child=box, maximum_size=480), hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        win = Adw.ApplicationWindow(application=app, title="Шаги", content=view, default_width=360, default_height=680)

        def refresh(*_):
            days = load(FILE)
            fortnight = last(days, date.today())
            week = fortnight[:7]
            big.set_label(num(week[0][1]))
            note.set_label(f"шагов сегодня, в среднем за неделю {num(sum(n for _, n in week) // len(week))}\n"
                           "число обновляется раз в полминуты" if os.path.exists(FILE) else "служба motiond ещё не записала ни одного шага")
            rows.remove_all()
            top = max(n for _, n in fortnight) or 1
            for d, n in fortnight:
                bar = Gtk.ProgressBar(fraction=n / top, hexpand=True, valign=Gtk.Align.CENTER)
                line = Gtk.Box(spacing=12, margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
                line.append(Gtk.Label(label=f"{DAYS[d.weekday()]} {d:%d.%m}", width_chars=8, xalign=0, css_classes=["numeric"]))
                line.append(bar)
                line.append(Gtk.Label(label=num(n), width_chars=7, xalign=1, css_classes=["numeric"]))
                rows.append(Gtk.ListBoxRow(child=line, activatable=False))
            return True
        refresh()
        win.monitor = Gio.File.new_for_path(FILE).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        win.monitor.connect("changed", refresh)
        win.connect("notify::is-active", refresh)   # a new day may have begun
        win.present()

    app = Adw.Application(application_id="ru.toxblh.Op6tSteps")
    app.connect("activate", activate)
    GLib.set_application_name("Шаги")
    sys.exit(app.run(sys.argv[:1]))


if __name__ == "__main__":
    selftest() if sys.argv[1:] == ["--selftest"] else main()
