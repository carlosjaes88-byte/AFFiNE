"""Depuración de vehículos de motor.

Alcance lícito: estado del VEHÍCULO (identificación por VIN, llamadas a
revisión, quejas, seguridad, inspección, robo, gravámenes, multas). Nunca la
identidad del propietario: ese dato está protegido (DPPA en EE. UU., RGPD en
la UE, leyes de datos personales en Latinoamérica) y solo se obtiene por los
cauces oficiales con interés legítimo acreditado.
"""

from __future__ import annotations

import os
import re
from urllib.parse import quote, quote_plus

from .connectors import Connector, finding
from .http import get_json, post_json

VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
PLATE_RE = re.compile(r"^[A-Z0-9]{2,10}$")

_TRANSLIT = {**{str(d): d for d in range(10)},
             **dict(zip("ABCDEFGH", range(1, 9))), **dict(zip("JKLMN", range(1, 6))),
             "P": 7, "R": 9, **dict(zip("STUVWXYZ", range(2, 10)))}
_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
_YEAR_CODES = "ABCDEFGHJKLMNPRSTVWXY123456789"  # 1980..2009, se repite en 2010..2039

REGIONS = [("ABCDEFGH", "África"), ("JKLMNPR", "Asia"), ("STUVWXYZ", "Europa"),
           ("12345", "Norteamérica"), ("67", "Oceanía"), ("89", "Sudamérica")]

# Prefijos de país (ISO 3779). Solo los más habituales; el resto cae en región.
COUNTRIES = [
    ("1", "Estados Unidos"), ("4", "Estados Unidos"), ("5", "Estados Unidos"),
    ("2", "Canadá"), ("3", "México"), ("J", "Japón"), ("KL", "Corea del Sur"),
    ("KM", "Corea del Sur"), ("KN", "Corea del Sur"), ("L", "China"),
    ("MA", "India"), ("MB", "India"), ("MC", "India"), ("MD", "India"), ("ME", "India"),
    ("SA", "Reino Unido"), ("SB", "Reino Unido"), ("SC", "Reino Unido"),
    ("VF", "Francia"), ("VR", "Francia"), ("VS", "España"), ("VT", "España"),
    ("VU", "España"), ("VV", "España"), ("VW", "España"), ("W", "Alemania"),
    ("YS", "Suecia"), ("YV", "Suecia"), ("Z", "Italia"), ("TM", "República Checa"),
    ("8A", "Argentina"), ("8B", "Argentina"), ("8C", "Argentina"), ("8D", "Argentina"),
    ("8E", "Argentina"), ("9A", "Brasil"), ("9B", "Brasil"), ("9C", "Brasil"),
    ("9D", "Brasil"), ("9E", "Brasil"), ("93", "Brasil"), ("94", "Brasil"),
    ("9F", "Colombia"), ("9G", "Colombia"),
]

MAKERS = {
    "1HG": "Honda (EE. UU.)", "JHM": "Honda (Japón)", "1FA": "Ford", "1FT": "Ford (camionetas)",
    "1FM": "Ford (SUV)", "3FA": "Ford (México)", "1G1": "Chevrolet", "1GC": "Chevrolet (camionetas)",
    "3G1": "Chevrolet (México)", "2T1": "Toyota (Canadá)", "4T1": "Toyota (EE. UU.)",
    "JTD": "Toyota (Japón)", "JTE": "Toyota (Japón)", "3VW": "Volkswagen (México)",
    "WVW": "Volkswagen", "WVG": "Volkswagen (SUV)", "9BW": "Volkswagen (Brasil)",
    "WBA": "BMW", "WBS": "BMW M", "WDD": "Mercedes-Benz", "WDB": "Mercedes-Benz",
    "WAU": "Audi", "WP0": "Porsche", "VSS": "SEAT", "VF1": "Renault", "VF3": "Peugeot",
    "VF7": "Citroën", "ZFA": "Fiat", "ZAR": "Alfa Romeo", "KMH": "Hyundai", "KNA": "Kia",
    "JN1": "Nissan", "3N1": "Nissan (México)", "JM1": "Mazda", "JF1": "Subaru",
    "5YJ": "Tesla", "7SA": "Tesla", "SAL": "Land Rover", "SAJ": "Jaguar", "YV1": "Volvo",
    "TMB": "Škoda", "LVS": "Ford (China)", "MA1": "Mahindra", "MAL": "Hyundai (India)",
}


