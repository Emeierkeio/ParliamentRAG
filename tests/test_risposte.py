"""Risposte scritte del Governo alle interrogazioni: pagina della Camera (4-08128, 11/11/2026) e fascicolo 161 del
Senato (testo estratto dal PDF, 26/11/2026)."""

import unittest
from pathlib import Path

from pipeline.carica.postgres import script_risposte
from pipeline.controlli.uscite import _regole_risposte
from pipeline.trasforma.risposte import risposte_camera, risposte_senato_testo, trasforma_camera

QUI = Path(__file__).parent / "fixtures"
CAMERA = (QUI / "camera_risposta_4-08128.htm").read_text(encoding="utf-8")
SENATO = (QUI / "senato_risposte_161.txt").read_text(encoding="utf-8")


class TestCamera(unittest.TestCase):
    def test_risposta_con_data_seduta_e_ministro(self):
        (r,) = risposte_camera(CAMERA, "4-08128", 19, "u")
        self.assertEqual((r["act"], r["date"], r["sitting_number"], r["quotable"]), ("it:camera:19:aic:4-08128", "2026-11-11", 743, True))
        self.assertEqual(r["responder"], "Carlo Nordio, Ministro della giustizia")
        self.assertEqual(r["responder_person"], "http://dati.camera.it/ocd/persona.rdf/p308798")
        self.assertTrue(r["text"].startswith("Con riferimento all'atto di sindacato ispettivo"))
        self.assertNotIn("Il Ministro della giustizia", r["text"])          # la firma non resta nel testo
        self.assertNotIn("(4-08128)", r["text"])                            # né il testo dell'interrogazione

    def test_pagina_senza_risposta(self):
        r = trasforma_camera(b"<html><div class='testo'>(4-00100)</div></html>", {"chiave": "leg19-risp-4-00100", "impronta": "x"})
        self.assertEqual(r["nodi"], [])
        self.assertEqual(r["ambito"]["kind"], "risposte")


class TestSenato(unittest.TestCase):
    def setUp(self):
        self.r = {x["number"]: x for x in risposte_senato_testo(SENATO, 19, "161", "p")}

    def test_tutte_le_risposte_del_fascicolo(self):
        self.assertEqual(sorted(self.r), ["4-02000", "4-03130", "4-03152", "4-03336", "4-03359", "4-03469"])

    def test_chi_risponde_e_quando(self):
        r = self.r["4-03130"]
        self.assertEqual((r["responder"], r["date"], r["quotable"]), ("CROSETTO, ministro della difesa", "2026-11-26", False))
        self.assertTrue(r["text"].startswith("In merito a quanto evidenziato"))
        self.assertTrue(r["text"].endswith("al militare interessato."))
        self.assertNotIn("Senato della Repubblica", r["text"])              # le testate di pagina sono tolte

    def test_controlli_e_caricamento(self):
        nodi = [{"label": "Answer", **x} for x in self.r.values()]
        self.assertEqual(_regole_risposte(nodi), [])
        from pipeline.controlli.uscite import _regole as controlla_righe
        self.assertEqual(controlla_righe([{"tipo": "ambito", "kind": "risposte", "chamber": "senato", "source_key": "k"}]
                                         + [{"tipo": "nodo", **n} for n in nodi]), [])            # più risposte: uri diversi
        sql = script_risposte([{"tipo": "ambito", "kind": "risposte", "source_key": "leg19-fascicolo-161"}] + [{"tipo": "nodo", **n} for n in nodi])
        self.assertIn("source_key = 'leg19-fascicolo-161'", sql)
        self.assertIn("it:senato:19:aic:4-03130", sql)


class TestFineDati(unittest.TestCase):
    def test_una_riga_fine_dati_nel_testo_non_chiude_il_copy(self):
        from pipeline.carica.postgres import _csv
        out = _csv([["a\n\\.\nDROP TABLE act;", "\\.x", None]])
        self.assertNotIn("\n\\.\n", out)
        self.assertIn("\\ .", out)
        self.assertIn("\\.x", out)                                          # solo la riga intera cambia


if __name__ == "__main__":
    unittest.main()
