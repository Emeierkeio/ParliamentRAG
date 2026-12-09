"""Atti dell'Unione europea al Senato e risoluzioni delle commissioni su di essi, come `Act`:

- `eu_act`: l'atto trasmesso (proposta di regolamento o di direttiva, comunicazione…). Il numero è la sigla europea
  senza «definitivo» («COM(2026) 630»), così la ricerca per numero trova l'atto come lo scrivono i documenti.
- `eu_resolution`: la risoluzione di una commissione, Doc. XVIII (sull'atto) o XVIII-bis (sussidiarietà e
  proporzionalità, 4ª Commissione). Il numero è quello del documento; gli atti europei di cui parla, presi dal titolo,
  vanno in `description` («Su: COM(2026) 502») e nel testo, così una ricerca per sigla trova anche le risoluzioni.

L'uri usa l'id del documento negli open data, lo stesso della scheda su senato.it. Trasformazione pura.
"""

from __future__ import annotations

import re

from .camera_anagrafica import data

SIGLA = re.compile(r"\b((?:COM|JOIN|SEC|SWD|C)\s*\(\s*(\d{4})\s*\)\s*(\d+))(?:\s+(?:definitivo|final))?", re.I)
ROMANI = {"sussidiarieta": "XVIII-bis", "risoluzioni_ue": "XVIII", "risoluzioni_ue_sostitutive": "XVIII"}
TIPO_RISOLUZIONE = {"XVIII-bis": "risoluzione sulla sussidiarietà e proporzionalità (Doc. XVIII-bis)",
                    "XVIII": "risoluzione di commissione su un atto dell'Unione europea (Doc. XVIII)",
                    "XVIII-ter": "risoluzione su un atto dell'Unione europea adottata con il potere sostitutivo (Doc. XVIII-ter)"}


def sigla(testo: str) -> str:
    """«COM(2026) 630 definitivo», «COM (2026)630» -> «COM(2026) 630»; un numero senza sigla resta com'è."""
    m = SIGLA.search(testo or "")
    if not m:
        return " ".join((testo or "").split())
    return f"{re.match(r'[A-Za-z]+', m.group(1)).group(0).upper()}({m.group(2)}) {m.group(3)}"


def sigle(testo: str) -> list[str]:
    return list(dict.fromkeys(sigla(m.group(0)) for m in SIGLA.finditer(testo or "")))


def _id(doc: str) -> str:
    return doc.rstrip("/").rsplit("/", 1)[-1]


def trasforma_senato(grezzi: dict[str, list[dict]], leg: int, fonte: dict | None = None) -> dict:
    fonte, nodi = fonte or {}, {}
    for nome, righe in grezzi.items():
        presentatori: dict[str, list[str]] = {}
        for r in righe:
            if r.get("presentatore"):
                presentatori.setdefault(r["doc"], []).append(" ".join(r["presentatore"].split()))
        for r in righe:
            u = f"it:senato:{leg}:{'ue' if nome == 'atti_ue' else 'doc'}:{_id(r['doc'])}"
            if u in nodi:
                if r.get("url") and r["url"] not in nodi[u]["text_urls"]:
                    nodi[u]["text_urls"].append(r["url"])
                continue
            titolo = " ".join((r.get("titolo") or r.get("breve") or "").split()) or None
            if not titolo:
                continue                                  # record a metà nella fonte (9/12/2026: «983 definitivo», senza titolo né data)
            chi = "; ".join(dict.fromkeys(presentatori.get(r["doc"], []))) or None
            nodo = {"label": "Act", "uri": u, "chamber": "senato", "legislature": leg, "date": data(r.get("data")),
                    "constitutional": False, "law_number": None, "law_date": None, "status": r.get("stato"), "status_date": None,
                    "card_url": f"https://www.senato.it/leg/{leg}/BGT/Schede/docnonleg/{_id(r['doc'])}.htm",
                    "text_urls": [r["url"]] if r.get("url") else [], "source": "osr", "source_uri": r["doc"], "title": titolo}
            if nome == "atti_ue":
                nodo.update({"number": sigla(r["numero"]), "kind": "eu_act", "kind_raw": "atto dell'Unione europea",
                             "initiative": chi or "Unione europea", "description": " ".join(r["numero"].split())})
            else:
                romano = (r.get("romano") or ROMANI[nome]).strip()
                su = sigle(" ".join(filter(None, [r.get("titolo"), r.get("breve")])))
                nodo.update({"number": r["numero"].strip(), "kind": "eu_resolution",
                             "kind_raw": TIPO_RISOLUZIONE.get(romano, f"Doc. {romano}"), "initiative": chi,
                             "description": f"Doc. {romano} n. {r['numero'].strip()}" + (f". Su: {', '.join(su)}" if su else "")})
            nodo["text"] = " ".join(filter(None, [nodo["number"], nodo["description"]]))
            nodi[u] = nodo
    return {"nodi": list(nodi.values()), "archi": [], "testi": [],
            "ambito": {"kind": "atti_ue", "chamber": "senato", "legislature": leg, "source_key": fonte.get("chiave"),
                       "source_hash": fonte.get("impronta")}}