def check_digit(vin: str) -> str:
    total = sum(_TRANSLIT[c] * w for c, w in zip(vin, _WEIGHTS))
    r = total % 11
    return "X" if r == 10 else str(r)


def decode_local(vin: str) -> dict:
    """Decodificación offline: región, país, fabricante, año, dígito de control."""
    region = next((name for chars, name in REGIONS if vin[0] in chars), "Desconocida")
    country = next((name for p, name in sorted(COUNTRIES, key=lambda x: -len(x[0]))
                    if vin.startswith(p)), "")
    maker = MAKERS.get(vin[:3], "")
    y = vin[9]
    years = []
    if y in _YEAR_CODES:
        base = _YEAR_CODES.index(y)
        years = [1980 + base, 2010 + base]
        if vin[0] in "12345":  # Norteamérica: posición 7 letra -> 2010 o posterior
            years = [years[1]] if vin[6].isalpha() else [years[0]]
    expected = check_digit(vin)
    na = vin[0] in "12345"
    return {
        "wmi": vin[:3], "vds": vin[3:9], "vis": vin[9:], "region": region, "country": country,
        "maker": maker, "model_years": years, "plant_code": vin[10], "serial": vin[11:],
        "check_digit_ok": vin[8] == expected, "check_digit_expected": expected,
        "check_digit_required": na,
    }


# ---------------------------------------------------------------- conectores

def vin_local(s):
    if not s.vin:
        return []
    d = decode_local(s.vin)
    if d["check_digit_ok"]:
        cd = "Correcto"
    elif d["check_digit_required"]:
        cd = f"INCORRECTO (debería ser {d['check_digit_expected']}): posible VIN alterado o mal copiado"
    else:
        cd = f"No coincide ({d['check_digit_expected']}); fuera de Norteamérica no es obligatorio"
    return [finding(
        f"Estructura del VIN {s.vin}", f"https://vpic.nhtsa.dot.gov/decoder/Decoder?VIN={s.vin}",
        "Decodificación local según ISO 3779 (no consulta ninguna base de datos)",
        {"Fabricante (WMI)": f"{d['wmi']} · {d['maker']}" if d["maker"] else d["wmi"],
         "Región de fabricación": d["region"], "País de fabricación": d["country"],
         "Año modelo probable": " o ".join(map(str, d["model_years"])),
         "Dígito de control": cd, "Código de planta": d["plant_code"], "Número de serie": d["serial"]},
        kind="vehiculo",
    )]


def _vpic(vin: str) -> dict:
    data = get_json(f"https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}",
                    {"format": "json"})
    return (data.get("Results") or [{}])[0]


def nhtsa_decode(s):
    if not s.vin:
        return []
    r = _vpic(s.vin)
    if not r.get("Make"):
        return []
    err = r.get("ErrorText", "")
    return [finding(
        f"{r.get('ModelYear', '')} {r.get('Make', '')} {r.get('Model', '')}".strip(),
        f"https://vpic.nhtsa.dot.gov/decoder/Decoder?VIN={s.vin}",
        "Decodificación oficial NHTSA vPIC" + ("" if err.startswith("0") else f" · Aviso: {err}"),
        {"Fabricante": r.get("Manufacturer"), "Carrocería": r.get("BodyClass"),
         "Tipo": r.get("VehicleType"), "Versión": r.get("Trim"),
         "Motor": " ".join(x for x in [f"{r.get('DisplacementL')} L" if r.get("DisplacementL") else "",
                                       f"{r.get('EngineCylinders')} cil." if r.get("EngineCylinders") else ""] if x),
         "Combustible": r.get("FuelTypePrimary"), "Tracción": r.get("DriveType"),
         "Planta": ", ".join(x for x in [r.get("PlantCity"), r.get("PlantCountry")] if x)},
        kind="vehiculo",
    )]


def _dmy(d: str | None) -> str | None:
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", d or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else (d or "")[:10] or None


