"""Conectores a fuentes públicas.

Cada conector recibe un `Subject` y devuelve una lista de hallazgos (dict).
Solo se usan APIs oficiales y abiertas. Las redes sociales que prohíben la
recolección automatizada NO se consultan por máquina: se generan enlaces
para revisión manual (ver links.py).
"""

from __future__ import annotations

import html
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .http import get_json

TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class Subject:
    kind: str  # person | company | institution
    name: str
    domain: str = ""
    username: str = ""
    country: str = ""
    lang: str = "es"
    vin: str = ""
    plate: str = ""


@dataclass
class Connector:
    id: str
    label: str
    kinds: tuple[str, ...]
    category: str  # identidad | registro | academico | prensa | social | tecnico
    run: callable
    needs: str = ""  # domain | username | env:VAR
    homepage: str = ""
    notes: str = ""
    timeout: float = 12.0
    extra: dict = field(default_factory=dict)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(text: str | None, limit: int = 320) -> str:
    if not text:
        return ""
    t = html.unescape(TAG_RE.sub("", str(text))).strip()
    t = re.sub(r"\s+", " ", t)
    return t if len(t) <= limit else t[: limit - 1] + "…"


def finding(title, url, summary="", facts=None, date=None, kind="perfil"):
    return {
        "title": _clean(title, 160),
        "url": url,
        "summary": _clean(summary),
        "facts": {k: v for k, v in (facts or {}).items() if v not in (None, "", [], {})},
        "date": date,
        "type": kind,
        "retrieved_at": _now(),
    }


# ---------------------------------------------------------------- identidad

def wikipedia(s: Subject):
    out = []
    for lang in dict.fromkeys([s.lang, "en"]):
        data = get_json(
            f"https://{lang}.wikipedia.org/w/api.php",
            {"action": "query", "list": "search", "srsearch": s.name,
             "format": "json", "srlimit": 4, "utf8": 1},
        )
        for r in data.get("query", {}).get("search", []):
            out.append(finding(
                f"{r['title']} ({lang})",
                f"https://{lang}.wikipedia.org/?curid={r['pageid']}",
                r.get("snippet"),
                kind="enciclopedia",
            ))
    return out


# Propiedades de Wikidata permitidas por tipo. Para personas solo datos de
# rol público (ocupación, cargos, empleadores); nada de familia, domicilio,
# religión, salud u orientación (categorías especiales del RGPD art. 9).
WD_PROPS = {
    "person": {"P106": "Ocupación", "P39": "Cargo", "P108": "Empleador",
               "P69": "Formación", "P856": "Web oficial", "P102": "Partido"},
    "company": {"P31": "Tipo", "P17": "País", "P159": "Sede", "P571": "Fundación",
                "P112": "Fundador", "P169": "Director ejecutivo", "P452": "Sector",
                "P749": "Matriz", "P355": "Filiales", "P856": "Web oficial",
                "P414": "Bolsa", "P1128": "Empleados"},
    "institution": {"P31": "Tipo", "P17": "País", "P131": "Ubicación",
                    "P571": "Fundación", "P488": "Presidencia/Dirección",
                    "P749": "Organización matriz", "P856": "Web oficial",
                    "P1128": "Empleados"},
}


def _wd_value(snak):
    dv = snak.get("datavalue", {})
    v = dv.get("value")
    t = dv.get("type")
    if t == "wikibase-entityid":
        return ("Q", v.get("id"))
    if t == "time":
        return ("T", v.get("time", "").lstrip("+")[:10].replace("-00", ""))
    if t == "quantity":
        return ("S", v.get("amount", "").lstrip("+"))
    if t in ("string", "monolingualtext"):
        return ("S", v if isinstance(v, str) else v.get("text"))
    return None


def wikidata(s: Subject):
    api = "https://www.wikidata.org/w/api.php"
    found = get_json(api, {"action": "wbsearchentities", "search": s.name,
                           "language": s.lang, "uselang": s.lang, "format": "json",
                           "limit": 5, "type": "item"})
    hits = found.get("search", [])
    if not hits:
        return []
    out = []
    top = hits[0]["id"]
    ent = get_json(api, {"action": "wbgetentities", "ids": top, "props": "claims",
                         "format": "json"})["entities"][top]
    props = WD_PROPS[s.kind]
    raw: dict[str, list] = {}
    qids = set()
    for pid in props:
        for c in ent.get("claims", {}).get(pid, [])[:6]:
            val = _wd_value(c.get("mainsnak", {}))
            if val:
                raw.setdefault(pid, []).append(val)
                if val[0] == "Q":
                    qids.add(val[1])
    labels = {}
    if qids:
        lab = get_json(api, {"action": "wbgetentities", "ids": "|".join(sorted(qids)[:50]),
                             "props": "labels", "languages": f"{s.lang}|en", "format": "json"})
        for qid, e in lab.get("entities", {}).items():
            l = e.get("labels", {})
            labels[qid] = (l.get(s.lang) or l.get("en") or {}).get("value", qid)
    facts = {}
    for pid, vals in raw.items():
        facts[props[pid]] = ", ".join(labels.get(v, v) if t == "Q" else str(v) for t, v in vals)
    out.append(finding(
        hits[0].get("label", s.name),
        f"https://www.wikidata.org/wiki/{top}",
        hits[0].get("description", ""),
        facts, kind="entidad",
    ))
    for h in hits[1:]:
        out.append(finding(h.get("label", ""), f"https://www.wikidata.org/wiki/{h['id']}",
                           f"Posible homónimo: {h.get('description', 'sin descripción')}",
                           kind="homonimo"))
    return out


