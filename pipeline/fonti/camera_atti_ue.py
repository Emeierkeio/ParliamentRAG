"""Atti dell'Unione europea all'esame della Camera, da europa.camera.it («Atti e documenti dell'UE all'esame»): per ogni
atto la fase dell'iter, le commissioni a cui è assegnato (competenza, parere, sussidiarietà) e le date dell'esame.

L'elenco ha tutte le legislature (circa 8.200 voci), dieci per pagina, dal più recente per anno e numero; scorre quando
arrivano atti nuovi, quindi nel lago si salva una voce per atto (`leg19-ue-COM_2026_502`), non le pagine. Si tengono
solo gli atti dal 2022 assegnati a una commissione: gli altri (documenti di lavoro, atti non esaminati) la Camera li
riceve e basta. Primo caricamento: `pagine_primo_giro` pagine a notte, riprendendo dal punto raggiunto; poi ogni notte
le prime `pagine_nuove` e una finestra di `pagine_ricontrollo` che ruota sul resto (la fase dell'esame cambia).
"""

from __future__ import annotations

import html
import json
import re
import time

from ..lago import Lago
from .camera_bollettino import _get

NOME = "camera_atti_ue"
ELENCO = "https://europa.camera.it/attivita-parlamentare/atti-documenti-ue-esame?page={p}"
SCHEDA = "https://europa.camera.it/attivita-parlamentare/atti-documenti-ue-esame/scheda?atto={id}"
PRIMO_ANNO = 2022


def _testo(t: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", t)).split())


def voci(pagina: str) -> list[dict]:
    out = []
    for m in re.finditer(r'<li>\s*<a href="[^"]*scheda\?atto=([A-Z]+_\d{4}_\d+)"[^>]*>(.*?)</a>(.*?)(?=<li>\s*<a href="[^"]*scheda\?atto=|<nav|$)', pagina, re.S):
        ident, sigla, resto = m.group(1), _testo(m.group(2)), m.group(3)
        titolo = re.search(r'<h2 class="titolo">(.*?)</h2>', resto, re.S)
        fase = re.search(r'Fase iter:</span>(.*?)</p>', resto, re.S)
        assegnazioni = [_testo(x) for x in re.findall(r"<li>(.*?)</li>", resto.split("Assegnazioni in Commissioni", 1)[1], re.S)] \
            if "Assegnazioni in Commissioni" in resto else []
        date = {k: v for k, v in re.findall(r"Esame (iniziato|terminato) il:?\s*(\d{2}/\d{2}/\d{4})", _testo(resto))}
        out.append({"id": ident, "sigla": sigla, "anno": int(ident.split("_")[1]), "titolo": _testo(titolo.group(1)) if titolo else None,
                    "fase": _testo(fase.group(1)) if fase else None, "assegnazioni": assegnazioni,
                    "iniziato": date.get("iniziato"), "terminato": date.get("terminato"), "url": SCHEDA.format(id=ident)})
    return out


def scarica(ctx) -> dict:
    cfg = ctx.config["fonti"][NOME]
    leg, pausa = int(cfg["legislatura"]), float(cfg.get("pausa_secondi", 3.0))
    stato_f = ctx.cartella / "stato_camera_atti_ue.json"
    stato = json.loads(stato_f.read_text()) if stato_f.exists() else {"prossima": 0, "finito": False, "pagine": None}
    if not stato["finito"]:
        pagine = list(range(stato["prossima"], stato["prossima"] + int(cfg.get("pagine_primo_giro", 150))))
    else:
        nuove, giro, tot = int(cfg.get("pagine_nuove", 15)), int(cfg.get("pagine_ricontrollo", 25)), max(stato["pagine"] or 1, 1)
        inizio = stato["prossima"] if stato["prossima"] < tot else nuove
        pagine = list(range(nuove)) + [p for p in range(inizio, inizio + giro) if p < tot and p >= nuove]
        stato["prossima"] = inizio + giro if inizio + giro < tot else nuove
    lago = Lago(ctx.cartella)
    lette = salvate = cambiate = 0
    for p in pagine:
        corpo = _get(ELENCO.format(p=p))
        time.sleep(pausa)
        lette += 1
        vv = voci((corpo or b"").decode("utf-8", errors="replace"))
        if not vv:
            raise RuntimeError(f"pagina {p} dell'elenco senza atti: la pagina ha cambiato forma o il sito non risponde")
        for v in vv:
            if v["anno"] < PRIMO_ANNO or not v["assegnazioni"]:
                continue
            esito = lago.salva(NOME, f"leg{leg}-ue-{v['id']}", json.dumps(v, ensure_ascii=False, sort_keys=True).encode(), v["url"], "json")
            salvate += 1
            cambiate += bool(esito.get("nuovo"))
        if all(v["anno"] < PRIMO_ANNO for v in vv):                    # oltre l'inizio della legislatura: primo giro finito
            stato.update({"finito": True, "pagine": p + 1, "prossima": int(cfg.get("pagine_nuove", 15))})
            break
        if not stato["finito"]:
            stato["prossima"] = p + 1
    stato_f.write_text(json.dumps(stato))
    ctx.log(f"{NOME}: {lette} pagine lette, {salvate} atti assegnati, {cambiate} nuovi o cambiati, primo giro {'finito' if stato['finito'] else 'in corso'}")
    return {"pagine": lette, "atti": salvate, "nuovi_o_cambiati": cambiate, "primo_giro_finito": stato["finito"]}
