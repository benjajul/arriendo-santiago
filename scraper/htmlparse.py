"""Lectura de HTML con BeautifulSoup y el parser de la biblioteca estándar.

Es 100 % Python: no instala DLL ni binarios, así que funciona en equipos con
Control de aplicaciones / Smart App Control de Windows (que bloquea librerías
compiladas como selectolax o lxml).

Ofrece una interfaz mínima para los parsers de cada portal:
    tree = HTMLParser(html)
    tree.css("li.item")          -> lista de nodos
    tree.css_first("h1")         -> nodo o None
    node.text(separator=" ", strip=True)
    node.attributes.get("href")
    node.tag, node.parent, node.iter()  (hijos directos)
"""
from __future__ import annotations

import re
from typing import Iterator, Optional

from bs4 import BeautifulSoup, Tag

# Scripts (salvo JSON-LD), estilos e íconos SVG: no se usan y hacen muy lento el parser estándar
# (Portal Inmobiliario trae un script de ~800 KB por página). Las coordenadas se buscan aparte
# sobre el HTML original, así que quitarlos no pierde datos.
_NOISE = re.compile(
    r"<script\b(?![^>]*application/ld\+json)[^>]*>.*?</script\s*>"
    r"|<style\b[^>]*>.*?</style\s*>"
    r"|<svg\b[^>]*>.*?</svg\s*>"
    r"|<noscript\b[^>]*>.*?</noscript\s*>"
    r"|<!--.*?-->",
    re.S | re.I,
)


class Node:
    __slots__ = ("_t",)

    def __init__(self, tag: Tag):
        self._t = tag

    # --- búsqueda
    def css(self, selector: str) -> list["Node"]:
        return [Node(t) for t in self._t.select(selector)]

    def css_first(self, selector: str) -> Optional["Node"]:
        t = self._t.select_one(selector)
        return Node(t) if t is not None else None

    # --- contenido
    def text(self, separator: str = "", strip: bool = False) -> str:
        if self._t.name in ("script", "style"):
            raw = "".join(str(c) for c in self._t.contents)
            return raw.strip() if strip else raw
        return self._t.get_text(separator=separator, strip=strip)

    @property
    def attributes(self) -> dict[str, str]:
        return {k: (" ".join(v) if isinstance(v, list) else v) for k, v in self._t.attrs.items()}

    @property
    def tag(self) -> str:
        return self._t.name

    @property
    def parent(self) -> Optional["Node"]:
        p = self._t.parent
        return Node(p) if isinstance(p, Tag) else None

    def iter(self) -> Iterator["Node"]:
        """Hijos directos que son elementos (como selectolax)."""
        for c in self._t.children:
            if isinstance(c, Tag):
                yield Node(c)

    @property
    def body(self) -> Optional["Node"]:
        b = self._t.find("body")
        return Node(b) if b is not None else None


# Variante que además conserva el JSON de la aplicación (__NEXT_DATA__ y similares),
# donde varios portales de autos traen los datos de cada aviso.
_NOISE_KEEP_JSON = re.compile(
    r"<script\b(?![^>]*(?:application/ld\+json|application/json|__NEXT_DATA__))[^>]*>.*?</script\s*>"
    + _NOISE.pattern.split("</script\\s*>", 1)[1],
    re.S | re.I,
)


def slim(html: str, keep_json: bool = False) -> str:
    return (_NOISE_KEEP_JSON if keep_json else _NOISE).sub("", html)


def HTMLParser(html: str, keep_json: bool = False) -> Node:  # noqa: N802
    return Node(BeautifulSoup(slim(html, keep_json), "html.parser"))
