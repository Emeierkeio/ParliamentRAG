"""Fascicoli delle risposte scritte alle interrogazioni del Senato: l'elenco cronologico per anno e i PDF, da senato.it
(dietro il WAF, con il browser). Un fascicolo raccoglie le risposte arrivate in una settimana: circa 160 nella XIX.
Un anno chiuso non cambia più; un PDF scaricato non si chiede più.
"""

from __future__ import annotations

import datetime as dt
import re

from ..lago import Lago
from . import senato_browser

NOME = "senato_risposte"
ELENCO = ("https://www.senato.it/leggi-e-documenti/interrogazioni-mozioni-sindacato-ispettivo/"
          "fascicoli-delle-risposte-scritte-alle-interrogazioni-elenco-cronologico")


def elenco(pagina: bytes) -> dict[str, str]:
    """Numero del fascicolo -> indirizzo del PDF."""
    t = pagina.decode("utf-8", errors="replace")
    return {m.group(2): f"https://www.senato.it/service/PDF/PDFServer/DF/{m.group(1)}.pdf"
            for m in re.finditer(r'href="(?:https?:)?//www\.senato\.it/service/PDF/PDFServer/DF/(\d+)\.pdf"[^>]*>.*?N\.\s*(\d+)\s*</a>', t, re.S)}


def scarica(ctx) -> dict:
    cfg = ctx.config["fonti"][NOME]
    leg, primo_anno = int(cfg["legislatura"]), int(cfg.get("primo_anno", 2022))
    massimo_file = int(cfg.get("massimo_file_per_giro", 40))
    lago, anno = Lago(ctx.cartella), dt.date.today().year
    noti = set(lago.chiavi(NOME))
    fascicoli: dict[str, str] = {}
    elenchi = file_ = 0
    try:
        with senato_browser.Sessione(pausa=float(cfg.get("pausa_secondi", 10)), massimo=int(cfg.get("massimo_richieste", 50)), ctx=ctx) as s:
            for a in range(anno, primo_anno - 1, -1):
                k = f"leg{leg}-elenco-{a}"
                if a != anno and k in noti:
                    corpo = lago.leggi(lago.ultimo(NOME, k)["file"])          # un anno chiuso non cambia più
                else:
                    url = ELENCO + ("" if a == anno else f"?year={a}")
                    try:
                        corpo = s.scarica(url)
                    except senato_browser.NonTrovato:
                        continue
                    lago.salva(NOME, k, corpo, url, "htm")
                    elenchi += 1
                fascicoli.update(elenco(corpo))
            for n, url in sorted(fascicoli.items(), key=lambda x: int(x[0]), reverse=True):
                if f"leg{leg}-fascicolo-{n}" in noti or file_ >= massimo_file:
                    continue
                try:
                    pdf = s.scarica(url)
                except senato_browser.NonTrovato:
                    continue
                if pdf[:4] == b"%PDF":
                    lago.salva(NOME, f"leg{leg}-fascicolo-{n}", pdf, url, "pdf")
                    file_ += 1
    except senato_browser.Bloccato as e:
        ctx.log(f"{NOME}: senato.it non risponde dopo {elenchi} elenchi e {file_} fascicoli, si riprende al giro dopo ({str(e)[:120]})")
    if not fascicoli and not noti:
        raise RuntimeError("nessun fascicolo nell'elenco: la pagina ha cambiato forma")
    mancano = sum(1 for n in fascicoli if f"leg{leg}-fascicolo-{n}" not in set(lago.chiavi(NOME)))
    ctx.log(f"{NOME}: {elenchi} elenchi letti, {len(fascicoli)} fascicoli, {file_} scaricati, {mancano} da scaricare")
    return {"elenchi": elenchi, "fascicoli": len(fascicoli), "scaricati": file_, "da_scaricare": mancano}