def nhtsa_safety(s):
    """Llamadas a revisión, quejas y calificación de seguridad del modelo."""
    if not s.vin:
        return []
    r = _vpic(s.vin)
    make, model, year = r.get("Make"), r.get("Model"), r.get("ModelYear")
    if not (make and model and year):
        return []
    q = {"make": make, "model": model, "modelYear": year}
    out = []
    rec = get_json("https://api.nhtsa.gov/recalls/recallsByVehicle", q)
    for it in rec.get("results", [])[:15]:
        out.append(finding(
            f"Llamada a revisión {it.get('NHTSACampaignNumber', '')}: {it.get('Component', '')}",
            f"https://www.nhtsa.gov/recalls?nhtsaId={it.get('NHTSACampaignNumber', '')}",
            it.get("Summary", ""),
            {"Consecuencia": it.get("Consequence"), "Solución": it.get("Remedy")},
            date=_dmy(it.get("ReportReceivedDate")), kind="recall",
        ))
    comp = get_json("https://api.nhtsa.gov/complaints/complaintsByVehicle", q)
    items = comp.get("results", [])
    if items:
        by_comp: dict[str, int] = {}
        for c in items:
            for part in str(c.get("components", "")).split(","):
                if part.strip():
                    by_comp[part.strip()] = by_comp.get(part.strip(), 0) + 1
        top = sorted(by_comp.items(), key=lambda x: -x[1])[:5]
        out.append(finding(
            f"{len(items)} quejas de usuarios para {year} {make} {model}",
            f"https://www.nhtsa.gov/vehicle/{year}/{quote(make)}/{quote(model)}",
            "Quejas registradas en NHTSA para el modelo (no para esta unidad concreta)",
            {"Con choque": sum(1 for c in items if c.get("crash")),
             "Con incendio": sum(1 for c in items if c.get("fire")),
             "Componentes más citados": "; ".join(f"{k} ({v})" for k, v in top)},
            kind="recall",
        ))
    sr = get_json(f"https://api.nhtsa.gov/SafetyRatings/modelyear/{year}/make/{quote(make)}/model/{quote(model)}")
    for v in (sr.get("Results") or [])[:2]:
        det = get_json(f"https://api.nhtsa.gov/SafetyRatings/VehicleId/{v.get('VehicleId')}")
        d = (det.get("Results") or [{}])[0]
        out.append(finding(
            f"Seguridad NCAP: {v.get('VehicleDescription', '')}",
            f"https://www.nhtsa.gov/vehicle/{year}/{quote(make)}/{quote(model)}",
            "Calificación de choque NHTSA (estrellas, 1 a 5)",
            {"Global": d.get("OverallRating"), "Frontal": d.get("OverallFrontCrashRating"),
             "Lateral": d.get("OverallSideCrashRating"), "Vuelco": d.get("RolloverRating"),
             "Llamadas a revisión": d.get("RecallsCount"), "Quejas": d.get("ComplaintsCount")},
            kind="recall",
        ))
    return out


def dvla(s):
    """Reino Unido: datos del vehículo por matrícula (sin datos del titular)."""
    data = post_json("https://driver-vehicle-licensing.api.gov.uk/vehicle-enquiry/v1/vehicles",
                     {"registrationNumber": s.plate},
                     headers={"x-api-key": os.environ.get("DVLA_API_KEY", "")})
    return [finding(
        f"{data.get('registrationNumber', s.plate)} · {data.get('make', '')} {data.get('colour', '')}".strip(),
        "https://vehicleenquiry.service.gov.uk/",
        "DVLA Vehicle Enquiry Service (Reino Unido)",
        {"Año de fabricación": data.get("yearOfManufacture"), "Combustible": data.get("fuelType"),
         "Cilindrada (cc)": data.get("engineCapacity"), "CO2 g/km": data.get("co2Emissions"),
         "Impuesto": f"{data.get('taxStatus', '')} {data.get('taxDueDate', '')}".strip(),
         "ITV (MOT)": f"{data.get('motStatus', '')} {data.get('motExpiryDate', '')}".strip(),
         "Marcado para exportación": data.get("markedForExport"),
         "Último V5C": data.get("dateOfLastV5CIssued")},
        kind="vehiculo",
    )]


VEHICLE_CONNECTORS = [
    Connector("vin_local", "Estructura VIN (ISO 3779)", ("vehicle",), "vehiculo", vin_local,
              needs="vin", homepage="https://www.iso.org/standard/52200.html"),
    Connector("nhtsa_vpic", "NHTSA vPIC · decodificador", ("vehicle",), "vehiculo", nhtsa_decode,
              needs="vin", homepage="https://vpic.nhtsa.dot.gov"),
    Connector("nhtsa_safety", "NHTSA · revisiones, quejas, NCAP", ("vehicle",), "vehiculo",
              nhtsa_safety, needs="vin", homepage="https://www.nhtsa.gov/recalls", timeout=25),
    Connector("dvla", "DVLA (Reino Unido)", ("vehicle",), "vehiculo", dvla,
              needs="plate:GB+env:DVLA_API_KEY", homepage="https://vehicleenquiry.service.gov.uk"),
]


