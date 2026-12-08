import os
import tempfile

# Las pruebas nunca tocan los datos reales: antes de importar nada del paquete (que fija sus rutas al importarse)
# se apunta XDG_DATA_HOME a una carpeta temporal. También se fija el idioma, para que los textos sean los del
# idioma fuente (español) vengan los .mo compilados o no.
# Dentro del entorno aislado de test_gui.py no se toca: ya trae sus propias carpetas temporales.
if not os.environ.get("JOSEFLIX_REQUEST_GUI"):
    os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="joseflix-tests-")
os.environ["LANGUAGE"] = "es"
os.environ.pop("TMDB_API_KEY", None)

# tests/gui solo se recoge dentro del entorno aislado que prepara test_gui.py: así un `pytest` normal
# nunca abre ventanas en el escritorio ni toca los datos del usuario.
collect_ignore = [] if os.environ.get("JOSEFLIX_REQUEST_GUI") else ["gui"]
