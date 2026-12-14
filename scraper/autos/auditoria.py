"""Auditoría de la clasificación de carrocería.

- write_report(): deja data/auditoria_carrocerias.csv con los avisos en conflicto o
  pendientes (para revisarlos y corregir el catálogo o los alias) y un resumen por
  portal y estado en data/auditoria_carrocerias.json.
- evaluate(): mide el clasificador contra un conjunto etiquetado a mano
  (precisión y recall por carrocería, matriz de confusión, cobertura automática y
  tasa de revisión). El conjunto de tests/carrocerias_etiquetadas.csv es un punto de
  partida con casos construidos; para medir de verdad hay que sumar una muestra de
  avisos reales revisada por una persona.

    python -m scraper.autos.auditoria              # resumen del estado actual
    python -m scraper.autos.auditoria evaluar ruta.csv
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from ..run import ROOT
from . import carrocerias

REPORT_CSV = ROOT / "data" / "auditoria_carrocerias.csv"
REPORT_JSON = ROOT / "data" / "auditoria_carrocerias.json"
LABELED = ROOT / "tests" / "carrocerias_etiquetadas.csv"


def write_report(items: list[dict]) -> dict:
    active = [d for d in items if d.get("active", True)]
    by_source: dict[str, Counter] = defaultdict(Counter)
    for d in active:
        by_source[d.get("source", "?")][d.get("body_status") or "sin_datos"] += 1
    review = [d for d in active if d.get("body_status") in ("conflicto", "pendiente")]
    REPORT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["estado", "portal", "marca", "modelo", "titulo", "carroceria_portal", "evidencia", "url"])
        for d in sorted(review, key=lambda d: (d.get("body_status"), d.get("brand") or "", d.get("model") or "")):
            w.writerow([d.get("body_status"), d.get("source"), d.get("brand"), d.get("model"), d.get("title"),
                        d.get("body_original"), " ; ".join(d.get("body_evidence") or []), d.get("url")])
    summary = {"por_portal": {k: dict(v) for k, v in by_source.items()},
               "total": dict(sum(by_source.values(), Counter())),
               "modelos_pendientes_frecuentes": Counter(
                   f"{d.get('brand')} {d.get('model')}" for d in review if d.get("body_status") == "pendiente"
               ).most_common(40)}
    REPORT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def evaluate(path: Path = LABELED) -> dict:
    """Mide el clasificador contra un CSV con columnas marca,modelo,titulo,carroceria_portal,esperado."""
    with open(path, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if not (r.get("marca") or "").startswith("#")]
    items = [{"brand": r["marca"] or None, "model": r["modelo"] or None, "title": r["titulo"],
              "body_original": r["carroceria_portal"] or None, "_esperado": r["esperado"] or "no identificada"}
             for r in rows]
    carrocerias.classify_all(items)
    confusion: dict[str, Counter] = defaultdict(Counter)
    for d in items:
        confusion[d["_esperado"]][d.get("body") or "no identificada"] += 1
    classes = sorted({c for c in confusion} | {p for c in confusion.values() for p in c})
    per_class = {}
    for c in classes:
        if c == "no identificada":
            continue
        tp = confusion[c][c]
        predicted = sum(confusion[e][c] for e in confusion)
        actual = sum(confusion[c].values())
        per_class[c] = {"precision": round(tp / predicted, 3) if predicted else None,
                        "recall": round(tp / actual, 3) if actual else None, "n": actual}
    auto = sum(1 for d in items if d.get("body"))
    return {
        "casos": len(items),
        "cobertura_automatica": round(auto / len(items), 3),
        "tasa_revision": round(sum(1 for d in items if d["body_status"] in ("pendiente", "conflicto")) / len(items), 3),
        "errores": [(d["title"], d["_esperado"], d.get("body") or "no identificada")
                    for d in items if d.get("body") and d["body"] != d["_esperado"]],
        "por_clase": per_class,
        "matriz_confusion": {e: dict(c) for e, c in confusion.items()},
    }


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if argv and argv[0] == "evaluar":
        print(json.dumps(evaluate(Path(argv[1]) if len(argv) > 1 else LABELED), ensure_ascii=False, indent=2))
        return
    state = ROOT / "data" / "autos_estado.json"
    items = json.loads(state.read_text(encoding="utf-8")) if state.exists() else []
    carrocerias.classify_all(items)
    print(json.dumps(write_report(items), ensure_ascii=False, indent=2))
    print("Detalle para revisar:", REPORT_CSV)


if __name__ == "__main__":
    main()
