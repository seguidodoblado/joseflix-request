"""Dobles de los servicios externos."""
import io
import json
import urllib.error

TOKEN = "token-de-prueba"


class FakeTMDB:
    """Sustituye a `urllib.request.urlopen` en la consulta de TMDB."""

    def __init__(self):
        self.requests = []
        self.error = None
        self.title = "Matrix"

    def __call__(self, request, timeout=None):
        url = getattr(request, "full_url", request)
        self.requests.append(url)
        if self.error:
            raise urllib.error.URLError(self.error)
        assert request.get_header("Authorization") == f"Bearer {TOKEN}"
        data = {"title": self.title, "release_date": "1999-03-31", "overview": "Sinopsis."}
        return io.BytesIO(json.dumps(data).encode())
