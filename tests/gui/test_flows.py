"""Flujos de la aplicación sobre la ventana real."""
import subprocess

import pytest
from conftest import (
    button,
    click,
    descendants,
    new_window,
    press,
    pump,
    settle,
    texts,
    visible_windows,
)
from gi.repository import Gio, Gtk

from joseflix_request import __version__, config
from joseflix_request.store import Store

URL = "https://www.themoviedb.org/movie/603-the-matrix"


def seed(*titles, requesters=(), **fields):
    store = Store()
    for name in requesters:
        store.add_requester(name)
    for title in titles:
        store.save({"title": title, "media_type": "Película", "status": "Solicitado", "priority": "Normal",
                    "request_date": "2026-01-02", "requester": "", "year": "1999", "overview": "",
                    "poster_path": "", "tmdb_url": URL, "download_method": "Sin método",
                    "download_url": "", "notes": "", **fields})
    store.db.close()


def rows(app):
    found = []
    while (row := app.list.get_row_at_index(len(found))) is not None:
        found.append(row)
    return found


def titles(app):
    return [row.data["title"] for row in rows(app)]


def of_type(widget, kind):
    return [w for w in descendants(widget) if isinstance(w, kind)]


def dialog_after(action):
    before = visible_windows()
    action()
    return new_window(before)


def message(dialog):
    return dialog.get_property("text")


def open_row(app, index=0):
    return dialog_after(lambda: app.list.emit("row-activated", rows(app)[index]))


def test_starts_empty(start):
    app = start()
    assert app.win.get_visible()
    assert rows(app) == []
    assert app.count_label.get_text() == "0 peticiones"


def test_tmdb_settings_save_the_token(start):
    app = start()
    dialog = dialog_after(lambda: click(app.win, "Configurar TMDB…"))
    of_type(dialog, Gtk.Entry)[0].set_text("  secreto  ")
    press(dialog, Gtk.ResponseType.OK)
    assert config.get_token() == "secreto"
    assert config.CONFIG.stat().st_mode & 0o777 == 0o600


def test_tmdb_settings_cancel_keeps_the_token(start, token):
    app = start()
    dialog = dialog_after(lambda: click(app.win, "Configurar TMDB…"))
    of_type(dialog, Gtk.Entry)[0].set_text("otro")
    press(dialog, Gtk.ResponseType.CANCEL)
    assert config.get_token() == "token-de-prueba"


def test_about(start):
    app = start()
    about = dialog_after(lambda: click(app.win, "Acerca de"))
    assert isinstance(about, Gtk.AboutDialog)
    assert about.get_version() == __version__
    assert about.get_license_type() == Gtk.License.GPL_3_0


@pytest.fixture
def restarts(monkeypatch):
    commands = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **_kwargs: commands.append(command))
    return commands


def test_language_is_saved_and_restarts(start, restarts):
    app = start()
    dialog = dialog_after(lambda: click(app.win, "Idioma…"))
    of_type(dialog, Gtk.DropDown)[0].set_selected(2)
    press(dialog, Gtk.ResponseType.OK)
    assert config.language() == "en"
    assert restarts == [["/proc/self/exe", "-m", "joseflix_request"]]
    assert app.quits


def test_theme_is_saved_and_restarts(start, restarts):
    app = start()
    click(app.win, "Modo oscuro")
    assert config.dark_mode() is True
    assert len(restarts) == 1 and app.quits


def new_request(app):
    editor = dialog_after(lambda: click(app.win, "Nueva petición"))
    of_type(editor, Gtk.Entry)[0].set_text(URL)
    return editor


def test_new_request_is_saved(start, token, server):
    app = start()
    editor = new_request(app)
    click(editor, "Guardar")
    settle()
    assert not editor.get_visible()
    assert len(server.requests) == 1
    assert titles(app) == ["Matrix"]
    saved = app.store.rows()
    assert [(r["title"], r["year"], r["status"]) for r in saved] == [("Matrix", "1999", "Solicitado")]


def test_tmdb_failure_is_shown_and_nothing_is_saved(start, token, server):
    app = start()
    server.error = "sin conexión"
    editor = new_request(app)
    error = dialog_after(lambda: click(editor, "Guardar"))
    assert "sin conexión" in message(error)
    press(error, Gtk.ResponseType.OK)
    assert editor.get_visible()
    assert app.store.rows() == []


def test_edit_request(start, token):
    seed("Antigua")
    app = start()
    editor = open_row(app)
    of_type(editor, Gtk.TextView)[0].get_buffer().set_text("Nota nueva")
    click(editor, "Guardar")
    settle()
    assert titles(app) == ["Matrix"]
    assert app.store.rows()[0]["notes"] == "Nota nueva"


@pytest.mark.parametrize(("response", "left"), [(Gtk.ResponseType.CANCEL, ["Matrix"]),
                                                (Gtk.ResponseType.OK, [])])
