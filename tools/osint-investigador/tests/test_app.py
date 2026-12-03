"""Pruebas sin red: las respuestas de las APIs se simulan con su formato real."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from osint import connectors, engine, policy, vehicle  # noqa: E402
from osint.http import FetchError, build_url  # noqa: E402

FIXTURES = {
    "wikipedia.org": {"query": {"search": [{"title": "Inditex", "pageid": 123,
                                            "snippet": "<span>Inditex</span> es un grupo textil"}]}},
    "wbsearchentities": {"search": [{"id": "Q14986", "label": "Inditex", "description": "empresa española"},
                                    {"id": "Q999", "label": "Inditex Trent", "description": "joint venture"}]},
    "wbgetentities:claims": {"entities": {"Q14986": {"claims": {
        "P17": [{"mainsnak": {"datavalue": {"type": "wikibase-entityid", "value": {"id": "Q29"}}}}],
        "P571": [{"mainsnak": {"datavalue": {"type": "time", "value": {"time": "+1985-06-12T00:00:00Z"}}}}],
        "P856": [{"mainsnak": {"datavalue": {"type": "string", "value": "https://www.inditex.com"}}}],
        "P26": [{"mainsnak": {"datavalue": {"type": "string", "value": "NO DEBE APARECER"}}}],
    }}}},
    "wbgetentities:labels": {"entities": {"Q29": {"labels": {"es": {"value": "España"}}}}},
    "gleif.org": {"data": [{"attributes": {"lei": "5493000GDQ3L2W9DR167", "entity": {
        "legalName": {"name": "INDUSTRIA DE DISEÑO TEXTIL SA"}, "jurisdiction": "ES", "status": "ACTIVE",
        "legalAddress": {"addressLines": ["Avenida de la Diputación"], "city": "Arteixo", "country": "ES"}},
        "registration": {"status": "ISSUED", "initialRegistrationDate": "2013-01-08T00:00:00Z"}}}]},
    "gdeltproject": {"articles": [{"url": "https://example.org/n1", "title": "Resultados trimestrales",
                                   "seendate": "20261105T081500Z", "domain": "example.org", "language": "Spanish"}]},
    "hn.algolia": {"hits": []},
    "bsky.app": {"actors": [{"handle": "inditex.bsky.social", "displayName": "Inditex"}]},
    "mastodon.social": {"accounts": []},
    "api.github.com": {"items": [{"login": "inditex", "html_url": "https://github.com/inditex", "type": "Organization"}]},
    "rdap.org": {"ldhName": "INDITEX.COM", "status": ["active"],
                 "events": [{"eventAction": "registration", "eventDate": "1997-03-10T05:00:00Z"}],
                 "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "MarkMonitor Inc."]]]}],
                 "nameservers": [{"ldhName": "NS1.EXAMPLE.NET"}]},
    "crt.sh": [{"name_value": "www.inditex.com\n*.static.inditex.com", "not_before": "2015-01-01T00:00:00"}],
    "cdx/search": [["timestamp"], ["19970605120000"]],
    "DecodeVinValues": {"Results": [{"Make": "HONDA", "Model": "Accord", "ModelYear": "2003",
                                      "Manufacturer": "AMERICAN HONDA MOTOR CO., INC.", "BodyClass": "Coupe",
                                      "DisplacementL": "3.0", "EngineCylinders": "6", "PlantCountry": "UNITED STATES (USA)",
                                      "ErrorCode": "0", "ErrorText": "0 - VIN decoded clean."}]},
    "recallsByVehicle": {"Count": 1, "results": [{"NHTSACampaignNumber": "03V123000", "Component": "AIR BAGS",
                                                  "Summary": "Inflator may rupture", "Consequence": "Injury",
                                                  "Remedy": "Replace inflator", "ReportReceivedDate": "17/01/2003"}]},
    "complaintsByVehicle": {"count": 2, "results": [{"components": "ENGINE, AIR BAGS", "crash": True, "fire": False},
                                                    {"components": "ENGINE", "crash": False, "fire": False}]},
    "SafetyRatings/VehicleId": {"Results": [{"OverallRating": "4", "OverallFrontCrashRating": "5",
                                             "RecallsCount": 1, "ComplaintsCount": 2}]},
    "SafetyRatings/modelyear": {"Results": [{"VehicleId": 7001, "VehicleDescription": "2003 Honda Accord 2 DR"}]},
    "wayback/available": {"archived_snapshots": {"closest": {"timestamp": "20261101000000", "url": "http://web.archive.org/x"}}},
}


def fake_get_json(url, params=None, headers=None, timeout=12, cache=True):
    full = build_url(url, params)
    if "wbgetentities" in full:
        return FIXTURES["wbgetentities:labels" if "labels" in full else "wbgetentities:claims"]
    for key, val in FIXTURES.items():
        if key in full:
            return val
    raise FetchError("sin fixture")


BASE = {"kind": "company", "name": "Inditex", "purpose": "due_diligence", "ack": True}


class PolicyTests(unittest.TestCase):
    def ok(self, **kw):
        return policy.validate({**BASE, **kw})

    def rejects(self, **kw):
        with self.assertRaises(policy.PolicyError):
            self.ok(**kw)

    def test_requires_purpose_and_ack(self):
        self.rejects(purpose="")
        self.rejects(ack=False)
        self.rejects(purpose="curiosidad")

    def test_blocks_personal_identifiers(self):
        self.rejects(name="+34 600 123 456")
        self.rejects(name="12345678Z")
        self.rejects(kind="person", name="ABCD800101HDFRRN09")
        self.rejects(name="persona@correo.com")
        self.rejects(name="192.168.1.10")

    def test_blocks_surveillance_intent(self):
        self.rejects(kind="person", name="Ana Pérez", purpose="periodismo", notes="saber dónde vive")
        self.rejects(kind="person", name="Ana Pérez", purpose="seguridad")

    def test_normalizes_and_strips_person_domain(self):
        self.assertEqual(self.ok(domain="https://www.Inditex.com/es")["domain"], "inditex.com")
        p = self.ok(kind="person", name="Ana Pérez", purpose="periodismo", domain="x.com")
        self.assertEqual(p["domain"], "")

    def test_accepts_accented_names(self):
        self.assertEqual(self.ok(name="Fundación Telefónica")["name"], "Fundación Telefónica")


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(connectors, "get_json", side_effect=fake_get_json)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_wikidata_resolves_labels_and_filters_props(self):
        s = connectors.Subject("company", "Inditex")
        res = connectors.wikidata(s)
        facts = res[0]["facts"]
        self.assertEqual(facts["País"], "España")
        self.assertEqual(facts["Fundación"], "1985-06-12")
        self.assertNotIn("NO DEBE APARECER", str(res))
        self.assertEqual(res[1]["type"], "homonimo")

    def test_person_profile_excludes_family_props(self):
        for banned in ("P26", "P40", "P22", "P25", "P551", "P140", "P91"):
            self.assertNotIn(banned, connectors.WD_PROPS["person"])

    def test_gleif_and_domain_layer(self):
        s = connectors.Subject("company", "Inditex", domain="inditex.com")
        g = connectors.gleif(s)[0]
        self.assertEqual(g["facts"]["LEI"], "5493000GDQ3L2W9DR167")
        r = connectors.rdap(s)[0]["facts"]
        self.assertEqual(r["Registrador"], "MarkMonitor Inc.")
        self.assertEqual(r["Registrado"], "1997-03-10")
        c = connectors.crtsh(s)[0]
        self.assertIn("static.inditex.com", c["summary"])
        w = connectors.wayback(s)[0]["facts"]
        self.assertEqual(w["Primera captura"], "1997-06-05")

    def test_wikipedia_strips_html(self):
        res = connectors.wikipedia(connectors.Subject("company", "Inditex"))
        self.assertNotIn("<span>", res[0]["summary"])


VIN = "1HGCM82633A004352"
VEH = {"kind": "vehicle", "vin": VIN, "purpose": "compra_vehiculo", "ack": True}


class VehicleTests(unittest.TestCase):
    def test_local_decode(self):
        d = vehicle.decode_local(VIN)
        self.assertTrue(d["check_digit_ok"])
        self.assertEqual(d["model_years"], [2003])
        self.assertEqual(d["country"], "Estados Unidos")
        self.assertIn("Honda", d["maker"])
        self.assertEqual(vehicle.decode_local("VSSZZZ6JZ9R123456")["country"], "España")

    def test_altered_vin_flagged(self):
        bad = VIN[:8] + "5" + VIN[9:]
        self.assertFalse(vehicle.decode_local(bad)["check_digit_ok"])
        f = vehicle.vin_local(connectors.Subject("vehicle", bad, vin=bad))[0]
        self.assertIn("INCORRECTO", f["facts"]["Dígito de control"])

    def test_policy(self):
        p = policy.validate({**VEH, "vin": "1hgcm8263 3a004352", "plate": "abc-123"})
        self.assertEqual((p["vin"], p["plate"], p["name"]), (VIN, "ABC123", VIN))
        for bad in ({"vin": "1HGCM82633A00435I"}, {"vin": "", "plate": ""}, {"purpose": "seleccion"},
                    {"notes": "quiero saber quién es el dueño"}, {"notes": "a nombre de quién está"},
                    {"ack": False}):
            with self.assertRaises(policy.PolicyError, msg=bad):
                policy.validate({**VEH, **bad})
        with self.assertRaises(policy.PolicyError):
            policy.validate({**BASE, "purpose": "compra_vehiculo"})

    def test_vehicle_report(self):
        with mock.patch.object(vehicle, "get_json", side_effect=fake_get_json), \
             mock.patch.dict(os.environ, {}, clear=True):
            rep = engine.investigate({**VEH, "country": "US"})
        st = {s["id"]: s["status"] for s in rep["sources"]}
        self.assertEqual(st, {"vin_local": "ok", "nhtsa_vpic": "ok", "nhtsa_safety": "ok", "dvla": "omitida"})
        recalls = [f for f in rep["findings"] if f["type"] == "recall"]
        self.assertEqual(recalls[0]["date"], "2003-01-17")
        self.assertTrue(any("2 quejas" in f["title"] for f in recalls))
        self.assertTrue(any(f["facts"].get("Global") == "4" for f in recalls))
        self.assertIn("propietario", rep["notice"])
        self.assertIn("Historial, robo y siniestros", [g["group"] for g in rep["manual_links"]])

    def test_plate_only_skips_vin_sources(self):
        rep = engine.investigate({**VEH, "vin": "", "plate": "AB12CDE", "country": "GB"})
        st = {s["id"]: s["status"] for s in rep["sources"]}
        self.assertTrue(all(v == "omitida" for v in st.values()))


class EngineTests(unittest.TestCase):
    def test_full_report_with_failures_and_skips(self):
        env = {k: v for k, v in os.environ.items() if k not in ("OPENCORPORATES_TOKEN", "SEC_USER_AGENT")}
        with mock.patch.object(connectors, "get_json", side_effect=fake_get_json), \
             mock.patch.dict(os.environ, env, clear=True):
            rep = engine.investigate({**BASE, "domain": "inditex.com", "country": "ES"})
        st = {s["id"]: s["status"] for s in rep["sources"]}
        self.assertEqual(st["opencorporates"], "omitida")
        self.assertEqual(st["sec"], "omitida")
        self.assertEqual(st["gleif"], "ok")
        self.assertEqual(st["hackernews"], "vacía")
        self.assertNotIn("orcid", st)  # solo aplica a personas
        self.assertTrue(all("retrieved_at" in f and f["source"] for f in rep["findings"]))
        groups = [g["group"] for g in rep["manual_links"]]
        self.assertIn("Sanciones y listas de cumplimiento", groups)
        self.assertEqual(rep["notice"], "")

    def test_person_report_has_notice_and_no_domain_sources(self):
        with mock.patch.object(connectors, "get_json", side_effect=fake_get_json):
            rep = engine.investigate({"kind": "person", "name": "Ana Pérez",
                                      "purpose": "periodismo", "ack": True})
        ids = {s["id"] for s in rep["sources"]}
        self.assertFalse(ids & {"rdap", "crtsh", "wayback", "gleif"})
        self.assertIn("RGPD", rep["notice"])


if __name__ == "__main__":
    unittest.main()
