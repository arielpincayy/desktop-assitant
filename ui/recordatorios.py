#!/usr/bin/env python3
"""Ventana para administrar recordatorios (GTK3 + WebKitGTK, como la mascota)."""

import os
import sys
from pathlib import Path
from urllib.parse import urlencode

import gi
import requests

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # CONFIG vive en la raíz
import CONFIG

HTML = Path(__file__).resolve().parents[1] / "assets" / "recordatorios" / "index.html"
API_URL = os.getenv("REMINDERS_API_URL", "http://localhost:8001").rstrip("/")

# prgname = nombre de ulu.desktop: así el dock/Wayland asocia la ventana al icono
GLib.set_prgname("ulu")
GLib.set_application_name("ULU")
ICON = Path(__file__).resolve().parents[1] / "assets" / "fantasmita.svg"
Gtk.Window.set_default_icon_from_file(str(ICON))

win = Gtk.Window(title="ULU")
win.set_default_size(440, 680)


def finish_desktop_conversation(_window) -> None:
    """Finaliza la conversación antes de salir, sin impedir el cierre si falla la API."""
    try:
        response = requests.post(f"{API_URL}/chat/new", timeout=2)
        response.raise_for_status()
    except requests.RequestException as exc:
        print(
            f"Memoria: no se pudo finalizar el chat al cerrar la ventana: "
            f"{type(exc).__name__}",
            file=sys.stderr,
        )
    Gtk.main_quit()


win.connect("destroy", finish_desktop_conversation)

webview = WebKit2.WebView()


def on_decide_policy(_view, decision, _decision_type) -> bool:
    """Abre los enlaces fuera del WebView: un clic no debe sacar al usuario del chat."""
    if decision.get_navigation_type() != WebKit2.NavigationType.LINK_CLICKED:
        return False
    decision.ignore()
    Gtk.show_uri_on_window(
        win, decision.get_request().get_uri(), Gtk.get_current_event_time()
    )
    return True


webview.connect("decide-policy", on_decide_policy)
# La página es file://: sin esto el fetch a la API se bloquea por CORS.
webview.get_settings().set_allow_universal_access_from_file_urls(True)
webview.load_uri(f"{HTML.as_uri()}?{urlencode({'api': API_URL, 'user': CONFIG.USER_ID})}")
win.add(webview)
win.show_all()
Gtk.main()
