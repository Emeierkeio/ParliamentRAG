"""Risposte scritte del Governo alle interrogazioni della Camera: la pagina dell'atto su documenti.camera.it
(tipoDoc=sicross) di ogni interrogazione a risposta scritta conclusa. Le interrogazioni concluse vengono dal database
(caricate da camera_aic); una pagina scaricata non si chiede più, salvo le ultime `ricontrolla_giorni`: la risposta
arriva in allegato B qualche giorno dopo la chiusura. Prima volta circa 2.400 pagine, `massimo_per_giro` a notte.
"""

from __future__ import annotations

import datetime as dt
import time

from ..carica.postgres import leggi_csv
from ..lago import Lago
from .camera_bollettino import _get

NOME = "camera_risposte"
PAGINA = ("https://documenti.camera.it/apps/commonServices/getDocumento.ashx?sezione=lavori&tipoDoc=sicross"
          "&idlegislatura={leg}&ramo=camera&stile=6&idDocumento={numero}")


def chiave(numero: str, leg: int) -> str:
    return f"leg{leg}-risp-{numero.replace('/', '-')}"


def scarica(ctx) -> dict:
    cfg = ctx.config["fonti"][NOME]
    leg, pausa = int(cfg["legislatura"]), float(cfg.get("pausa_secondi", 1.0))
    massimo, ricontrolla = int(cfg.get("massimo_per_giro", 800)), int(cfg.get("ricontrolla_giorni", 14))
    lago = Lago(ctx.cartella)
    noti = set(lago.chiavi(NOME))
    righe = leggi_csv(f"""SELECT number, coalesce(closed_date::text, '') FROM act WHERE chamber = 'camera' AND legislature = {leg}
                          AND kind = 'written_question' AND concluded ORDER BY closed_date DESC NULLS LAST, number""")
    recente = (dt.date.today() - dt.timedelta(days=ricontrolla)).isoformat()
    da_fare = [n for n, chiusa in righe if chiave(n, leg) not in noti or chiusa >= recente]
    fatte = nuove = 0
    for n in da_fare[:massimo]:
        url = PAGINA.format(leg=leg, numero=n)
        corpo = _get(url)
        time.sleep(pausa)
        fatte += 1
        if corpo:
            nuove += bool(lago.salva(NOME, chiave(n, leg), corpo, url, "htm").get("nuovo"))
    ctx.log(f"{NOME}: {len(righe)} interrogazioni concluse, {fatte} pagine lette, {nuove} nuove o cambiate, "
            f"{max(0, len(da_fare) - massimo)} rimandate")
    return {"concluse": len(righe), "lette": fatte, "nuove": nuove, "rimandate": max(0, len(da_fare) - massimo)}