# ---------------------------------------------------------------- enlaces manuales

def links(s) -> list[dict]:
    vin, plate, c = s.vin, s.plate, s.country
    key = vin or plate
    g = lambda q: f"https://www.google.com/search?q={quote_plus(q)}"
    groups = []

    hist = []
    if vin:
        hist += [
            ("NHTSA: revisiones pendientes de esta unidad", f"https://www.nhtsa.gov/recalls?vin={vin}"),
            ("NICB VINCheck: robo y pérdida total (EE. UU.)", "https://www.nicb.org/vincheck"),
            ("NMVTIS: proveedores autorizados de historial", "https://vehiclehistory.bja.ojp.gov/"),
            ("Decodificador vPIC (detalle completo)", f"https://vpic.nhtsa.dot.gov/decoder/Decoder?VIN={vin}"),
        ]
    hist += [
        ("VIN o placa en subastas de siniestrados", g(f'"{key}" (copart OR iaai OR salvage OR siniestrado)')),
        ("VIN o placa en anuncios de venta", g(f'"{key}" (venta OR vendo OR "for sale" OR mercadolibre)')),
        ("Coincidencia exacta en la web", g(f'"{key}"')),
        ("Fotos indexadas", f"https://www.google.com/search?tbm=isch&q={quote_plus(chr(34) + key + chr(34))}"),
    ]
    groups.append({"group": "Historial, robo y siniestros", "links": hist})

    nat = []
    if c in ("", "MX"):
        nat += [("REPUVE consulta ciudadana: robo (México)", "https://www.repuve.gob.mx/"),
                ("Verificación vehicular / adeudos (CDMX)", "https://www.finanzas.cdmx.gob.mx/")]
    if c in ("", "ES"):
        nat += [("DGT: informe de vehículo (España)", "https://sede.dgt.gob.es/es/vehiculos/informacion-de-vehiculos/informe-de-vehiculo/"),
                ("DGT: distintivo ambiental", "https://sede.dgt.gob.es/es/vehiculos/distintivo-ambiental/"),
                ("OFESAUTO / FIVA: seguro obligatorio (España)", "https://www.ofesauto.es/")]
    if c in ("", "CO"):
        nat += [("RUNT consulta ciudadana (Colombia)", "https://www.runt.gov.co/consultaCiudadana/#/consultaVehiculo"),
                ("SIMIT: multas de tránsito (Colombia)", "https://www.fcm.org.co/simit/#/home-public")]
    if c in ("", "AR"):
        nat += [("DNRPA: consulta de dominio (Argentina)", "https://www.dnrpa.gov.ar/portal_dnrpa/")]
    if c in ("", "CL"):
        nat += [("Autoseguro: encargo por robo (Chile)", "https://www.autoseguro.gob.cl/"),
                ("Registro Civil: anotaciones vigentes (Chile)", "https://www.registrocivil.cl/")]
    if c in ("", "PE"):
        nat += [("SUNARP consulta vehicular (Perú)", "https://consultavehicular.sunarp.gob.pe/"),
                ("SAT Lima: papeletas (Perú)", "https://www.sat.gob.pe/")]
    if c in ("", "US"):
        nat += [("NICB VINCheck (EE. UU.)", "https://www.nicb.org/vincheck")]
    if c in ("", "GB"):
        nat += [("DVLA vehicle enquiry (Reino Unido)", "https://vehicleenquiry.service.gov.uk/"),
                ("Historial MOT (Reino Unido)", "https://www.check-mot.service.gov.uk/")]
    if nat:
        groups.append({"group": "Registros oficiales del país", "links": nat})

    groups.append({"group": "Fuera de alcance (solo autoridades o interés legítimo)", "links": [
        ("Interpol SMV: vehículos robados (solo policía)", "https://www.interpol.int/Crimes/Vehicle-crime"),
    ]})
    return [{"group": x["group"], "links": [{"label": a, "url": b} for a, b in x["links"]]}
            for x in groups]
