"""Orquesta los conectores en paralelo y arma el expediente."""

from __future__ import annotations

import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, wait

from . import links, policy
from .connectors import CONNECTORS, Subject, _now
from .http import FetchError

MAX_WORKERS = 8


def _skip_reason(c, s: Subject) -> str | None:
    if c.needs == "domain" and not s.domain:
        return "Indica un dominio para activar esta fuente"
    if c.needs.startswith("env:") and not os.environ.get(c.needs[4:]):
        return f"Requiere la variable {c.needs[4:]} (ver README)"
    return None


def catalog() -> list[dict]:
    return [{"id": c.id, "label": c.label, "kinds": list(c.kinds), "category": c.category,
             "needs": c.needs, "homepage": c.homepage,
             "enabled": not (c.needs.startswith("env:") and not os.environ.get(c.needs[4:]))}
            for c in CONNECTORS]


def investigate(payload: dict, only: list[str] | None = None) -> dict:
    p = policy.validate(payload)
    s = Subject(kind=p["kind"], name=p["name"], domain=p["domain"],
                username=p["username"], country=p["country"])
    started = time.time()
    sources, results = [], {}
    todo = []
    for c in CONNECTORS:
        if s.kind not in c.kinds or (only and c.id not in only):
            continue
        reason = _skip_reason(c, s)
        if reason:
            sources.append({"id": c.id, "label": c.label, "category": c.category,
                            "status": "omitida", "detail": reason, "count": 0})
        else:
            todo.append(c)

    pool = ThreadPoolExecutor(max_workers=MAX_WORKERS)
    try:
        futures = {pool.submit(c.run, s): c for c in todo}
        done, pending = wait(futures, timeout=max(c.timeout for c in todo) + 4 if todo else 0)
        for fut, c in futures.items():
            entry = {"id": c.id, "label": c.label, "category": c.category, "homepage": c.homepage}
            if fut in pending:
                fut.cancel()
                entry.update(status="error", detail="Tiempo de espera agotado", count=0)
            else:
                try:
                    items = fut.result()
                    results[c.id] = items
                    entry.update(status="ok" if items else "vacía", count=len(items),
                                 detail="" if items else "Sin coincidencias")
                except FetchError as e:
                    entry.update(status="error", detail=str(e), count=0)
                except Exception as e:  # un fallo de formato no debe tumbar el expediente
                    entry.update(status="error", detail=f"Respuesta inesperada ({type(e).__name__})",
                                 count=0)
            sources.append(entry)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    order = [c.id for c in CONNECTORS]
    sources.sort(key=lambda x: order.index(x["id"]))
    findings = []
    for cid in order:
        for f in results.get(cid, []):
            f["source"] = cid
            findings.append(f)

    return {
        "id": uuid.uuid4().hex[:12],
        "subject": {"kind": s.kind, "name": s.name, "domain": s.domain,
                    "username": s.username, "country": s.country},
        "purpose": {"code": p["purpose"], "label": policy.PURPOSES[p["purpose"]], "notes": p["notes"]},
        "generated_at": _now(),
        "elapsed_s": round(time.time() - started, 2),
        "sources": sources,
        "findings": findings,
        "manual_links": links.build(s),
        "notice": policy.PERSON_NOTICE if s.kind == "person" else "",
        "disclaimer": ("Resultados automáticos de fuentes abiertas. Las coincidencias por nombre "
                       "pueden ser homónimos: verifica cada dato en su fuente antes de usarlo."),
    }