SEDE_CAMERA = [("per parere di sussidiariet", "subsidiarity"), ("per competenza", "referente"), ("per parere", "opinion")]


COMMISSIONI_CAMERA = {"I": "Affari costituzionali", "II": "Giustizia", "III": "Affari esteri e comunitari", "IV": "Difesa", "V": "Bilancio",
                      "VI": "Finanze", "VII": "Cultura", "VIII": "Ambiente", "IX": "Trasporti", "X": "Attività produttive",
                      "XI": "Lavoro", "XII": "Affari sociali", "XIII": "Agricoltura", "XIV": "Politiche dell'Unione europea"}


def _commissione(t: str) -> str:
    """«alle Commissioni riunite II COMMISSIONE (GIUSTIZIA)» -> «II Commissione (Giustizia)»."""
    m = re.search(r"\b([IVX]+)\s+COMMISSIONE\b", t)
    if not m or m.group(1) not in COMMISSIONI_CAMERA:
        return re.sub(r"^(?:al(?:la|le|l')?\s+)", "", t).strip()
    return f"{m.group(1)} Commissione ({COMMISSIONI_CAMERA[m.group(1)]})"


def _giorno(t: str | None) -> str | None:
    """«25/11/2026» -> «2026-11-25»."""
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})$", t or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def trasforma_camera(grezzo: bytes, info: dict) -> dict:
    """Un atto UE all'esame della Camera (chiave «leg19-ue-COM_2026_502»), con le assegnazioni alle commissioni."""
    import json
    v = json.loads(grezzo)
    leg = int(re.match(r"leg(\d+)-", info["chiave"]).group(1))
    u = f"it:camera:{leg}:ue:{v['id']}"
    iniziato, terminato = _giorno(v.get("iniziato")), _giorno(v.get("terminato"))
    archi = []
    for a in v.get("assegnazioni") or []:
        sede = next((s for p, s in SEDE_CAMERA if a.lower().startswith(p)), "opinion")
        nome = _commissione(re.sub(r"^per (?:parere di sussidiariet\S*|competenza|parere)\s+", "", a, flags=re.I))
        archi.append({"type": "ASSIGNED", "from": u, "to": nome, "seat": sede, "date": None, "title": nome,
                      "riunite": "riunite" in a.lower()})
    esame = "; ".join(filter(None, [f"esame iniziato il {v['iniziato']}" if iniziato else None,
                                    f"terminato il {v['terminato']}" if terminato else None]))
    numero = sigla(v.get("sigla") or v["id"].replace("_", " "))
    nodo = {"label": "Act", "uri": u, "chamber": "camera", "legislature": leg, "number": numero, "kind": "eu_act",
            "kind_raw": "atto dell'Unione europea all'esame della Camera", "constitutional": False, "initiative": "Unione europea",
            "title": v.get("titolo"), "date": iniziato, "description": f"{numero}" + (f". Alla Camera: {esame}" if esame else ""),
            "law_number": None, "law_date": None, "status": v.get("fase"), "status_date": terminato or iniziato,
            "card_url": v.get("url"), "text_urls": [], "source": "camera_atti_ue", "source_uri": v["id"]}
    nodo["text"] = " ".join(filter(None, [numero, nodo["description"]]))
    return {"nodi": [nodo], "archi": archi, "testi": [],
            "ambito": {"kind": "atto_ue_camera", "chamber": "camera", "legislature": leg, "source_key": info["chiave"],
                       "source_hash": info.get("impronta")}}
