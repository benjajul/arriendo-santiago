"""robots.txt con comodines, como lo interpretan Google y la RFC 9309.

El lector de la biblioteca estándar (urllib.robotparser) no entiende `*` ni `$`,
y varios portales los usan (Portal Inmobiliario, Mercado Libre, Chileautos...).
Reglas:
  - Se usa el grupo cuyo User-agent coincide con el nuestro; si no hay, el grupo `*`.
  - Gana la regla más larga que calce; si empatan, gana Allow.
  - `*` calza cualquier secuencia y `$` marca el final de la URL.
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse


class Robots:
    def __init__(self, text: str, agent: str, full_ua: str = ""):
        self.rules: list[tuple[bool, str, re.Pattern]] = []
        self.crawl_delay: Optional[float] = None
        self.sitemaps: list[str] = []
        groups: list[tuple[list[str], list[tuple[str, str]]]] = []
        agents: list[str] = []
        lines: list[tuple[str, str]] = []
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, val = (p.strip() for p in line.split(":", 1))
            key = key.lower()
            if key == "sitemap":
                self.sitemaps.append(val)
                continue
            if key == "user-agent":
                if not last_was_agent and agents:
                    groups.append((agents, lines))
                    agents, lines = [], []
                agents.append(val.lower())
                last_was_agent = True
                continue
            last_was_agent = False
            if agents:
                lines.append((key, val))
        if agents:
            groups.append((agents, lines))

        token = agent.lower().split("/")[0].split(" ")[0]
        ua = full_ua.lower()
        # Un grupo nos aplica si nombra a nuestro robot o si su nombre es el comienzo de
        # nuestro User-Agent completo (p. ej. Kavak bloquea "mozilla/5"): ante la duda, se obedece.
        chosen = [g for g in groups if any(a != "*" and (a in agent.lower() or (ua and ua.startswith(a))) for a in g[0])
                  or token in g[0]]
        if not chosen:
            chosen = [g for g in groups if "*" in g[0]]
        for _, ls in chosen:
            for key, val in ls:
                if key in ("allow", "disallow") and val:
                    self.rules.append((key == "allow", val, self._compile(val)))
                elif key == "crawl-delay":
                    try:
                        self.crawl_delay = float(val)
                    except ValueError:
                        pass

    @staticmethod
    def _compile(path: str) -> re.Pattern:
        end = path.endswith("$")
        body = re.escape(path[:-1] if end else path).replace(r"\*", ".*")
        return re.compile(body + ("$" if end else ""))

    def can_fetch(self, url: str) -> bool:
        p = urlparse(url)
        target = (p.path or "/") + (f"?{p.query}" if p.query else "")
        best_len, allowed = -1, True
        for allow, path, rx in self.rules:
            if rx.match(target):
                n = len(path)
                if n > best_len or (n == best_len and allow):
                    best_len, allowed = n, allow
        return allowed
