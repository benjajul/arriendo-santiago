"""Cliente HTTP "educado": respeta robots.txt, espera entre requests y reintenta.

Pensado para correr 1 vez por semana con volúmenes moderados. No intenta evadir
bloqueos: si un sitio responde 403/429 de forma sostenida, la fuente se marca
como fallida en el reporte y se sigue con las demás.
"""
from __future__ import annotations

import logging
import random
import time
from urllib.parse import urlparse
import httpx

from .robots import Robots

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0 Safari/537.36 arriendos-santiago-bot (+https://github.com/benjajul/arriendo-santiago)"
)
BOT_NAME = "arriendos-santiago-bot"   # nombre con el que nos buscamos en los robots.txt
MAX_BLOCKED_IN_A_ROW = 3              # tras 3 bloqueos seguidos, el sitio se deja para la próxima corrida
COOLDOWN_S = 120                      # pausa tras un 403 antes de pedir la siguiente página


class PoliteClient:
    def __init__(self, min_delay: float = 2.0, max_delay: float = 4.0, timeout: float = 30.0,
                 respect_robots: bool = True):
        self.min_delay, self.max_delay = min_delay, max_delay
        self.respect_robots = respect_robots
        self._robots: dict[str, Robots] = {}
        self._blocked_row: dict[str, int] = {}
        self.host_delay: dict[str, tuple[float, float]] = {}   # pausa propia de un portal (más lenta)
        self._last = 0.0
        self.client = httpx.Client(
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "es-CL,es;q=0.9",
                "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            },
            timeout=timeout,
            follow_redirects=True,
            http2=False,
        )
        self.stats = {"requests": 0, "errors": 0, "blocked": 0}

    # -------------------------------------------------------------- robots
    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        return self.robots(url).can_fetch(url)

    def robots(self, url: str) -> Robots:
        host = urlparse(url)
        base = f"{host.scheme}://{host.netloc}"
        if base not in self._robots:
            text = ""
            try:
                r = self.client.get(base + "/robots.txt")
                text = r.text if r.status_code == 200 else ""
            except httpx.HTTPError:
                pass
            self._robots[base] = Robots(text, BOT_NAME, USER_AGENT)
        return self._robots[base]

    # -------------------------------------------------------------- get
    def crawl_delay(self, url: str) -> float:
        """Crawl-delay que pide el sitio en su robots.txt (0 si no pide)."""
        host = urlparse(url)
        rp = self._robots.get(f"{host.scheme}://{host.netloc}")
        return float(rp.crawl_delay or 0) if rp else 0.0

    def _wait(self, url: str = ""):
        lo, hi = self.host_delay.get(urlparse(url).netloc, (self.min_delay, self.max_delay)) if url else (self.min_delay, self.max_delay)
        delay = random.uniform(lo, hi)
        delay = max(delay, self.crawl_delay(url) + 0.5) if url else delay
        elapsed = time.monotonic() - self._last
        if elapsed < delay:
            time.sleep(delay - elapsed)
        self._last = time.monotonic()

    def get(self, url: str, retries: int = 3, **kw) -> httpx.Response | None:
        host = urlparse(url).netloc
        if self._blocked_row.get(host, 0) >= MAX_BLOCKED_IN_A_ROW:
            return None  # el sitio nos está bloqueando: no insistir en esta corrida
        if not self.allowed(url):
            log.warning("robots.txt no permite %s", url)
            return None
        for attempt in range(1, retries + 1):
            self._wait(url)
            self.stats["requests"] += 1
            try:
                r = self.client.get(url, **kw)
            except httpx.HTTPError as e:
                log.warning("error de red %s (%s/%s): %s", url, attempt, retries, e)
                self.stats["errors"] += 1
                time.sleep(5 * attempt)
                continue
            if r.status_code == 200:
                self._blocked_row[host] = 0
                return r
            if r.status_code in (403, 429, 503):
                self.stats["blocked"] += 1
                if r.status_code == 403:
                    self._blocked_row[host] = self._blocked_row.get(host, 0) + 1
                    if self._blocked_row[host] >= MAX_BLOCKED_IN_A_ROW:
                        log.warning("%s bloquea esta conexión; se deja para la próxima corrida", host)
                        return None
                    # un "prohibido" suele ser por ir rápido: se baja el ritmo con ese portal y se pausa
                    lo, hi = self.host_delay.get(host, (self.min_delay, self.max_delay))
                    self.host_delay[host] = (lo * 1.5, hi * 1.5)
                    log.warning("%s respondió 403: pausa de %s s y ritmo más lento", host, COOLDOWN_S)
                    time.sleep(COOLDOWN_S)
                    break
                wait = 30 * attempt
                log.warning("HTTP %s en %s, espero %ss", r.status_code, url, wait)
                time.sleep(wait)
                continue
            if r.status_code == 404:
                return None
            log.warning("HTTP %s en %s", r.status_code, url)
            self.stats["errors"] += 1
        return None

    def close(self):
        self.client.close()
