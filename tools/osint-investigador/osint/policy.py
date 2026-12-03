"""Reglas de uso lícito.

La app aplica minimización de datos (RGPD art. 5.1.c) y exige una finalidad
legítima declarada antes de cada búsqueda. No sustituye asesoría legal.
"""

from __future__ import annotations

import re

PURPOSES = {
    "due_diligence": "Debida diligencia comercial o de proveedores",
    "kyc": "Cumplimiento normativo (KYC / AML / sanciones)",
    "periodismo": "Periodismo o investigación de interés público",
    "academico": "Investigación académica",
    "reputacion": "Reputación propia o de mi organización",
    "seleccion": "Selección de personal con consentimiento del candidato",
    "seguridad": "Evaluación de exposición de activos propios",
    "contraparte": "Verificación de una contraparte antes de contratar",
    "compra_vehiculo": "Verificación de un vehículo antes de comprarlo",
    "flota": "Gestión o auditoría de flota propia",
    "siniestro": "Peritaje o gestión de un siniestro (aseguradora, taller, perito)",
}

VEHICLE_ONLY = {"compra_vehiculo", "flota", "siniestro"}
VEHICLE_ALLOWED = VEHICLE_ONLY | {"due_diligence", "kyc", "periodismo", "contraparte"}

# Identificadores que convierten la búsqueda en perfilado de un particular.
SENSITIVE_ID_PATTERNS = [
    (re.compile(r"\+?\d[\d\s().-]{7,}\d"), "un número de teléfono"),
    (re.compile(r"\b\d{8}[A-HJ-NP-TV-Z]\b", re.I), "un DNI"),
    (re.compile(r"\b[XYZ]\d{7}[A-Z]\b", re.I), "un NIE"),
    (re.compile(r"\b[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z\d]\d\b", re.I), "una CURP"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "un número de seguridad social"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "un número de tarjeta"),
    (re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"), "una dirección IP"),
]

BLOCKED_INTENT = re.compile(
    r"d[oó]nde vive|direcci[oó]n (de su )?casa|domicilio particular|ubicaci[oó]n actual|"
    r"rastrear|seguir a|localizar a|contrase[ñn]a|password|hijos? de|novi[oa] de|"
    r"menor de edad|ex pareja|expareja|"
    r"(qui[eé]n es el|nombre del|datos del|identificar al) (due[ñn]o|propietario|titular|conductor)|"
    r"a nombre de qui[eé]n",
    re.I,
)

NAME_RE = re.compile(r"^[\w\s.,'&()\-/ÁÉÍÓÚÜÑáéíóúüñ]{2,120}$", re.U)
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,39}$")
VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
PLATE_RE = re.compile(r"^[A-Z0-9]{2,10}$")


class PolicyError(ValueError):
    pass


def normalize_domain(value: str) -> str:
    v = value.strip().lower()
    v = re.sub(r"^https?://", "", v).split("/")[0].removeprefix("www.")
    return v


