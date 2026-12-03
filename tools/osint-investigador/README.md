# OSINT Investigador

Aplicación local para investigar **personas, empresas, instituciones y vehículos de motor** con información pública de la web y redes sociales, dentro de un marco lícito: finalidad declarada, minimización de datos y registro de auditoría.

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

| Vehículos (por VIN) | Decodificación local ISO 3779 con dígito de control, NHTSA vPIC, llamadas a revisión, quejas y estrellas NCAP | vehículos |
| Vehículos (por placa) | DVLA\* (Reino Unido) | vehículos con placa GB |

\* Opcionales, se activan con variables de entorno:

| Variable | Para qué |
|---|---|
| `OPENCORPORATES_TOKEN` | API de OpenCorporates (registros mercantiles de 140+ jurisdicciones) |
| `SEC_USER_AGENT` | La SEC exige identificarse: `"MiEmpresa contacto@miempresa.com"` |
| `OPENALEX_MAILTO` | Acceso al "polite pool" de OpenAlex (más estable) |
| `DVLA_API_KEY` | Consulta de vehículos por matrícula en Reino Unido (impuesto, MOT, datos técnicos; nunca el titular). Se solicita gratis a la DVLA |
| `MASTODON_INSTANCE` | Instancia para buscar cuentas (por defecto `mastodon.social`) |

**LinkedIn, X, Facebook, Instagram y TikTok no se consultan por máquina**: sus condiciones prohíben el scraping. La app genera los enlaces de búsqueda para que los revises tú en el navegador. Igual con registros nacionales (BORME, DOF, RUES, SUNAT…), listas de sanciones (OFAC, UE, ONU, OpenSanctions) y fuentes judiciales.

## Depuración de vehículos

Se investiga el **vehículo**, nunca a su propietario:

- **VIN**: estructura (fabricante, país y año de fabricación), dígito de control (un VIN norteamericano con dígito incorrecto apunta a manipulación o error de copia), ficha técnica oficial, llamadas a revisión, quejas de usuarios y calificación de seguridad del modelo.
- **Enlaces oficiales por país**: REPUVE (México), DGT (España), RUNT y SIMIT (Colombia), DNRPA (Argentina), Autoseguro y Registro Civil (Chile), SUNARP y SAT (Perú), NICB y NMVTIS (EE. UU.), DVLA y MOT (Reino Unido). Varios exigen captcha o pago y por eso se abren a mano.
- **Rastros en la web**: el VIN o la placa en subastas de siniestrados, anuncios de venta e imágenes.
- **Bloqueado**: buscar el titular o conductor ("quién es el dueño", "a nombre de quién"). Ese dato solo lo entrega el registro oficial a quien acredite interés legítimo, o una autoridad. Interpol SMV solo es accesible para la policía.
- Las revisiones y quejas de NHTSA son del modelo vendido en EE. UU., no de la unidad concreta. Para la unidad, usa el enlace de NHTSA por VIN y los registros del país.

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
osint/vehicle.py     decodificador VIN, conectores y enlaces de vehículos
osint/engine.py      ejecución en paralelo y armado del expediente
static/              interfaz web
tests/               pruebas con respuestas simuladas
```