# ---------------------------------------------------------------- registros

def gleif(s: Subject):
    data = get_json("https://api.gleif.org/api/v1/lei-records",
                    {"filter[fulltext]": s.name, "page[size]": 6},
                    headers={"Accept": "application/vnd.api+json"})
    out = []
    for r in data.get("data", []):
        a = r.get("attributes", {})
        e = a.get("entity", {})
        addr = e.get("legalAddress", {}) or {}
        reg = a.get("registration", {}) or {}
        out.append(finding(
            (e.get("legalName") or {}).get("name", ""),
            f"https://search.gleif.org/#/record/{a.get('lei')}",
            "Registro LEI (identificador de entidad jurídica)",
            {"LEI": a.get("lei"), "Jurisdicción": e.get("jurisdiction"),
             "Estado entidad": e.get("status"), "Estado registro": reg.get("status"),
             "Domicilio legal": ", ".join(x for x in [*(addr.get("addressLines") or []),
                                                      addr.get("city"), addr.get("country")] if x),
             "Alta LEI": (reg.get("initialRegistrationDate") or "")[:10]},
            kind="registro",
        ))
    return out


def opencorporates(s: Subject):
    token = os.environ.get("OPENCORPORATES_TOKEN", "")
    params = {"q": s.name, "per_page": 8, "api_token": token}
    if s.country:
        params["country_code"] = s.country.lower()
    data = get_json("https://api.opencorporates.com/v0.4/companies/search", params)
    out = []
    for item in data.get("results", {}).get("companies", []):
        c = item.get("company", {})
        out.append(finding(
            c.get("name", ""), c.get("opencorporates_url", ""),
            "Registro mercantil (vía OpenCorporates)",
            {"Número": c.get("company_number"), "Jurisdicción": c.get("jurisdiction_code"),
             "Constitución": c.get("incorporation_date"), "Estado": c.get("current_status"),
             "Tipo": c.get("company_type")},
            kind="registro",
        ))
    return out


def sec_edgar(s: Subject):
    ua = os.environ.get("SEC_USER_AGENT", "")
    data = get_json("https://www.sec.gov/files/company_tickers.json",
                    headers={"User-Agent": ua}, timeout=20)
    q = s.name.lower()
    out = []
    for row in data.values():
        if q in row.get("title", "").lower():
            cik = str(row["cik_str"]).zfill(10)
            out.append(finding(
                row["title"],
                f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}",
                "Emisor registrado en la SEC (EE. UU.): informes 10-K, 10-Q, 8-K",
                {"CIK": cik, "Ticker": row.get("ticker")}, kind="registro",
            ))
            if len(out) >= 6:
                break
    return out


# ---------------------------------------------------------------- académico

def openalex(s: Subject):
    entity = "authors" if s.kind == "person" else "institutions"
    params = {"search": s.name, "per-page": 5}
    if os.environ.get("OPENALEX_MAILTO"):
        params["mailto"] = os.environ["OPENALEX_MAILTO"]
    data = get_json(f"https://api.openalex.org/{entity}", params)
    out = []
    for r in data.get("results", []):
        page = r.get("id", "")
        if entity == "authors":
            insts = ", ".join(i.get("display_name", "") for i in (r.get("last_known_institutions") or [])[:3])
            facts = {"Publicaciones": r.get("works_count"), "Citas": r.get("cited_by_count"),
                     "Afiliación reciente": insts, "ORCID": r.get("orcid")}
        else:
            facts = {"Tipo": r.get("type"), "País": r.get("country_code"),
                     "Web": r.get("homepage_url"), "Publicaciones": r.get("works_count"),
                     "ROR": r.get("ror")}
        out.append(finding(r.get("display_name", ""), page, "Producción científica (OpenAlex)",
                           facts, kind="academico"))
    return out


