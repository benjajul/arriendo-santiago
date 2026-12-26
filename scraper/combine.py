"""Junta los datos de esta corrida con los que ya están en GitHub, sin conflictos de git.

GitHub Actions lee Chilepropiedades y tu computador lee Portal Inmobiliario y Yapo.
Si ambos guardan datos el mismo día, cada uno conserva lo que leyó el otro:
toma de GitHub los avisos de los portales que NO leyó y pone los suyos.

Uso (lo llaman actualizar_datos.bat y el workflow de GitHub):
    git fetch origin
    git show origin/main:data/estado.json   > remoto_estado.json   (o docs/data/listings.json)
    git show origin/main:docs/data/meta.json > remoto_meta.json
    python -m scraper.combine remoto_estado.json remoto_meta.json
Por defecto "mis portales" son los que esta corrida leyó bien (data/ultima_corrida.json):
si un portal falló, se conservan sus avisos de GitHub.
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from . import run
from .run import _read_json

log = logging.getLogger("scraper")


def combine(local: dict[str, dict], local_meta: dict, remote_rows: list[dict], remote_meta: dict,
            mine: set[str]) -> tuple[list[dict], dict]:
    rows = [d for d in local.values() if d.get("source") in mine]
    rows += [d for d in remote_rows if isinstance(d, dict) and d.get("key") and d.get("source") not in mine]
    sources = {k: v for k, v in (remote_meta.get("sources") or {}).items() if k not in mine}
    sources.update({k: v for k, v in (local_meta.get("sources") or {}).items() if k in mine})
    meta = {**remote_meta, **local_meta, "sources": sources}
    meta["updated_at"] = max(str(remote_meta.get("updated_at", "")), str(local_meta.get("updated_at", "")))
    return rows, meta


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("remote_state", type=Path)
    ap.add_argument("remote_meta", type=Path)
    ap.add_argument("--mine", nargs="*", help="portales leídos en esta corrida (por defecto, los que salieron bien)")
    ap.add_argument("--seccion", choices=list(run.SECCIONES), default="arriendos")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run.configurar(args.seccion)

    mine = args.mine if args.mine else _read_json(run.LAST_RUN, {}).get("sources_ok", [])
    if not mine:
        log.warning("Esta corrida no leyó ningún portal: se dejan los datos de GitHub tal cual")
    args.mine = mine
    remote_rows = _read_json(args.remote_state, [])
    remote_meta = _read_json(args.remote_meta, {})
    rows, meta = combine(run.load_previous(), _read_json(run.META, {}), remote_rows, remote_meta, set(args.mine))
    log.info("Combinado: %s avisos de %s + %s de GitHub", sum(1 for d in rows if d["source"] in args.mine),
             ", ".join(args.mine), sum(1 for d in rows if d["source"] not in args.mine))
    run.write_all(rows, meta)


if __name__ == "__main__":
    main()
