"""Il giro notturno raccontato per fonte, per il pannello /sistema: dalla fotografia della VPS (pipeline/sistema.py) ricava
la griglia fonte per notte, da quando ogni fonte è ferma e le cause dei passi non riusciti. Un sito che non risponde fa
saltare tutti i passi che ne dipendono: qui si contano una volta sola, sotto la causa. Solo funzioni pure, senza database.
"""

from __future__ import annotations

import re

NOMI = {
    "camera_resoconti": "Resoconti d'Aula", "camera_ocd": "Deputati, gruppi e organi", "camera_voti": "Votazioni",
    "camera_atti": "Proposte di legge", "camera_governo": "Governo", "camera_bollettino": "Sommari delle commissioni",
    "camera_stenografici_commissioni": "Stenografici delle commissioni", "camera_aic": "Interrogazioni e mozioni", "camera_webtv": "Video",
    "camera_odg": "Ordini del giorno", "camera_calendario": "Calendario dei lavori", "camera_documenti": "Documenti delle commissioni",
    "camera_dossier": "Dossier", "camera_emendamenti": "Emendamenti", "camera_testi": "Testi delle proposte",
    "camera_atti_governo": "Atti del Governo", "camera_atti_ue": "Atti dell'Unione europea", "camera_risposte": "Risposte alle interrogazioni",
    "camera_convocazioni": "Convocazioni", "senato_osr": "Senatori, gruppi e organi", "senato_misto": "Componenti del Misto",
    "senato_foto": "Foto dei senatori", "senato_voti": "Votazioni", "senato_ddl": "Disegni di legge", "senato_esiti": "Esiti degli emendamenti",
    "senato_resoconti": "Resoconti d'Aula", "senato_akn": "Archivio dei testi", "senato_sommari": "Sommari delle commissioni",
    "senato_testi": "Testi dei disegni di legge", "senato_emendamenti": "Emendamenti", "senato_calendario": "Calendario dei lavori",
    "senato_atti_governo": "Atti del Governo", "senato_atti_ue": "Atti dell'Unione europea", "senato_risposte": "Risposte alle interrogazioni",
    "senato_convocazioni": "Convocazioni", "senato_odg": "Ordini del giorno", "senato_aic": "Interrogazioni e mozioni",
    "senato_stenografici_commissioni": "Stenografici delle commissioni", "corrispondenze": "Persone presenti nei due rami",
    "eurovoc": "Temi degli atti (EuroVoc)", "controlla_uscite": "Controllo dei file", "carica_postgres": "Caricamento nel database",
    "documenti_parlamentari": "Documenti citati", "termini_emendamenti": "Termini per gli emendamenti", "fatti_sommari": "Fatti delle commissioni",
    "raccogli_vettori": "Vettori: raccolta", "taglia_brani": "Brani per la ricerca", "invia_vettori": "Vettori: invio",
    "controlla_indice": "Controllo dell'indice",
}
RAMI = {"camera": "Camera", "senato": "Senato", "comune": "Elaborazione"}
PEGGIO = "eso-"                                    # l'esito di una fonte in una notte è il peggiore dei suoi passi


def fonte(passo: str) -> str:
    """scarica_camera_voti e trasforma_camera_voti → camera_voti; i passi di elaborazione restano col loro nome."""
    f = re.sub(r"^(scarica|trasforma)_", "", passo)
    return re.sub(r"^(camera_documenti)_(elenchi|testi)$", r"\1", f)


def ramo(f: str) -> str:
    return f.split("_")[0] if f.startswith(("camera_", "senato_")) else "comune"


def nome(f: str, col_ramo: bool = False) -> str:
    n = NOMI.get(f, f)
    return f"{n} ({RAMI[ramo(f)]})" if col_ramo and ramo(f) != "comune" else n


def spiega(errore: str | None) -> tuple[str, str]:
    """Dal traceback (o dalla sua coda) una frase leggibile e l'ultima riga, che è l'errore vero."""
    righe = [r.strip() for r in (errore or "").strip().splitlines() if r.strip()]
    ultima = righe[-1] if righe else ""
    regole = [
        (r"(\d+) righe contro (\d+) della versione precedente", lambda m: f"la fonte ha dato {m[1]} righe, prima erano {m[2]}: non si salva finché il calo non è confermato"),
        (r"HTTP Error 403|\b403\b", lambda m: "il sito rifiuta le richieste (403)"),
        (r"HTTP Error 404", lambda m: "la pagina non c'è più (404)"),
        (r"HTTP Error 429", lambda m: "troppe richieste per il sito (429)"),
        (r"HTTP Error (5\d\d)", lambda m: f"il sito è fuori servizio ({m[1]})"),
        (r"IncompleteRead", lambda m: "il download si è interrotto a metà"),
        (r"[Tt]ime(d )?out|TimeoutError", lambda m: "il sito non ha risposto in tempo"),
        (r"Connection(Reset|Refused|Aborted)|URLError|gaierror|RemoteDisconnected", lambda m: "la connessione al sito è caduta"),
    ]
    for rx, frase in regole:
        if m := re.search(rx, ultima):
            return frase(m), ultima[:400]
    return re.sub(r"^[\w.]+(Error|Exception): ", "", ultima)[:200] or "errore senza messaggio", ultima[:400]


