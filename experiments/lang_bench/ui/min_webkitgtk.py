"""min.html in a WebKitGTK 4.1 window (experiments D43): the web engine a Bun webview app
(webview-bun, Electrobun) uses on Linux, hosted here by a tiny PyGObject shell because the
prebuilt webview-bun needs WebKitGTK 6.0, which isn't installed. The page animates itself.

  /usr/bin/python3 min_webkitgtk.py IDLE_S STREAM_S      (run under GDK_BACKEND=broadway)
"""
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2  # noqa: E402

idle_s, stream_s = float(sys.argv[1]), float(sys.argv[2])
win = Gtk.Window(default_width=800, default_height=480)
view = WebKit2.WebView()
win.add(view)


def on_title(v, _):
    if v.get_title() == "FIRST_FRAME":
        print("FIRST_FRAME", flush=True)


view.connect("notify::title", on_title)
url = Path(__file__).with_name("min.html").as_uri() + f"?drive=self&idle={int(idle_s * 1000)}"
view.load_uri(url)
win.show_all()
GLib.timeout_add(int((idle_s + stream_s) * 1000), Gtk.main_quit)
Gtk.main()