def ror(s: Subject):
    data = get_json("https://api.ror.org/v2/organizations", {"query": s.name})
    out = []
    for it in data.get("items", [])[:6]:
        names = it.get("names", [])
        display = next((n["value"] for n in names if "ror_display" in n.get("types", [])),
                       names[0]["value"] if names else "")
        loc = (it.get("locations") or [{}])[0].get("geonames_details", {})
        web = next((l["value"] for l in it.get("links", []) if l.get("type") == "website"), "")
        out.append(finding(
            display, it.get("id", ""), "Registro de organizaciones de investigación (ROR)",
            {"Tipo": ", ".join(it.get("types", [])), "Estado": it.get("status"),
             "Ciudad": loc.get("name"), "País": loc.get("country_name"),
             "Fundación": it.get("established"), "Web": web},
            kind="registro",
        ))
    return out


def orcid(s: Subject):
    data = get_json("https://pub.orcid.org/v3.0/expanded-search/",
                    {"q": s.name, "rows": 6})
    out = []
    for r in data.get("expanded-result") or []:
        oid = r.get("orcid-id")
        out.append(finding(
            f"{r.get('given-names', '')} {r.get('family-names', '')}".strip(),
            f"https://orcid.org/{oid}", "Identificador de investigador (ORCID)",
            {"ORCID": oid, "Instituciones": ", ".join((r.get("institution-name") or [])[:3])},
            kind="academico",
        ))
    return out


# ---------------------------------------------------------------- prensa

def gdelt(s: Subject):
    q = f'"{s.name}"' if " " in s.name else s.name
    data = get_json("https://api.gdeltproject.org/api/v2/doc/doc",
                    {"query": q, "mode": "artlist", "format": "json",
                     "maxrecords": 20, "sort": "datedesc", "timespan": "12m"}, timeout=20)
    out = []
    for a in data.get("articles", []):
        d = a.get("seendate", "")
        date = f"{d[0:4]}-{d[4:6]}-{d[6:8]}" if len(d) >= 8 else None
        out.append(finding(a.get("title", ""), a.get("url", ""), a.get("domain", ""),
                           {"Idioma": a.get("language"), "País del medio": a.get("sourcecountry")},
                           date=date, kind="noticia"))
    return out


def hackernews(s: Subject):
    data = get_json("https://hn.algolia.com/api/v1/search",
                    {"query": s.name, "tags": "story", "hitsPerPage": 6})
    out = []
    for h in data.get("hits", []):
        out.append(finding(
            h.get("title", ""),
            h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
            f"Hacker News · {h.get('points', 0)} puntos",
            date=(h.get("created_at") or "")[:10] or None, kind="mencion",
        ))
    return out


# ---------------------------------------------------------------- social (APIs públicas)

def bluesky(s: Subject):
    data = get_json("https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors",
                    {"q": s.username or s.name, "limit": 6})
    out = []
    for a in data.get("actors", []):
        out.append(finding(
            a.get("displayName") or a.get("handle", ""),
            f"https://bsky.app/profile/{a.get('handle')}",
            a.get("description", ""), {"Usuario": "@" + a.get("handle", "")},
            kind="perfil",
        ))
    return out


def github(s: Subject):
    out = []
    if s.username:
        u = get_json(f"https://api.github.com/users/{s.username}")
        facts = {"Nombre": u.get("name"), "Organización": u.get("company"),
                 "Web": u.get("blog"), "Repos públicos": u.get("public_repos"),
                 "Alta": (u.get("created_at") or "")[:10]}
        if u.get("type") == "Organization":
            facts["Ubicación declarada"] = u.get("location")
        out.append(finding(u.get("login", ""), u.get("html_url", ""), u.get("bio") or "",
                           facts, kind="perfil"))
        return out
    q = s.name if s.kind == "person" else f"{s.name} type:org"
    data = get_json("https://api.github.com/search/users", {"q": q, "per_page": 5})
    for it in data.get("items", []):
        out.append(finding(it.get("login", ""), it.get("html_url", ""),
                           "Cuenta de GitHub (coincidencia por nombre, verificar)",
                           {"Tipo": it.get("type")}, kind="perfil"))
    return out


def mastodon(s: Subject):
    # Búsqueda pública de cuentas en una instancia (por defecto mastodon.social).
    inst = os.environ.get("MASTODON_INSTANCE", "mastodon.social")
    data = get_json(f"https://{inst}/api/v2/search",
                    {"q": s.username or s.name, "type": "accounts", "limit": 5})
    out = []
    for a in data.get("accounts", []):
        out.append(finding(a.get("display_name") or a.get("acct", ""), a.get("url", ""),
                           a.get("note", ""), {"Cuenta": "@" + a.get("acct", ""),
                                               "Seguidores": a.get("followers_count")},
                           kind="perfil"))
    return out


# ---------------------------------------------------------------- técnico (dominio)