def test_delete_request(start, response, left):
    seed("Matrix")
    app = start()
    editor = open_row(app)
    confirm = dialog_after(lambda: click(editor, "Eliminar"))
    press(confirm, response)
    assert [r["title"] for r in app.store.rows()] == left
    assert titles(app) == left


def test_open_download_link(start, monkeypatch):
    seed("Matrix", download_url="https://example.invalid/fichero")
    opened = []
    monkeypatch.setattr(Gio.AppInfo, "launch_default_for_uri", lambda url, _context: opened.append(url))
    app = start()
    click(open_row(app), "Abrir enlace")
    assert opened == ["https://example.invalid/fichero"]


@pytest.mark.xfail(strict=True, reason="El título se mete sin escapar en el marcado de la cabecera de la ficha")
def test_title_with_ampersand_in_the_editor(start):
    seed("Law & Order")
    app = start()
    assert "Law & Order (1999)" in texts(open_row(app))


def test_search_and_sort(start):
    seed("Alien")
    seed("Brazil", request_date="2026-02-03")
    app = start()
    assert titles(app) == ["Alien", "Brazil"]
    app.sort_btn.emit("clicked")
    assert titles(app) == ["Brazil", "Alien"]
    assert config.sort_desc() is True
    app.search.set_text("ali")
    pump(lambda: titles(app) == ["Alien"], what="que se aplique la búsqueda")
    assert app.count_label.get_text() == "1 petición"


@pytest.mark.parametrize(("response", "left"), [(Gtk.ResponseType.CANCEL, ["Alien", "Brazil"]),
                                                (Gtk.ResponseType.OK, ["Alien"])])
def test_clear_notified(start, response, left):
    seed("Alien")
    seed("Brazil", status="Notificado")
    app = start()
    confirm = dialog_after(lambda: click(app.win, "Limpiar notificados"))
    press(confirm, response)
    assert titles(app) == left


def requesters_dialog(app):
    return dialog_after(lambda: click(app.win, "Gestionar peticionarios…"))


def select_requester(dialog, name):
    listbox = of_type(dialog, Gtk.ListBox)[0]
    index = 0
    while listbox.get_row_at_index(index).get_child().get_text() != name:
        index += 1
    listbox.select_row(listbox.get_row_at_index(index))


def test_create_rename_and_delete_requester(start):
    seed("Alien", requesters=["Ana"], requester="Ana")
    app = start()
    dialog = requesters_dialog(app)
    entry = of_type(dialog, Gtk.Entry)[0]

    entry.set_text("Luis")
    click(dialog, "Crear")
    assert app.store.requesters() == ["Ana", "Luis"]

    select_requester(dialog, "Ana")
    entry.set_text("Eva")
    click(dialog, "Editar")
    assert app.store.requesters() == ["Eva", "Luis"]
    assert rows(app)[0].data["requester"] == "Eva"

    select_requester(dialog, "Eva")
    press(dialog_after(lambda: click(dialog, "Borrar")), Gtk.ResponseType.NO)
    assert app.store.requesters() == ["Eva", "Luis"]
    select_requester(dialog, "Eva")   # en Xvfb se pierde al cerrar la confirmación; en el escritorio real, no
    press(dialog_after(lambda: click(dialog, "Borrar")), Gtk.ResponseType.YES)
    assert app.store.requesters() == ["Luis"]
    assert rows(app)[0].data["requester"] == ""


def test_empty_requester_name_is_rejected(start):
    app = start()
    dialog = requesters_dialog(app)
    warning = dialog_after(lambda: click(dialog, "Crear"))
    assert "vacío" in message(warning)
    assert app.store.requesters() == []


def test_backup_now(start):
    seed("Alien")
    app = start()
    before = set(config.list_backups())
    info = dialog_after(lambda: click(app.win, "Copia de seguridad ahora"))
    created = set(config.list_backups()) - before
    assert len(created) == 1
    assert str(created.pop()) in message(info)


def restore(app, name):
    dialog = dialog_after(lambda: click(app.win, "Restaurar copia de seguridad…"))
    listbox = of_type(dialog, Gtk.ListBox)[0]
    index = [b.name for b in config.list_backups()].index(name)
    listbox.select_row(listbox.get_row_at_index(index))
    return dialog_after(lambda: button(dialog, "Restaurar").emit("clicked"))


def backup_of(*titles_):
    seed(*titles_)
    return config.make_backup().name


def test_restore_backup(start):
    old = backup_of("Alien")
    seed("Brazil")
    app = start()
    done = dialog_after(lambda: press(restore(app, old), Gtk.ResponseType.YES))
    assert "restaurada" in message(done)
    press(done, Gtk.ResponseType.OK)
    assert app.quits
    store = Store()
    assert [r["title"] for r in store.rows()] == ["Alien"]
    store.db.close()


def test_restore_cancelled(start):
    old = backup_of("Alien")
    seed("Brazil")
    app = start()
    press(restore(app, old), Gtk.ResponseType.NO)
    assert sorted(r["title"] for r in app.store.rows()) == ["Alien", "Brazil"]