def validate(payload: dict) -> dict:
    kind = payload.get("kind")
    if kind not in ("person", "company", "institution", "vehicle"):
        raise PolicyError("Elige el tipo de sujeto: persona, empresa, institución o vehículo.")
    if kind == "vehicle":
        return validate_vehicle(payload)
    if payload.get("purpose") in VEHICLE_ONLY:
        raise PolicyError("Esa finalidad solo aplica a vehículos.")

    name = str(payload.get("name", "")).strip()
    purpose = payload.get("purpose")
    notes = str(payload.get("notes", "")).strip()[:500]
    domain = normalize_domain(str(payload.get("domain", "")))
    username = str(payload.get("username", "")).strip().lstrip("@")
    country = str(payload.get("country", "")).strip().upper()[:2]

    if purpose not in PURPOSES:
        raise PolicyError("Declara una finalidad legítima antes de investigar.")
    if not payload.get("ack"):
        raise PolicyError("Debes aceptar las condiciones de uso lícito.")
    if not name:
        raise PolicyError("Escribe un nombre a investigar.")

    for pattern, label in SENSITIVE_ID_PATTERNS:
        if pattern.search(name) or pattern.search(notes):
            raise PolicyError(
                f"La consulta parece contener {label}. Esta herramienta no busca por "
                "identificadores personales: usa el nombre público de la persona u organización."
            )
    if "@" in name:
        raise PolicyError("No se admiten búsquedas por correo electrónico. Usa el nombre.")
    if not NAME_RE.match(name):
        raise PolicyError("El nombre contiene caracteres no válidos.")
    if BLOCKED_INTENT.search(name) or BLOCKED_INTENT.search(notes):
        raise PolicyError(
            "La finalidad descrita apunta a localizar o vigilar a una persona. "
            "Eso no es una investigación lícita en fuentes abiertas y la app no lo admite."
        )
    if domain and not DOMAIN_RE.match(domain):
        raise PolicyError("El dominio no es válido (ejemplo: empresa.com).")
    if username and not USER_RE.match(username):
        raise PolicyError("El usuario solo admite letras, números, punto, guion y guion bajo.")
    if kind == "person" and purpose == "seguridad":
        raise PolicyError("La evaluación de exposición aplica a activos propios, no a personas.")
    if kind == "person" and domain:
        domain = ""  # la capa técnica de dominio solo aplica a organizaciones

    return {"kind": kind, "name": name, "purpose": purpose, "notes": notes,
            "domain": domain, "username": username, "country": country}


def validate_vehicle(payload: dict) -> dict:
    purpose = payload.get("purpose")
    notes = str(payload.get("notes", "")).strip()[:500]
    vin = re.sub(r"[\s-]", "", str(payload.get("vin", ""))).upper()
    plate = re.sub(r"[\s-]", "", str(payload.get("plate", ""))).upper()
    country = str(payload.get("country", "")).strip().upper()[:2]
    if country == "UK":
        country = "GB"

    if purpose not in VEHICLE_ALLOWED:
        raise PolicyError("Declara una finalidad válida para vehículos (compra, flota, siniestro, "
                          "debida diligencia, cumplimiento, periodismo o contraparte).")
    if not payload.get("ack"):
        raise PolicyError("Debes aceptar las condiciones de uso lícito.")
    if not vin and not plate:
        raise PolicyError("Indica el VIN (número de bastidor / NIV) o la placa del vehículo.")
    if vin and not VIN_RE.match(vin):
        raise PolicyError("El VIN debe tener 17 caracteres, sin las letras I, O ni Q.")
    if plate and not PLATE_RE.match(plate):
        raise PolicyError("La placa solo admite letras y números (2 a 10 caracteres).")
    if BLOCKED_INTENT.search(notes):
        raise PolicyError(
            "Esta herramienta verifica el estado del vehículo, no identifica ni localiza a su "
            "propietario o conductor. Ese dato solo lo entrega el registro oficial a quien "
            "acredite interés legítimo, o una autoridad."
        )
    for pattern, label in SENSITIVE_ID_PATTERNS[:6]:
        if pattern.search(notes):
            raise PolicyError(f"El contexto parece contener {label}. No incluyas datos personales.")
    return {"kind": "vehicle", "name": vin or plate, "purpose": purpose, "notes": notes,
            "domain": "", "username": "", "country": country, "vin": vin, "plate": plate}


VEHICLE_NOTICE = (
    "Depuración del vehículo, no de su propietario. Los datos del titular están protegidos "
    "y solo se obtienen del registro oficial con interés legítimo acreditado (p. ej. compraventa "
    "con su consentimiento) o por orden de autoridad. Las llamadas a revisión, quejas y "
    "calificaciones de NHTSA se refieren al modelo vendido en EE. UU., no a esta unidad."
)


PERSON_NOTICE = (
    "Persona física: solo se recogen datos de su faceta pública o profesional. "
    "Si vas a tratar estos datos (guardarlos, usarlos para decidir), el RGPD art. 14 "
    "te obliga a informar al interesado en un plazo máximo de un mes, salvo excepción "
    "legal (p. ej. periodismo). No uses los resultados para decisiones automatizadas."
)
