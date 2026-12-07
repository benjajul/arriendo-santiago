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
from urllib.robotparser import RobotFileParser

import httpx

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0 Safari/537.36 arriendos-santiago-bot (+https://github.com/benjajul/arriendo-santiago)"
)


class PoliteClient:
    def __init__(self, min_delay: float = 2.0, max_delay: float = 4.0, timeout: float = 30.0,
                 respect_robots: bool = True):
        self.min_delay, self.max_delay = min_delay, max_delay
        self.respect_robots = respect_robots
        self._robots: dict[str, RobotFileParser] = {}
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
        host = urlparse(url)
        base = f"{host.scheme}://{host.netloc}"
        if base not in self._robots:
            rp = RobotFileParser()
            try:
                r = self.client.get(base + "/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except httpx.HTTPError:
                rp.parse([])
            self._robots[base] = rp
        return self._robots[base].can_fetch(USER_AGENT, url)

    # -------------------------------------------------------------- get
    def crawl_delay(self, url: str) -> float:
        """Crawl-delay que pide el sitio en su robots.txt (0 si no pide)."""
        host = urlparse(url)
        rp = self._robots.get(f"{host.scheme}://{host.netloc}")
        try:
            return float(rp.crawl_delay(USER_AGENT) or 0) if rp else 0.0
        except (TypeError, ValueError):
            return 0.0

    def _wait(self, url: str = ""):
        delay = random.uniform(self.min_delay, self.max_delay)
        delay = max(delay, self.crawl_delay(url) + 0.5) if url else delay
        elapsed = time.monotonic() - self._last
        if elapsed < delay:
            time.sleep(delay - elapsed)
        self._last = time.monotonic()

    def get(self, url: str, retries: int = 3, **kw) -> httpx.Response | None:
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
                return r
            if r.status_code in (403, 429, 503):
                self.stats["blocked"] += 1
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