def _radici(passo: str, passi: dict[str, dict], visti: frozenset = frozenset()) -> set[str]:
    """I passi in errore da cui dipende un passo saltato, risalendo la catena."""
    p = passi.get(passo)
    if p is None or passo in visti:
        return set()
    if p["esito"] == "errore":
        return {passo}
    testo = p.get("errore") or ""
    if m := re.search(r"dipende da passi non riusciti: (.+)", testo):
        su = [x.strip() for x in m[1].split(",")]
    elif m := re.search(r"ha bloccato un passo prima: (\w+)", testo):
        su = [m[1]]
    else:
        return set()
    return set().union(*(_radici(x, passi, visti | {passo}) for x in su))


def cause(passi: list[dict], ultimo_ok: dict[str, float]) -> list[dict]:
    """Una voce per ogni passo in errore, con le fonti che ha fermato (la sua compresa), dalla più pesante."""
    per_nome = {p["nome"]: p for p in passi}
    out = {p["nome"]: {"passo": p["nome"], "fonte": nome(fonte(p["nome"]), True), "ultimo_ok": ultimo_ok.get(p["nome"]), "ferme": [],
                       **dict(zip(("motivo", "dettaglio"), spiega(p.get("errore"))))} for p in passi if p["esito"] == "errore"}
    for p in passi:
        for r in sorted(_radici(p["nome"], per_nome)):
            f = nome(fonte(p["nome"]), True)
            if f not in out[r]["ferme"]:
                out[r]["ferme"].append(f)
    return sorted(out.values(), key=lambda c: (-len(c["ferme"]), c["ultimo_ok"] or 0))


def griglia(storia: dict) -> list[dict]:
    """Una riga per fonte: l'esito peggiore dei suoi passi notte per notte, e l'ultima notte in cui è andato tutto bene."""
    fonti: dict[str, dict] = {}
    for passo, esiti in (storia.get("passi") or {}).items():
        f = fonte(passo)
        x = fonti.setdefault(f, {"fonte": f, "nome": nome(f), "ramo": ramo(f), "esiti": esiti, "ultimo_ok": None, "_ok": []})
        x["esiti"] = "".join(min(a, b, key=PEGGIO.index) for a, b in zip(x["esiti"], esiti))
        x["_ok"].append((storia.get("ultimo_ok") or {}).get(passo))
    for x in fonti.values():
        ok = x.pop("_ok")
        x["ultimo_ok"] = min(ok) if all(ok) else None     # la fonte è a posto da quando lo è il suo passo più indietro
        viste = x["esiti"].replace("-", "")
        x["notti_ferma"] = len(viste) - len(viste.rstrip("es"))
    ordine = {"camera": 0, "senato": 1, "comune": 2}
    return sorted(fonti.values(), key=lambda x: (ordine[x["ramo"]], -x["notti_ferma"], x["nome"]))


def quarantena(righe: list[dict]) -> list[dict]:
    """I file tenuti fuori dal caricamento, riuniti per fonte e motivo: cinquanta file con lo stesso difetto sono un problema solo."""
    gruppi: dict[tuple, dict] = {}
    for q in righe:
        f = q["percorso"].split("/")[0]
        motivo = re.sub(r"^\d+ (\w+) su \d+ ", r"\1 ", q["motivo"] or "")
        g = gruppi.setdefault((f, q["fase"], motivo), {"fonte": nome(f, True), "fase": q["fase"], "motivo": motivo, "file": 0, "quando": 0, "esempi": []})
        g["file"] += 1
        g["quando"] = max(g["quando"], q["quando"] or 0)
        if len(g["esempi"]) < 3:
            g["esempi"].append(q["percorso"].split("/")[-1])
    return sorted(gruppi.values(), key=lambda g: -g["file"])


def racconta(stato: dict) -> dict:
    g = stato.get("giri") or {}
    storia = g.get("storia") or {}
    passi = [{**p, "titolo": nome(fonte(p["nome"]), True), "motivo": spiega(p["errore"])[0] if p["esito"] == "errore" else None}
             for p in g.get("passi") or []]
    return {"notti": storia.get("notti") or [], "fonti": griglia(storia), "cause": cause(passi, storia.get("ultimo_ok") or {}),
            "passi": passi, "quarantena": quarantena(stato.get("quarantena") or [])}
