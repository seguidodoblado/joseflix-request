"""Andamiaje de las pruebas de interfaz. La primera parte vale para cualquier proyecto GTK 4; la segunda sustituye
los accesos de Joseflix Request al exterior (TMDB, navegador y reinicio)."""
import functools
import itertools
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser

import gi

gi.require_version("Gtk", "4.0")
import pytest
from fakes import TOKEN, FakeTMDB
from gi.repository import Gio, GLib, Gtk

from joseflix_request import config, tmdb
from joseflix_request.ui import gui

# --- Genérico ----------------------------------------------------------------


def pump(condition=lambda: False, timeout: float = 15, what: str = ""):
    """Hace girar el bucle de GTK hasta que se cumpla `condition`."""
    context = GLib.MainContext.default()
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            pytest.fail(f"Se agotó el tiempo esperando: {what}")
        if not context.iteration(False):
            time.sleep(0.01)


def settle():
    """Espera a los hilos de trabajo y despacha lo que hayan dejado para la interfaz."""
    pump(lambda: threading.active_count() == 1, what="que terminen los hilos")
    context = GLib.MainContext.default()
    for _ in range(200):
        if not context.iteration(False):
            break


def descendants(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from descendants(child)
        child = child.get_next_sibling()


def texts(widget) -> list[str]:
    return [w.get_text() for w in descendants(widget) if isinstance(w, Gtk.Label)]


def button(widget, label: str):
    """El botón visible con ese texto (propio o de una etiqueta interior)."""
    found = [
        w for w in descendants(widget)
        if isinstance(w, Gtk.Button) and w.get_visible()
        and (w.get_label() == label or label in texts(w))
    ]
    assert len(found) == 1, f"botón «{label}»: {len(found)} coincidencias"
    return found[0]


def click(widget, label: str):
    target = button(widget, label)
    assert target.get_sensitive(), f"el botón «{label}» está desactivado"
    target.emit("clicked")


def visible_windows(excluding=()):
    return [w for w in Gtk.Window.list_toplevels() if w.get_visible() and w not in excluding]


def new_window(excluding):
    """Espera a la ventana (diálogo) que aparezca además de las de `excluding`."""
    pump(lambda: visible_windows(excluding), what="que aparezca un diálogo")
    found = visible_windows(excluding)
    assert len(found) == 1
    return found[0]


@pytest.fixture(autouse=True)
def no_silent_errors(monkeypatch, caplog):
    """Una excepción en un callback o un hilo hace fallar la prueba (GTK solo la imprime). También lo que la
    aplicación atrapa y registra: la prueba que provoque un error a propósito debe vaciarlo con `expected_log`."""
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda _type, error, _trace: errors.append(repr(error)))
    monkeypatch.setattr(threading, "excepthook", lambda args: errors.append(repr(args.exc_value)))
    monkeypatch.setattr(sys, "unraisablehook", lambda args: errors.append(repr(args.exc_value)))
    yield
    assert not errors
    logged = [r.getMessage() for r in caplog.get_records("call") if r.levelno >= logging.ERROR]
    assert not logged


@pytest.fixture
def expected_log(caplog):
    def check(*messages: str):
        assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == list(messages)
        caplog.get_records("call").clear()

    return check


@pytest.fixture(autouse=True)
def isolation(monkeypatch):
    """Comprueba el aislamiento que prepara test_gui.py y corta también los accesos desde Python."""
    assert os.environ.get("JOSEFLIX_REQUEST_GUI") == "1"
    data = os.environ["XDG_DATA_HOME"]
    for path in (config.DB, config.CONFIG, config.BACKUPS_DIR, config.POSTERS_DIR):
        assert path.is_relative_to(data), path
    assert [name for _, name in socket.if_nameindex()] == ["lo"], "el proceso tiene red"

    def refuse(*args, **_kwargs):
        raise AssertionError(f"las pruebas de interfaz no salen al exterior: {args}")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(webbrowser, "open", refuse)
    monkeypatch.setattr(Gio.AppInfo, "launch_default_for_uri", refuse)
    monkeypatch.setattr(Gtk.UriLauncher, "launch", refuse)


# --- Joseflix Request --------------------------------------------------------


def press(dialog, response):
    """Pulsa el botón de un `Gtk.Dialog` por su respuesta: los textos de OK/Sí/No los pone GTK."""
    dialog.get_widget_for_response(response).emit("clicked")
    settle()


@pytest.fixture(autouse=True)
def clean_data(isolation):
    shutil.rmtree(config.APP_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def server(monkeypatch):
    """TMDB en memoria: se ejecuta la consulta real, con otro `opener`."""
    fake = FakeTMDB()
    monkeypatch.setattr(tmdb, "lookup", functools.partial(tmdb.lookup, opener=fake))
    return fake


@pytest.fixture
def token():
    config.set_token(TOKEN)


_serial = itertools.count()


@pytest.fixture
def start(monkeypatch):
    """Arranca la aplicación sin ejecutar su bucle. Lo que haya que sembrar va antes de llamarlo."""
    started = []

    def build():
        # Un identificador por arranque: dos aplicaciones no pueden exportarse en el mismo bus a la vez
        monkeypatch.setattr(gui, "APPLICATION_ID", f"{gui.APPLICATION_ID}.Test{next(_serial)}")
        app = gui.App()
        app.quits = []
        monkeypatch.setattr(app, "quit", lambda: app.quits.append(True))
        assert app.register(None)
        app.activate()
        started.append(app)
        settle()
        return app

    theme = Gtk.Settings.get_default().get_property("gtk-theme-name")
    yield build
    settle()
    for window in visible_windows():
        window.destroy()
    for app in started:
        if app.poster_refresh_src:
            GLib.source_remove(app.poster_refresh_src)
        app.store.db.close()
    Gtk.Settings.get_default().set_property("gtk-theme-name", theme)
    settle()