def rdap(s: Subject):
    d = get_json(f"https://rdap.org/domain/{s.domain}")
    events = {e.get("eventAction"): (e.get("eventDate") or "")[:10] for e in d.get("events", [])}
    registrar = ""
    for ent in d.get("entities", []):
        if "registrar" in ent.get("roles", []):
            for item in (ent.get("vcardArray") or [None, []])[1]:
                if item and item[0] == "fn":
                    registrar = item[3]
    return [finding(
        d.get("ldhName", s.domain).lower(), f"https://rdap.org/domain/{s.domain}",
        "Registro del dominio (RDAP, sucesor de WHOIS)",
        {"Registrador": registrar, "Registrado": events.get("registration"),
         "Expira": events.get("expiration"), "Última modificación": events.get("last changed"),
         "Estado": ", ".join(d.get("status", [])),
         "DNS": ", ".join(n.get("ldhName", "").lower() for n in d.get("nameservers", []))},
        kind="tecnico",
    )]


def crtsh(s: Subject):
    rows = get_json("https://crt.sh/", {"q": f"%.{s.domain}", "output": "json"}, timeout=25)
    subs, first = set(), None
    for r in rows:
        for n in str(r.get("name_value", "")).split("\n"):
            n = n.strip().lower().lstrip("*.")
            if n.endswith(s.domain):
                subs.add(n)
        nb = (r.get("not_before") or "")[:10]
        if nb and (first is None or nb < first):
            first = nb
    if not subs:
        return []
    listed = sorted(subs)
    return [finding(
        f"{len(listed)} subdominios en certificados TLS", f"https://crt.sh/?q=%25.{s.domain}",
        ", ".join(listed[:40]) + (" …" if len(listed) > 40 else ""),
        {"Primer certificado": first, "Certificados": len(rows)}, kind="tecnico",
    )]


def wayback(s: Subject):
    first = get_json("https://web.archive.org/cdx/search/cdx",
                     {"url": s.domain, "limit": 1, "output": "json", "fl": "timestamp"})
    last = get_json("https://archive.org/wayback/available", {"url": s.domain})
    snap = last.get("archived_snapshots", {}).get("closest", {})
    ts_first = first[1][0] if isinstance(first, list) and len(first) > 1 else ""
    fmt = lambda t: f"{t[0:4]}-{t[4:6]}-{t[6:8]}" if len(t) >= 8 else None
    if not ts_first and not snap:
        return []
    return [finding(
        f"Historial web de {s.domain}", f"https://web.archive.org/web/*/{s.domain}",
        "Capturas archivadas por Internet Archive",
        {"Primera captura": fmt(ts_first), "Última captura": fmt(snap.get("timestamp", "")),
         "Ver última": snap.get("url")}, kind="tecnico",
    )]


ALL = "person", "company", "institution"
ORG = "company", "institution"

CONNECTORS: list[Connector] = [
    Connector("wikidata", "Wikidata", ALL, "identidad", wikidata, homepage="https://www.wikidata.org"),
    Connector("wikipedia", "Wikipedia", ALL, "identidad", wikipedia, homepage="https://www.wikipedia.org"),
    Connector("gleif", "GLEIF · LEI", ("company",), "registro", gleif, homepage="https://www.gleif.org"),
    Connector("opencorporates", "OpenCorporates", ("company",), "registro", opencorporates,
              needs="env:OPENCORPORATES_TOKEN", homepage="https://opencorporates.com"),
    Connector("sec", "SEC EDGAR", ("company",), "registro", sec_edgar,
              needs="env:SEC_USER_AGENT", homepage="https://www.sec.gov/edgar"),
    Connector("ror", "ROR", ("institution",), "registro", ror, homepage="https://ror.org"),
    Connector("openalex", "OpenAlex", ("person", "institution"), "academico", openalex,
              homepage="https://openalex.org"),
    Connector("orcid", "ORCID", ("person",), "academico", orcid, homepage="https://orcid.org"),
    Connector("gdelt", "GDELT · prensa", ALL, "prensa", gdelt, homepage="https://www.gdeltproject.org",
              timeout=22),
    Connector("hackernews", "Hacker News", ALL, "prensa", hackernews, homepage="https://news.ycombinator.com"),
    Connector("bluesky", "Bluesky", ALL, "social", bluesky, homepage="https://bsky.app"),
    Connector("mastodon", "Mastodon", ALL, "social", mastodon, homepage="https://joinmastodon.org"),
    Connector("github", "GitHub", ALL, "social", github, homepage="https://github.com"),
    Connector("rdap", "RDAP · dominio", ORG, "tecnico", rdap, needs="domain", homepage="https://rdap.org"),
    Connector("crtsh", "crt.sh · certificados", ORG, "tecnico", crtsh, needs="domain",
              homepage="https://crt.sh", timeout=26),
    Connector("wayback", "Internet Archive", ORG, "tecnico", wayback, needs="domain",
              homepage="https://web.archive.org"),
]
