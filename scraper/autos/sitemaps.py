"""Lectura de sitemaps (los índices que los portales publican para los buscadores).

Para Chileautos y Kavak es la vía que su robots.txt deja abierta: sus buscadores
internos están bloqueados para robots, pero publican sitemaps con los avisos.
"""
from __future__ import annotations

import gzip
import logging
import re
from typing import Callable, Iterator

log = logging.getLogger(__name__)
LOC_RE = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.S | re.I)


def locs(xml: str) -> list[str]:
    return [u.replace("&amp;", "&") for u in LOC_RE.findall(xml or "")]


def is_index(xml: str) -> bool:
    return "<sitemapindex" in (xml or "")[:2000].lower()


def crawl(client, roots: list[str], keep_sitemap: Callable[[str], bool] = lambda u: True,
          max_sitemaps: int = 40) -> Iterator[str]:
    """Recorre índices y sitemaps; entrega las URLs de páginas (no de otros sitemaps)."""
    queue, seen, n = list(roots), set(), 0
    while queue and n < max_sitemaps:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        r = client.get(sm)
        n += 1
        if r is None:
            continue
        body = r.content
        if sm.endswith(".gz") or body[:2] == b"\x1f\x8b":
            try:
                body = gzip.decompress(body)
            except OSError:
                continue
        xml = body.decode("utf-8", "replace")
        if is_index(xml):
            queue.extend(u for u in locs(xml) if keep_sitemap(u))
        else:
            yield from locs(xml)
