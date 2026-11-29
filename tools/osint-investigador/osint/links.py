"""Enlaces de revisión manual.

LinkedIn, X, Facebook, Instagram y TikTok prohíben en sus condiciones la
recolección automatizada. La app no los consulta: construye la búsqueda y el
analista la abre en su navegador, con su propia sesión y bajo esas condiciones.
"""

from __future__ import annotations

from urllib.parse import quote_plus as q


def _g(query: str) -> str:
    return f"https://www.google.com/search?q={q(query)}"


def build(s) -> list[dict]:
    n = s.name
    qn = f'"{n}"'
    groups: list[dict] = []

    social = [
        ("LinkedIn", f"https://www.linkedin.com/search/results/{'people' if s.kind == 'person' else 'companies'}/?keywords={q(n)}"),
        ("X / Twitter", f"https://x.com/search?q={q(qn)}&f=user"),
        ("Facebook", f"https://www.facebook.com/search/{'people' if s.kind == 'person' else 'pages'}/?q={q(n)}"),
        ("Instagram (vía buscador)", _g(f"site:instagram.com {qn}")),
        ("TikTok", f"https://www.tiktok.com/search/user?q={q(n)}"),
        ("YouTube", f"https://www.youtube.com/results?search_query={q(qn)}"),
        ("Threads (vía buscador)", _g(f"site:threads.net {qn}")),
    ]
    if s.username:
        u = s.username
        social[:0] = [
            (f"@{u} en X", f"https://x.com/{u}"),
            (f"@{u} en Instagram", f"https://www.instagram.com/{u}/"),
            (f"@{u} en GitHub", f"https://github.com/{u}"),
        ]
    groups.append({"group": "Redes sociales (revisión manual)", "links": social})

    web = [
        ("Coincidencia exacta", _g(qn)),
        ("Documentos PDF", _g(f"{qn} filetype:pdf")),
        ("Noticias", f"https://news.google.com/search?q={q(qn)}"),
        ("Menciones negativas", _g(f"{qn} (fraude OR demanda OR sanción OR investigación OR condena)")),
    ]
    if s.domain:
        web += [("Páginas del dominio", _g(f"site:{s.domain}")),
                ("Menciones externas del dominio", _g(f'"{s.domain}" -site:{s.domain}'))]
    groups.append({"group": "Buscadores", "links": web})

    if s.kind in ("company", "institution"):
        reg = [
            ("OpenCorporates (web)", f"https://opencorporates.com/companies?q={q(n)}"),
            ("GLEIF (web)", f"https://search.gleif.org/#/search/simpleSearch={q(n)}"),
            ("UK Companies House", f"https://find-and-update.company-information.service.gov.uk/search?q={q(n)}"),
            ("SEC EDGAR full-text", f"https://efts.sec.gov/LATEST/search-index?q={q(qn)}&forms=10-K"),
            ("Contratación UE (TED)", f"https://ted.europa.eu/es/search/result?FT={q(n)}"),
        ]
        c = s.country
        if c in ("", "ES"):
            reg += [("BORME (España)", _g(f"site:boe.es/borme {qn}")),
                    ("Contratación del Estado (España)", _g(f"site:contrataciondelestado.es {qn}"))]
        if c in ("", "MX"):
            reg += [("DOF (México)", _g(f"site:dof.gob.mx {qn}")),
                    ("Compranet (México)", _g(f"site:compranet.hacienda.gob.mx {qn}"))]
        if c in ("", "CO"):
            reg += [("RUES (Colombia)", "https://www.rues.org.co/"),
                    ("SECOP (Colombia)", _g(f"site:colombiacompra.gov.co {qn}"))]
        if c in ("", "AR"):
            reg += [("Boletín Oficial (Argentina)", _g(f"site:boletinoficial.gob.ar {qn}"))]
        if c in ("", "CL"):
            reg += [("Diario Oficial (Chile)", _g(f"site:diariooficial.interior.gob.cl {qn}"))]
        if c in ("", "PE"):
            reg += [("SUNAT consulta RUC (Perú)", "https://e-consultaruc.sunat.gob.pe/")]
        groups.append({"group": "Registros mercantiles y contratación pública", "links": reg})

    groups.append({"group": "Sanciones y listas de cumplimiento", "links": [
        ("OFAC Sanctions List Search", "https://sanctionssearch.ofac.treas.gov/"),
        ("Mapa de sanciones de la UE", "https://www.sanctionsmap.eu/"),
        ("Lista consolidada ONU", "https://main.un.org/securitycouncil/es/content/un-sc-consolidated-list"),
        ("OpenSanctions", f"https://www.opensanctions.org/search/?q={q(n)}"),
        ("ICIJ Offshore Leaks", f"https://offshoreleaks.icij.org/search?q={q(n)}"),
    ]})

    legal = [("CENDOJ jurisprudencia (España)", "https://www.poderjudicial.es/search/indexAN.jsp"),
             ("CourtListener (EE. UU.)", f"https://www.courtlistener.com/?q={q(qn)}")]
    if s.kind == "person":
        legal.append(("Patentes (Google Patents)", f"https://patents.google.com/?inventor={q(n)}"))
    else:
        legal.append(("Patentes (Google Patents)", f"https://patents.google.com/?assignee={q(n)}"))
        legal.append(("Marcas (WIPO Brand DB)", "https://branddb.wipo.int/es/quicksearch"))
    groups.append({"group": "Judicial y propiedad intelectual", "links": legal})

    return [{"group": g["group"], "links": [{"label": a, "url": b} for a, b in g["links"]]}
            for g in groups]
