# OSINT Investigador

Aplicación local para investigar **personas, empresas e instituciones** con información pública de la web y redes sociales, dentro de un marco lícito: finalidad declarada, minimización de datos y registro de auditoría.

Sin dependencias: solo Python 3.10+ (biblioteca estándar).

```bash
cd tools/osint-investigador
python3 server.py            # abre http://127.0.0.1:8765
python3 -m unittest discover -s tests   # pruebas (sin red)
```

## Qué consulta

| Capa | Fuentes automáticas (API oficial) | Aplica a |
|---|---|---|
| Identidad | Wikidata, Wikipedia | todos |
| Registros | GLEIF (LEI), OpenCorporates\*, SEC EDGAR\*, ROR | empresas / instituciones |
| Académico | OpenAlex, ORCID | personas / instituciones |
| Prensa | GDELT (12 meses), Hacker News | todos |
| Social con API abierta | Bluesky, Mastodon, GitHub | todos |
| Dominio | RDAP, crt.sh (certificados TLS), Internet Archive | empresas / instituciones |

\* Opcionales, se activan con variables de entorno:

| Variable | Para qué |
|---|---|
| `OPENCORPORATES_TOKEN` | API de OpenCorporates (registros mercantiles de 140+ jurisdicciones) |
| `SEC_USER_AGENT` | La SEC exige identificarse: `"MiEmpresa contacto@miempresa.com"` |
| `OPENALEX_MAILTO` | Acceso al "polite pool" de OpenAlex (más estable) |
| `MASTODON_INSTANCE` | Instancia para buscar cuentas (por defecto `mastodon.social`) |

**LinkedIn, X, Facebook, Instagram y TikTok no se consultan por máquina**: sus condiciones prohíben el scraping. La app genera los enlaces de búsqueda para que los revises tú en el navegador. Igual con registros nacionales (BORME, DOF, RUES, SUNAT…), listas de sanciones (OFAC, UE, ONU, OpenSanctions) y fuentes judiciales.

## Salvaguardas incorporadas

- Finalidad obligatoria de una lista cerrada (debida diligencia, KYC/AML, periodismo, académico, etc.) y casilla de aceptación.
- Rechazo de búsquedas por identificadores personales: teléfono, DNI/NIE, CURP, SSN, tarjeta, IP, correo.
- Rechazo de intenciones de vigilancia ("dónde vive", "rastrear", "ex pareja", menores…).
- Personas físicas: solo propiedades de rol público en Wikidata (ocupación, cargos, empleador, formación). Nunca familia, domicilio, religión, salud u orientación. Sin capa de dominio. Aviso RGPD art. 14.
- Todo hallazgo lleva fuente, URL y hora de consulta. Marcado manual de *verificado* / *descartado* que pasa al informe.
- Registro de auditoría en `data/audit.jsonl` (también las consultas rechazadas) y límite de 30 consultas / 10 min por IP.
- Escucha solo en `127.0.0.1` por defecto.

Exporta a Markdown, JSON o PDF (imprimir).

## Límites que conviene conocer

- Coincidir por nombre no es identificar: los homónimos son el error más común. Wikidata marca los candidatos alternativos.
- Las salvaguardas reducen el mal uso, no lo impiden. La responsabilidad legal (RGPD, LFPDPPP en México, Ley 1581 en Colombia, etc.) es de quien usa la herramienta.
- Las APIs públicas cambian de formato. Si una fuente aparece en rojo, el resto del expediente sigue funcionando.

## Estructura

```
server.py            servidor HTTP + auditoría + límite de consultas
osint/policy.py      validación de finalidad y bloqueos
osint/connectors.py  un conector por fuente
osint/links.py       enlaces de revisión manual
osint/engine.py      ejecución en paralelo y armado del expediente
static/              interfaz web
tests/               pruebas con respuestas simuladas
```
