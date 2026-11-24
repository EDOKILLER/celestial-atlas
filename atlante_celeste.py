#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ATLANTE CELESTE - gli oggetti del cielo profondo, con foto, senza Internet
=========================================================================
© 2026 Edoardo Battistel

Database offline di galassie, nebulose, ammassi ... (Messier, NGC, IC e, se
la rete li raggiunge, Sharpless, Barnard, LDN, LBN, van den Bergh) con:
  nome, nomi comuni, tipo, costellazione, coordinate, dimensioni, magnitudine
  e una foto a colori della Digitized Sky Survey (DSS2) di 800 pixel.

Si crea UNA volta con Internet (menu Database), poi funziona offline:
  - filtri per catalogo, tipo, costellazione, magnitudine, dimensioni, nome;
  - griglia di miniature e scheda con la foto grande;
  - "⭐ Da cercare": lista condivisa con Ricerca archivi FITS;
  - "🔍 Cerca i FITS ora": apre Ricerca archivi FITS già compilato.

Opzioni: --autotest (prove senza rete) e --diagnostica (prova i servizi in rete).
"""

import csv
import io
import json
import math
import os
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox

# =============================================================================
# CONFIGURAZIONE
# =============================================================================
NOME_PROGRAMMA = "Atlante Celeste"
VERSIONE = "1.4"
AUTORE = "Edoardo Battistel"
COPYRIGHT = f"© 2026 {AUTORE}"
FILE_CONFIG = Path.home() / ".atlante_celeste.json"
FILE_LISTA_DA_CERCARE = Path.home() / ".lista_da_cercare_fits.json"   # condivisa con Ricerca archivi FITS
FILE_OPENNGC = "openngc_compatto.csv"
NOME_DB = "oggetti.sqlite"
CARTELLA_FOTO = "foto"
PIXEL_FOTO = 800
DOWNLOAD_PARALLELI = 3
TIMEOUT_FOTO = 90
INTESTAZIONI_HTTP = {"User-Agent": "AtlanteCeleste/1.4 (programma di astronomia amatoriale)"}
ZOOM_PREDEFINITO = 1.0 if sys.platform == "win32" else 1.4
ZOOM_MIN, ZOOM_MAX, ZOOM_PASSO = 0.8, 2.6, 0.1
LATI_MINIATURA = [130, 170, 220, 290, 380]       # px a zoom 1, scelti con "Miniature − / +"

# Servizi per le foto (in ordine di preferenza)
URL_SKYVIEW = "https://skyview.gsfc.nasa.gov/cgi-bin/images"
URL_SKYVIEW_TEMP = "https://skyview.gsfc.nasa.gov/tempspace/fits/"
URL_PS1_NOMI = "https://ps1images.stsci.edu/cgi-bin/ps1filenames.py"
URL_PS1_TAGLIO = "https://ps1images.stsci.edu/cgi-bin/fitscut.cgi"
URL_DSS_STSCI = "https://archive.stsci.edu/cgi-bin/dss_search"

# Cataloghi aggiuntivi: prima HEASARC (NASA, servizio TAP), poi le copie di VizieR
URL_HEASARC_TAP = "https://heasarc.gsfc.nasa.gov/xamin/vo/tap/sync"
MIRROR_VIZIER = ["https://vizier.cfa.harvard.edu", "https://vizier.cds.unistra.fr"]

# Cataloghi aggiuntivi da VizieR (se raggiungibili)
CATALOGHI_EXTRA = [
    dict(sigla="Sh2", vizier="VII/20", nome="Sh2-{}", tipo="HII", id=["Sh2"], dim=["Diam"], fattore=1.0,
         heasarc="hiiregion", h_dim="diameter", descr="Sharpless: regioni HII (nebulose a emissione)"),
    dict(sigla="Barnard", vizier="VII/220A", nome="Barnard {}", tipo="DrkN", id=["Barn"], dim=["Diam"], fattore=1.0,
         heasarc="barnard", h_dim="diameter", descr="Barnard: nebulose oscure"),
    dict(sigla="LDN", vizier="VII/7A", nome="LDN {}", tipo="DrkN", id=["LDN"], dim=["Area"], area=True,
         heasarc="ldn", h_dim="cloud_area", descr="Lynds: nebulose oscure"),
    dict(sigla="LBN", vizier="VII/9", nome="LBN {}", tipo="Neb", id=["LBN"], dim=["Diam1", "Diam"], fattore=1.0,
         heasarc="lbn", h_dim="large_dimension", descr="Lynds: nebulose brillanti"),
    dict(sigla="vdB", vizier="VII/21", nome="vdB {}", tipo="RfN", id=["VdB", "vdB"], dim=["BRadMax", "Rad"], fattore=2.0,
         descr="van den Bergh: nebulose a riflessione"),
]

# Tipi OpenNGC -> (gruppo per i filtri, descrizione in italiano)
TIPI = {
    "G": ("Galassie", "galassia"), "GPair": ("Galassie", "coppia di galassie"),
    "GTrpl": ("Galassie", "terna di galassie"), "GGroup": ("Galassie", "gruppo di galassie"),
    "PN": ("Nebulose planetarie", "nebulosa planetaria"),
    "HII": ("Nebulose a emissione", "regione HII (nebulosa a emissione)"),
    "EmN": ("Nebulose a emissione", "nebulosa a emissione"),
    "Neb": ("Altre nebulose", "nebulosa"), "RfN": ("Nebulose a riflessione", "nebulosa a riflessione"),
    "DrkN": ("Nebulose oscure", "nebulosa oscura"), "SNR": ("Resti di supernova", "resto di supernova"),
    "Cl+N": ("Ammassi con nebulosa", "ammasso con nebulosa"),
    "OCl": ("Ammassi aperti", "ammasso aperto"), "GCl": ("Ammassi globulari", "ammasso globulare"),
    "*Ass": ("Ammassi aperti", "associazione stellare"),
    "*": ("Stelle", "stella"), "**": ("Stelle", "stella doppia"), "Nova": ("Stelle", "nova"),
    "Other": ("Altro", "altro"),
}
GRUPPI = ["Galassie", "Nebulose a emissione", "Nebulose a riflessione", "Nebulose oscure",
          "Nebulose planetarie", "Resti di supernova", "Altre nebulose", "Ammassi aperti",
          "Ammassi globulari", "Ammassi con nebulosa", "Stelle", "Altro"]
CATALOGHI = ["Messier", "NGC", "IC", "Sh2", "Barnard", "LDN", "LBN", "vdB"]

# Nomi italiani degli oggetti più noti (per la ricerca per nome)
NOMI_ITALIANI = {
    "M 1": "Nebulosa Granchio", "M 8": "Nebulosa Laguna", "M 13": "Grande ammasso di Ercole",
    "M 16": "Nebulosa Aquila, Pilastri della Creazione", "M 17": "Nebulosa Omega, Nebulosa Cigno",
    "M 20": "Nebulosa Trifida", "M 27": "Nebulosa Manubrio", "M 31": "Galassia di Andromeda",
    "M 33": "Galassia del Triangolo", "M 42": "Nebulosa di Orione", "M 44": "Presepe",
    "M 45": "Pleiadi", "M 51": "Galassia Vortice", "M 57": "Nebulosa Anello", "M 63": "Galassia Girasole",
    "M 64": "Galassia Occhio Nero", "M 74": "Galassia Fantasma", "M 81": "Galassia di Bode",
    "M 82": "Galassia Sigaro", "M 97": "Nebulosa Civetta", "M 101": "Galassia Girandola",
    "M 104": "Galassia Sombrero", "NGC 3372": "Nebulosa della Carena", "NGC 2070": "Nebulosa Tarantola",
    "NGC 7293": "Nebulosa Elica", "NGC 6543": "Nebulosa Occhio di Gatto", "NGC 7000": "Nebulosa Nord America",
    "NGC 3132": "Nebulosa Anello del Sud", "NGC 3324": "Scogliere cosmiche", "NGC 7318": "Quintetto di Stephan",
    "NGC 2237": "Nebulosa Rosetta", "NGC 6960": "Nebulosa Velo", "NGC 2392": "Nebulosa Eschimese",
    "IC 434": "Nebulosa Testa di Cavallo (zona)", "IC 1396": "Proboscide d'Elefante",
    "NGC 1499": "Nebulosa California", "IC 1805": "Nebulosa Cuore", "IC 1848": "Nebulosa Anima",
}

_cartella_programma = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def percorso_dati(nome):
    return _cartella_programma / nome


def carica_config():
    try:
        c = json.loads(FILE_CONFIG.read_text(encoding="utf-8"))
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def salva_config(c):
    try:
        FILE_CONFIG.write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def cartella_predefinita():
    """Accanto ai dati di Ricerca archivi FITS, se c'è; altrimenti nella home."""
    try:
        c = json.loads((Path.home() / ".ricerca_archivi_fits.json").read_text(encoding="utf-8"))
        if c.get("cartella_dati"):
            return Path(c["cartella_dati"]).expanduser() / "Atlante_celeste"
    except (OSError, ValueError):
        pass
    for n in ("Scrivania", "Desktop"):
        if (Path.home() / n / "Astronomia").is_dir():
            return Path.home() / n / "Astronomia" / "Atlante_celeste"
    return Path.home() / "Atlante_celeste"


# =============================================================================
# COORDINATE E NOMI
# =============================================================================
def sessagesimale(testo, ore):
    t = str(testo).strip().replace(":", " ")
    if not t:
        raise ValueError("vuoto")
    segno = -1 if t.startswith("-") else 1
    parti = [float(x) for x in t.lstrip("+-").split()] + [0, 0]
    return segno * (parti[0] + parti[1] / 60 + parti[2] / 3600) * (15 if ore else 1)


def formatta_ra(ra):
    h = (ra % 360) / 15
    hh, mm = int(h), int((h * 60) % 60)
    ss = (h * 3600) % 60
    return f"{hh:02d}h {mm:02d}m {ss:04.1f}s"


def formatta_dec(dec):
    s = "−" if dec < 0 else "+"
    d = abs(dec)
    dd, mm = int(d), int((d * 60) % 60)
    ss = (d * 3600) % 60
    return f"{s}{dd:02d}° {mm:02d}′ {ss:02.0f}″"


def chiave_testo(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def codice_compatto(t):
    """'M 16' / 'messier16' -> 'M16', 'ngc 0346' -> 'NGC346', 'Sh2-155' -> 'SH2155'."""
    s = re.sub(r"[\s_\-.]+", "", str(t).upper())
    s = s.replace("MESSIER", "M")
    return re.sub(r"^([A-Z]+)0+(\d)", r"\1\2", s)


def nome_file_sicuro(t):
    return re.sub(r"[^A-Za-z0-9+\-]+", "_", str(t)).strip("_")


def costellazioni(ra, dec):
    """Nome (latino) della costellazione per ogni coppia di coordinate."""
    try:
        import numpy as np
        from astropy.coordinates import SkyCoord, get_constellation
        import astropy.units as u
        c = SkyCoord(np.asarray(ra) * u.deg, np.asarray(dec) * u.deg)
        return [str(x) for x in get_constellation(c)]
    except Exception:
        return [""] * len(ra)


# =============================================================================
# CREAZIONE DEL DATABASE
# =============================================================================
def leggi_openngc():
    p = percorso_dati(FILE_OPENNGC)
    righe = []
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader((x for x in f if not x.startswith("#")), delimiter=";"):
            try:
                ra, dec = sessagesimale(r["ra"], True), sessagesimale(r["dec"], False)
            except (ValueError, IndexError):
                continue
            m = re.match(r"^(NGC|IC)0*(\d+)(.*)$", r["nome"])
            catalogo = m.group(1) if m else "Altro"
            nome = f"{m.group(1)} {m.group(2)}{m.group(3)}" if m else r["nome"]
            messier = f"M {int(r['messier'])}" if r.get("messier") else ""

            def num(x):
                try:
                    return float(x) if x not in ("", None) else None
                except ValueError:
                    return None
            mag = num(r.get("mag_v")) if num(r.get("mag_v")) is not None else num(r.get("mag_b"))
            righe.append(dict(
                id=nome_file_sicuro(messier or nome) if messier else nome_file_sicuro(nome),
                nome=messier or nome, catalogo="Messier" if messier else catalogo,
                altri_nomi=", ".join(x for x in ([nome] if messier else []) + [NOMI_ITALIANI.get(messier or nome, "")] if x),
                nomi_comuni=(r.get("nomi_comuni") or "").replace(",", ", "),
                tipo_codice=r["tipo"], ra=ra, dec=dec, dimensione=num(r.get("asse_maggiore_arcmin")),
                magnitudine=mag, fonte_dati="OpenNGC"))
    return righe


def leggi_tsv_vizier(testo):
    """Tabelle in formato ASU-TSV di VizieR -> lista di dict (una o più tabelle)."""
    righe, nomi, stato = [], None, 0
    for riga in testo.splitlines():
        if riga.startswith("#"):
            continue
        if not riga.strip():
            nomi, stato = None, 0
            continue
        campi = riga.split("\t")
        if nomi is None:
            nomi, stato = [c.strip() for c in campi], 1
            continue
        if stato == 1:                     # riga delle unità oppure dei trattini
            if set(riga.replace("\t", "").strip()) <= {"-"}:
                stato = 2
            continue
        if len(campi) < len(nomi):          # riga troncata (trasferimento interrotto)
            continue
        righe.append({n: campi[i].strip() for i, n in enumerate(nomi)})
    return righe


def scarica_heasarc(cat):
    """Catalogo dal servizio TAP di HEASARC (NASA): restituisce righe con
    nome, ra, dec e dimensione nelle chiavi usate da oggetti_da_vizier."""
    if not cat.get("heasarc"):
        raise RuntimeError("non presente in HEASARC")
    from astropy.io.votable import parse_single_table
    q = {"REQUEST": "doQuery", "LANG": "ADQL", "MAXREC": "200000",
         "QUERY": f"SELECT name, ra, dec, {cat['h_dim']} FROM {cat['heasarc']}"}
    dati = scarica(URL_HEASARC_TAP + "?" + urllib.parse.urlencode(q), 180)
    t = parse_single_table(io.BytesIO(dati)).to_table()
    col = {c.lower(): c for c in t.colnames}
    righe = []
    for r in t:
        try:
            nome = str(r[col["name"]]).strip()
            ra, dec = float(r[col["ra"]]), float(r[col["dec"]])
        except (KeyError, TypeError, ValueError):
            continue
        num = re.findall(r"\d+[A-Za-z]?", nome)
        if not num or not math.isfinite(ra) or not math.isfinite(dec):
            continue
        d = {"_RAJ2000": str(ra), "_DEJ2000": str(dec), cat["id"][0]: num[-1].lstrip("0") or "0"}
        try:
            v = float(r[col[cat["h_dim"]]])
            if math.isfinite(v):
                d[cat["dim"][0]] = str(v)
        except (KeyError, TypeError, ValueError):
            pass
        righe.append(d)
    if not righe:
        raise RuntimeError("risposta vuota")
    return righe


def scarica_vizier(cat, log):
    """Un catalogo aggiuntivo da VizieR, provando le copie una dopo l'altra."""
    errori = []
    try:
        return scarica_heasarc(cat), "HEASARC (NASA)"
    except Exception as e:
        errori.append(f"HEASARC: {type(e).__name__} {str(e)[:80]}")
    q = {"-source": cat["vizier"], "-out.max": "20000", "-out": ",".join(cat["id"][:1] + cat["dim"][:1]),
         "-out.add": "_RAJ,_DEJ", "-oc.form": "dec"}
    for m in MIRROR_VIZIER:
        try:
            righe = []
            for qq in (q, dict(q, **{"-out": None, "-out.all": ""})):
                qq = {k: v for k, v in qq.items() if v is not None}
                url = f"{m}/viz-bin/asu-tsv?" + urllib.parse.urlencode(qq)
                righe = leggi_tsv_vizier(scarica(url, 120, parziale_ok=True).decode("utf-8", "replace"))
                if righe:
                    break
            if righe:
                return righe, m
            errori.append(f"{m}: risposta vuota")
        except Exception as e:
            errori.append(f"{m}: {type(e).__name__}")
    raise RuntimeError("; ".join(errori))


def oggetti_da_vizier(cat, righe):
    out, visti = [], set()
    for r in righe:
        try:
            ra, dec = float(r.get("_RAJ2000", "")), float(r.get("_DEJ2000", ""))
        except ValueError:
            try:
                ra, dec = sessagesimale(r.get("_RAJ2000", ""), True), sessagesimale(r.get("_DEJ2000", ""), False)
            except ValueError:
                continue
        ident = next((r[c] for c in cat["id"] if r.get(c)), None)
        if ident is None:
            vals = [v for k, v in r.items() if not k.startswith("_") and v]
            ident = vals[0] if vals else None
        if not ident:
            continue
        ident = ident.strip()
        nome = cat["nome"].format(ident)
        if nome in visti:
            continue
        visti.add(nome)
        dim = None
        for c in cat["dim"]:
            try:
                v = float(r.get(c, ""))
            except ValueError:
                continue
            dim = 2 * math.sqrt(v / math.pi) * 60 if cat.get("area") else v * cat.get("fattore", 1.0)
            break
        out.append(dict(id=nome_file_sicuro(nome), nome=nome, catalogo=cat["sigla"], altri_nomi="",
                        nomi_comuni="", tipo_codice=cat["tipo"], ra=ra % 360, dec=dec, dimensione=dim,
                        magnitudine=None, fonte_dati=f"VizieR {cat['vizier']}"))
    return out


COLONNE_DB = ["id", "nome", "catalogo", "altri_nomi", "nomi_comuni", "tipo_codice", "gruppo", "tipo",
              "costellazione", "ra", "dec", "dimensione", "magnitudine", "fonte_dati", "importanza",
              "fonte_foto", "campo_foto"]


def importanza(o):
    """Ordine di download delle foto e ordine 'per importanza'."""
    p = 0.0
    if o["catalogo"] == "Messier":
        p += 1000 - int(re.sub(r"\D", "", o["nome"]) or 0)
    if o.get("nomi_comuni") or o.get("altri_nomi"):
        p += 300
    if o.get("magnitudine") is not None:
        p += max(0.0, 20 - o["magnitudine"]) * 10
    if o.get("dimensione"):
        p += min(o["dimensione"], 60)
    if o["catalogo"] in ("Sh2", "Barnard", "vdB"):
        p += 40
    return round(p, 2)


def crea_database(cartella, extra=True, log=print):
    """Crea (o ricrea) oggetti.sqlite: OpenNGC + cataloghi VizieR raggiungibili.
    Le foto già scaricate restano."""
    cartella = Path(cartella)
    (cartella / CARTELLA_FOTO).mkdir(parents=True, exist_ok=True)
    log("Lettura del catalogo OpenNGC incluso...")
    ogg = leggi_openngc()
    log(f"  {len(ogg)} oggetti NGC, IC e Messier")
    if extra:
        for cat in CATALOGHI_EXTRA:
            try:
                log(f"VizieR {cat['vizier']} — {cat['descr']}...")
                righe, mirror = scarica_vizier(cat, log)
                nuovi = oggetti_da_vizier(cat, righe)
                ogg += nuovi
                log(f"  {len(nuovi)} oggetti da {mirror}")
            except Exception as e:
                log(f"  non disponibile ({str(e)[:160]})")
    log("Calcolo delle costellazioni...")
    cos = costellazioni([o["ra"] for o in ogg], [o["dec"] for o in ogg])
    vecchie = {}
    p = cartella / NOME_DB
    if p.exists():
        try:
            con = sqlite3.connect(p)
            vecchie = {r[0]: (r[1], r[2]) for r in con.execute("SELECT id, fonte_foto, campo_foto FROM oggetti")}
            con.close()
        except sqlite3.Error:
            vecchie = {}
    tmp = p.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    con.execute(f"CREATE TABLE oggetti ({', '.join(c + (' TEXT PRIMARY KEY' if c == 'id' else '') for c in COLONNE_DB)})")
    con.execute("CREATE TABLE info (chiave TEXT PRIMARY KEY, valore TEXT)")
    visti = set()
    for o, c in zip(ogg, cos):
        if o["id"] in visti:
            continue
        visti.add(o["id"])
        gruppo, tipo = TIPI.get(o["tipo_codice"], ("Altro", o["tipo_codice"]))
        o.update(gruppo=gruppo, tipo=tipo, costellazione=c, importanza=importanza(o),
                 fonte_foto=vecchie.get(o["id"], (None, None))[0], campo_foto=vecchie.get(o["id"], (None, None))[1])
        con.execute(f"INSERT INTO oggetti VALUES ({','.join('?' * len(COLONNE_DB))})", [o.get(k) for k in COLONNE_DB])
    con.execute("INSERT INTO info VALUES ('creato', ?)", (datetime.now().strftime("%Y-%m-%d %H:%M"),))
    con.commit()
    con.close()
    os.replace(tmp, p)
    log(f"Database creato: {len(visti)} oggetti in {p}")
    return len(visti)


def carica_database(cartella):
    p = Path(cartella) / NOME_DB
    if not p.exists():
        return []
    con = sqlite3.connect(p)
    con.row_factory = sqlite3.Row
    righe = [dict(r) for r in con.execute("SELECT * FROM oggetti")]
    con.close()
    foto = set()
    cf = Path(cartella) / CARTELLA_FOTO
    if cf.is_dir():
        foto = {x[:-4] for x in os.listdir(cf) if x.endswith(".jpg")}
    for r in righe:
        r["ha_foto"] = r["id"] in foto
        r["_cerca"] = " ".join(chiave_testo(r.get(k) or "") for k in ("nome", "altri_nomi", "nomi_comuni"))
        r["_codici"] = {codice_compatto(x) for x in re.split(r"[,/]", f"{r['nome']},{r.get('altri_nomi') or ''}") if x.strip()}
    return righe


def segna_foto(cartella, ident, fonte, campo):
    con = sqlite3.connect(Path(cartella) / NOME_DB, timeout=30)
    con.execute("UPDATE oggetti SET fonte_foto=?, campo_foto=? WHERE id=?", (fonte, campo, ident))
    con.commit()
    con.close()


# =============================================================================
# FILTRI
# =============================================================================
def filtra(oggetti, testo="", cataloghi=None, gruppi=None, costellazione="", mag_max=None,
           senza_mag=True, dim_min=0.0, solo_foto=False, solo_lista=False, nomi_lista=(), ordine="importanza"):
    t = chiave_testo(testo)
    cod = codice_compatto(testo) if testo else ""
    out = []
    for o in oggetti:
        if cataloghi is not None and o["catalogo"] not in cataloghi:
            continue
        if gruppi is not None and o["gruppo"] not in gruppi:
            continue
        if costellazione and o.get("costellazione") != costellazione:
            continue
        if mag_max is not None:
            if o.get("magnitudine") is None:
                if not senza_mag:
                    continue
            elif o["magnitudine"] > mag_max:
                continue
        if dim_min and (o.get("dimensione") or 0) < dim_min:
            continue
        if solo_foto and not o.get("ha_foto"):
            continue
        if solo_lista and o["nome"] not in nomi_lista:
            continue
        if t and not (cod in o["_codici"] or t in o["_cerca"]):
            continue
        out.append(o)
    chiavi = {
        "importanza": lambda o: -o.get("importanza", 0),
        "nome": lambda o: (CATALOGHI.index(o["catalogo"]) if o["catalogo"] in CATALOGHI else 99,
                           int((re.findall(r"\d+", o["nome"]) or ["0"])[-1][:7]), o["nome"]),
        "magnitudine": lambda o: (o.get("magnitudine") is None, o.get("magnitudine") or 0),
        "dimensione": lambda o: -(o.get("dimensione") or 0),
        "ascensione retta": lambda o: o["ra"],
    }
    out.sort(key=chiavi.get(ordine, chiavi["importanza"]))
    return out


# =============================================================================
# FOTO (DSS2 a colori da SkyView; riserve: Pan-STARRS e DSS dello STScI)
# =============================================================================
def scarica(url, timeout=TIMEOUT_FOTO, parziale_ok=False):
    import http.client
    req = urllib.request.Request(url, headers=INTESTAZIONI_HTTP)
    with urllib.request.urlopen(req, timeout=timeout) as f:
        try:
            return f.read()
        except http.client.IncompleteRead as e:     # il server ha chiuso prima della fine
            if parziale_ok and e.partial:
                return e.partial
            raise


def campo_foto(o):
    """Lato della foto in gradi: l'oggetto occupa circa 2/3 del campo."""
    d = o.get("dimensione")
    if not d:
        return 0.25 if o.get("gruppo") != "Stelle" else 0.1
    return round(min(3.0, max(0.08, d * 1.6 / 60)), 4)


def _e_jpeg(dati, px=None):
    """Vero se è un JPEG con un'immagine vera: delle dimensioni chieste (SkyView,
    quando non ha dati, manda un'immagine piccola con una scritta) e non uniforme."""
    if dati[:2] != b"\xff\xd8" or len(dati) < 3000:
        return False
    try:
        from PIL import Image, ImageStat
        im = Image.open(io.BytesIO(dati))
        if px and min(im.size) < px * 0.9:
            return False
        st = ImageStat.Stat(im.convert("RGB"))
        return max(st.stddev) > 4 and max(st.mean) > 3
    except Exception:
        return False


def foto_skyview(ra, dec, campo, px):
    base = {"Position": f"{ra:.5f},{dec:.5f}", "Survey": "DSS2 IR,DSS2 Red,DSS2 Blue", "RGB": "1",
            "Pixels": str(px), "Size": f"{campo:.4f}", "Scaling": "Log"}
    q = dict(base, Return="JPEG")
    dati = scarica(URL_SKYVIEW + "?" + urllib.parse.urlencode(q))
    if _e_jpeg(dati, px):
        return colori_naturali_dss(dati)
    # variante: SkyView restituisce il nome dei file temporanei
    stem = scarica(URL_SKYVIEW + "?" + urllib.parse.urlencode(dict(base, Return="filename"))).decode().strip()
    if re.fullmatch(r"[\w\-]+", stem or ""):
        dati = scarica(URL_SKYVIEW_TEMP + stem + "_rgb.jpg")
        if _e_jpeg(dati, px):
            return colori_naturali_dss(dati)
    raise RuntimeError("SkyView non ha restituito un'immagine")


CAMPO_MAX_PS1 = 0.35     # gradi: una cella Pan-STARRS è di circa 0,4°, oltre l'immagine verrebbe tagliata


def foto_panstarrs(ra, dec, campo, px):
    if dec < -30:
        raise RuntimeError("Pan-STARRS non copre il cielo sotto -30°")
    if campo > CAMPO_MAX_PS1:
        raise RuntimeError("oggetto troppo grande per una cella Pan-STARRS")
    t = scarica(URL_PS1_NOMI + "?" + urllib.parse.urlencode({"ra": ra, "dec": dec, "filters": "gri"}), 40).decode()
    righe = [r.split() for r in t.strip().splitlines()]
    if len(righe) < 2:
        raise RuntimeError("nessuna immagine Pan-STARRS")
    i_f, i_n = righe[0].index("filter"), righe[0].index("filename")
    nomi = {r[i_f]: r[i_n] for r in righe[1:] if len(r) > max(i_f, i_n)}
    if not all(b in nomi for b in "gri"):
        raise RuntimeError("Pan-STARRS: filtri mancanti")
    lato = int(min(campo * 3600 / 0.25, 6000))
    q = {"red": nomi["i"], "green": nomi["r"], "blue": nomi["g"], "ra": ra, "dec": dec, "size": lato,
         "output_size": px, "format": "jpg", "autoscale": "99.5"}
    dati = scarica(URL_PS1_TAGLIO + "?" + urllib.parse.urlencode(q))
    if not _e_jpeg(dati, px):
        raise RuntimeError("Pan-STARRS non ha restituito un'immagine")
    if zone_vuote(dati):
        raise RuntimeError("l'oggetto è sul bordo di una cella Pan-STARRS (immagine incompleta)")
    return colori_naturali_ps1(dati)


def zone_vuote(dati, soglia=0.02):
    """Vero se l'immagine ha fasce intere bianche o nere (parte del campo senza
    dati, per esempio fuori dal bordo di una cella Pan-STARRS)."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(dati) if isinstance(dati, bytes) else dati).convert("RGB"), dtype=np.uint8)
    bianco, nero = a.min(-1) >= 250, a.max(-1) <= 5
    for m in (bianco, nero):
        if (m.mean(1) > 0.9).mean() > soglia or (m.mean(0) > 0.9).mean() > soglia:
            return True
    return False


def _normalizza(x, basso=1.0, alto=99.7):
    import numpy as np
    lo, hi = np.percentile(x, [basso, alto])
    return np.clip((x - lo) / max(hi - lo, 1e-3), 0, 1)


def _gamma_automatica(x, obiettivo=0.22):
    """Scurisce le immagini 'slavate': porta la mediana (il fondo) verso 'obiettivo'."""
    import numpy as np
    m = float(np.median(x))
    if 0.02 < m < 0.98 and m > obiettivo:
        return x ** (math.log(obiettivo) / math.log(m))
    return x


def bilancia_neutro(rgb, k=8.0):
    """Ogni canale: nero alla mediana (il fondo diventa grigio scuro neutro, senza
    dominanti di colore), bianco al 99,8° percentile, poi stretching asinh che
    rende visibili le parti deboli senza bruciare quelle brillanti."""
    import numpy as np
    out = np.empty_like(rgb)
    for c in range(3):
        ch = rgb[..., c]
        m, h = np.median(ch), np.percentile(ch, 99.8)
        y = np.clip((ch - m) / max(h - m, 1e-3), 0, 1)
        out[..., c] = np.arcsinh(y * k) / np.arcsinh(k)
    return np.clip(out * 0.94 + 0.04, 0, 1)


def colori_naturali_dss(dati):
    """SkyView mette DSS2 IR, Red, Blue in rosso, verde, blu: colori innaturali.
    Rimescolati: rosso = Red (contiene H-alfa), verde = media Red/Blue, blu = Blue.
    Se un canale è vuoto (lastra mancante) l'immagine viene scartata."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(dati)).convert("RGB"), dtype=np.float32) / 255
    red, blue = a[..., 1], a[..., 2]
    if float(red.std()) < 0.02 or float(blue.std()) < 0.02 or float(blue.mean()) < 0.02:
        raise RuntimeError("SkyView: una delle lastre DSS2 manca in questa zona")
    rgb = bilancia_neutro(np.stack([red, 0.5 * red + 0.5 * blue, blue], -1))
    buf = io.BytesIO()
    Image.fromarray((rgb * 255 + 0.5).astype(np.uint8)).save(buf, "JPEG", quality=88)
    return buf.getvalue()


def colori_naturali_ps1(dati):
    """I filtri i, r, g di Pan-STARRS come rosso, verde, blu rendono verdi le
    nebulose (la riga H-alfa cade nel filtro r). Rimescolati: rosso = r,
    verde = 0,6 g + 0,25 r, blu = g, ogni canale normalizzato: colori simili
    alle foto a colori classiche (nebulose rosse, stelle bianche e azzurre)."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(dati)).convert("RGB"), dtype=np.float32) / 255
    r, g = a[..., 1], a[..., 2]
    rgb = bilancia_neutro(np.stack([r, 0.6 * g + 0.25 * r, g], -1))
    buf = io.BytesIO()
    Image.fromarray((rgb * 255 + 0.5).astype(np.uint8)).save(buf, "JPEG", quality=88)
    return buf.getvalue()


def foto_dss_stsci(ra, dec, campo, px):
    from PIL import Image
    arcmin = min(60.0, campo * 60)
    q = {"v": "poss2ukstu_red", "r": f"{ra:.5f}", "d": f"{dec:.5f}", "e": "J2000", "h": f"{arcmin:.2f}",
         "w": f"{arcmin:.2f}", "f": "gif", "c": "none", "fov": "NONE", "v3": ""}
    dati = scarica(URL_DSS_STSCI + "?" + urllib.parse.urlencode(q))
    import numpy as np
    a = np.asarray(Image.open(io.BytesIO(dati)).convert("L"), dtype=np.float32)
    x = _gamma_automatica(_normalizza(a, 0.5, 99.8))   # fondo scuro anche sulle nebulose estese
    img = Image.fromarray((x * 255 + 0.5).astype(np.uint8)).convert("RGB").resize((px, px), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


# Pan-STARRS dà le foto migliori ma copre solo il cielo a nord di -30°;
# più a sud si usa la DSS2 a colori di SkyView, e in ultimo la DSS in bianco e nero.
FONTI_FOTO = [("Pan-STARRS a colori (STScI)", foto_panstarrs),
              ("DSS2 a colori (SkyView, NASA)", foto_skyview),
              ("DSS2 rosso, bianco e nero (STScI)", foto_dss_stsci)]


def foto_difettose(cartella, progresso=None, ferma=None):
    """Foto già scaricate con fasce vuote (oggetto sul bordo di una cella
    Pan-STARRS, versioni fino alla 1.3): restituisce gli id da riscaricare."""
    cf = Path(cartella) / CARTELLA_FOTO
    nomi = sorted(x for x in os.listdir(cf) if x.endswith(".jpg")) if cf.is_dir() else []
    difettose = []
    for i, n in enumerate(nomi):
        if ferma is not None and ferma.is_set():
            break
        try:
            if zone_vuote(cf / n):
                difettose.append(n[:-4])
        except Exception:
            difettose.append(n[:-4])
        if progresso and (i % 50 == 0 or i == len(nomi) - 1):
            progresso(i + 1, len(nomi))
    return difettose


def scarica_foto(o, cartella, px=PIXEL_FOTO):
    """Scarica la foto di un oggetto provando le fonti in ordine. Restituisce (fonte, campo)."""
    campo = campo_foto(o)
    errori = []
    for nome, f in FONTI_FOTO:
        try:
            dati = f(o["ra"], o["dec"], campo, px)
            dest = Path(cartella) / CARTELLA_FOTO / f"{o['id']}.jpg"
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(dati)
            os.replace(tmp, dest)
            return nome, campo
        except Exception as e:
            errori.append(f"{nome}: {type(e).__name__} {str(e)[:60]}")
    raise RuntimeError(" | ".join(errori))


# =============================================================================
# LISTA "DA CERCARE" E AVVIO DI RICERCA ARCHIVI FITS
# =============================================================================
def leggi_lista():
    try:
        d = json.loads(FILE_LISTA_DA_CERCARE.read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, dict) and x.get("nome")] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def scrivi_lista(lista):
    tmp = FILE_LISTA_DA_CERCARE.with_suffix(".tmp")
    tmp.write_text(json.dumps(lista, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE_LISTA_DA_CERCARE)


def comando_ricerca(o, percorso_programma=None):
    """Comando per aprire Ricerca archivi FITS già compilato con l'oggetto."""
    arg = ["--oggetto", o["nome"], "--coordinate", f"{o['ra']:.6f} {o['dec']:+.6f}"]
    candidati = []
    if percorso_programma:
        candidati.append(Path(percorso_programma))
    w = shutil.which("RicercaArchiviFITS")
    if w:
        candidati.append(Path(w))
    candidati += [Path.home() / ".local" / "bin" / "RicercaArchiviFITS",
                  Path(sys.executable).parent / "RicercaArchiviFITS.exe",
                  _cartella_programma / "ricerca_archivi.py"]
    for c in candidati:
        if c.is_file():
            if c.suffix == ".py":
                return [sys.executable, str(c)] + arg
            return [str(c)] + arg
    return None


# =============================================================================
# FINESTRA
# =============================================================================
class Casella(ttk.Button):
    """Casella sì/no grande: ☑ / ☐ con il testo, si clicca su tutta la riga."""

    def __init__(self, master, testo, variabile, comando=None):
        self.var, self.testo, self.comando = variabile, testo, comando
        super().__init__(master, style="Casella.TButton", command=self._cambia)
        self.var.trace_add("write", lambda *a: self._aggiorna())
        self._aggiorna()

    def _cambia(self):
        self.var.set(not self.var.get())
        if self.comando:
            self.comando()

    def _aggiorna(self):
        self.configure(text=("☑  " if self.var.get() else "☐  ") + self.testo)


class App(tk.Tk):
    FONT_DI_SISTEMA = ("TkDefaultFont", "TkTextFont", "TkFixedFont", "TkMenuFont", "TkHeadingFont",
                       "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont")

    def __init__(self):
        super().__init__()
        self.title(f"{NOME_PROGRAMMA} {VERSIONE}  —  {COPYRIGHT}")
        self.geometry("1366x800")
        self.minsize(1000, 600)
        try:
            self.state("zoomed")
        except tk.TclError:
            try:
                self.attributes("-zoomed", True)
            except tk.TclError:
                pass
        self.cfg = carica_config()
        self.zoom = min(max(float(self.cfg.get("zoom", ZOOM_PREDEFINITO)), ZOOM_MIN), ZOOM_MAX)
        self.cartella = Path(self.cfg.get("cartella") or cartella_predefinita())
        self.oggetti, self.risultati = [], []
        self.pagina, self.selezionato = 0, None
        self.livello_min = int(self.cfg.get("miniature", 1))
        self.cache = {}                    # (id, lato) -> PhotoImage
        self.coda = queue.Queue()
        self.ferma = threading.Event()
        self.scaricando = False
        self.occupato = False
        self._timer = None
        self._prepara_stile()
        self._costruisci()
        self._applica_zoom()
        for t in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            self.bind_all(t, lambda e: self._cambia_zoom(+ZOOM_PASSO))
        for t in ("<Control-minus>", "<Control-KP_Subtract>"):
            self.bind_all(t, lambda e: self._cambia_zoom(-ZOOM_PASSO))
        self.bind_all("<Control-0>", lambda e: self._cambia_zoom(None))
        self.protocol("WM_DELETE_WINDOW", self._chiudi)
        self.after(100, self._controlla_coda)
        self.after(200, self._carica)

    # ---------------------------------------------------------------- stile
    def _prepara_stile(self):
        self._font_base = {}
        for n in self.FONT_DI_SISTEMA:
            try:
                self._font_base[n] = tkfont.nametofont(n).cget("size") or 10
            except tk.TclError:
                pass
        fam = tkfont.nametofont("TkDefaultFont").actual()["family"]
        self.f_titolo = tkfont.Font(family=fam, weight="bold")
        self.f_grassetto = tkfont.Font(family=fam, weight="bold")
        self.f_nota = tkfont.Font(family=fam, slant="italic")
        self.st = ttk.Style(self)
        try:
            self.st.theme_use("clam")
        except tk.TclError:
            pass
        self.option_add("*TCombobox*Listbox.font", "TkDefaultFont")

    def _applica_zoom(self):
        z = self.zoom
        sc = lambda b, f: (-1 if b < 0 else 1) * max(1, round(abs(b) * f))
        for n, b in self._font_base.items():
            tkfont.nametofont(n).configure(size=sc(b, z))
        b = self._font_base.get("TkDefaultFont", 10)
        self.f_titolo.configure(size=sc(b, 1.35 * z))
        self.f_grassetto.configure(size=sc(b, 1.05 * z))
        self.f_nota.configure(size=sc(b, 0.92 * z))
        p = lambda v: max(1, round(v * z))
        s = self.st
        s.configure("TButton", padding=(p(8), p(5)))
        s.configure("Grande.TButton", font=self.f_grassetto, padding=(p(12), p(7)))
        s.configure("Titolo.TLabel", font=self.f_titolo)
        s.configure("Campo.TLabel", font=self.f_grassetto)
        s.configure("Nota.TLabel", font=self.f_nota, foreground="#555555")
        s.configure("Casella.TButton", anchor="w", padding=(p(4), p(2)), relief="flat")
        s.configure("TCombobox", padding=p(4), arrowsize=p(20))
        s.configure("TEntry", padding=p(4))
        for o in ("Vertical", "Horizontal"):
            s.configure(f"{o}.TScrollbar", arrowsize=p(22), width=p(22))
        s.configure("TProgressbar", thickness=p(16))
        if hasattr(self, "dx"):
            self._larghezza_scheda()
        self.cache.clear()
        if hasattr(self, "griglia"):
            self.after(50, self._disegna_griglia)
            self.after(60, self._mostra_scheda)

    def _cambia_zoom(self, d):
        self.zoom = ZOOM_PREDEFINITO if d is None else min(max(round(self.zoom + d, 2), ZOOM_MIN), ZOOM_MAX)
        self.cfg["zoom"] = self.zoom
        salva_config(self.cfg)
        self._applica_zoom()
        return "break"

    # ---------------------------------------------------------------- layout
    def _costruisci(self):
        mb = tk.Menu(self, tearoff=0)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label="Scegli la cartella del database…", command=self._scegli_cartella)
        m.add_command(label="Apri la cartella del database", command=self._apri_cartella)
        m.add_separator()
        m.add_command(label="Esci", accelerator="Ctrl+Q", command=self._chiudi)
        mb.add_cascade(label="File", menu=m)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label="1. Crea / aggiorna l'elenco degli oggetti", command=self._crea_db)
        m.add_command(label="2. Scarica le foto (riprende da dove si era fermato)", command=self._scarica_foto)
        m.add_command(label="Ferma il download delle foto", command=self._ferma)
        m.add_command(label="Controlla le foto scaricate (toglie quelle incomplete)", command=self._controlla_foto)
        m.add_separator()
        m.add_command(label="Prova i servizi in rete", command=self._prova_rete)
        mb.add_cascade(label="Database", menu=m)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label="Ingrandisci il testo", accelerator="Ctrl +", command=lambda: self._cambia_zoom(+ZOOM_PASSO))
        m.add_command(label="Riduci il testo", accelerator="Ctrl −", command=lambda: self._cambia_zoom(-ZOOM_PASSO))
        m.add_command(label="Testo normale", accelerator="Ctrl 0", command=lambda: self._cambia_zoom(None))
        m.add_separator()
        m.add_command(label="Programma Ricerca archivi FITS…", command=self._scegli_programma_ricerca)
        mb.add_cascade(label="Opzioni", menu=m)
        m = tk.Menu(mb, tearoff=0)
        m.add_command(label=f"Informazioni su {NOME_PROGRAMMA}…", command=self._informazioni)
        mb.add_cascade(label="Informazioni", menu=m)
        self.config(menu=mb)
        self.bind_all("<Control-q>", lambda e: self._chiudi())

        # barra di ricerca
        alto = ttk.Frame(self, padding=(10, 8, 10, 4))
        alto.pack(fill=tk.X)
        ttk.Label(alto, text="🔎 Cerca:", style="Campo.TLabel").pack(side=tk.LEFT)
        self.var_testo = tk.StringVar()
        e = ttk.Entry(alto, textvariable=self.var_testo, width=30)
        e.pack(side=tk.LEFT, padx=6)
        e.bind("<KeyRelease>", lambda ev: self._aggiorna_presto())
        ttk.Button(alto, text="✖", width=3, command=lambda: (self.var_testo.set(""), self._aggiorna())).pack(side=tk.LEFT)
        ttk.Label(alto, text="nome, numero o nome comune (es. M 16, NGC 346, Eagle, Andromeda, Pilastri)",
                  style="Nota.TLabel").pack(side=tk.LEFT, padx=8)
        ttk.Label(alto, text="Ordina per:", style="Campo.TLabel").pack(side=tk.LEFT, padx=(16, 4))
        self.var_ordine = tk.StringVar(value=self.cfg.get("ordine", "importanza"))
        cb = ttk.Combobox(alto, textvariable=self.var_ordine, state="readonly", width=16,
                          values=["importanza", "nome", "magnitudine", "dimensione", "ascensione retta"])
        cb.pack(side=tk.LEFT)
        cb.bind("<<ComboboxSelected>>", lambda ev: self._aggiorna())

        # --- barra di stato
        bas = ttk.Frame(self, padding=(10, 2, 10, 6))
        bas.pack(side=tk.BOTTOM, fill=tk.X)
        ttk.Label(bas, text=f"{NOME_PROGRAMMA} {VERSIONE}  ·  {COPYRIGHT}", style="Nota.TLabel").pack(side=tk.RIGHT)
        self.lbl_stato = ttk.Label(bas, text="")
        self.lbl_stato.pack(side=tk.LEFT)
        self.prog = ttk.Progressbar(bas, mode="determinate", maximum=1000, length=300)
        self.prog.pack(side=tk.LEFT, padx=10)

        corpo = ttk.Frame(self)
        corpo.pack(fill=tk.BOTH, expand=True)
        # --- filtri (scorrevoli), a sinistra
        sx = ttk.Frame(corpo)
        sx.pack(side=tk.LEFT, fill=tk.Y)
        cv = tk.Canvas(sx, highlightthickness=0, width=310)
        sb = ttk.Scrollbar(sx, orient=tk.VERTICAL, command=cv.yview)
        self.filtri = ttk.Frame(cv, padding=(8, 4))
        fin = cv.create_window((0, 0), window=self.filtri, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        self.filtri.bind("<Configure>", lambda e: (cv.configure(scrollregion=cv.bbox("all")),
                                                    cv.configure(width=self.filtri.winfo_reqwidth())))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(fin, width=e.width))
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._cv_filtri = cv
        self._costruisci_filtri(self.filtri)
        # --- scheda, a destra (larghezza fissa: circa un terzo della finestra)
        dx = ttk.Frame(corpo, padding=(8, 0, 8, 0), width=440)
        dx.pack(side=tk.RIGHT, fill=tk.Y)
        dx.pack_propagate(False)
        self.dx = dx
        self.bind("<Configure>", lambda e: self._larghezza_scheda() if e.widget is self else None)
        # --- griglia, al centro
        cen = ttk.Frame(corpo, padding=(6, 0))
        cen.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        rt = ttk.Frame(cen)
        rt.pack(fill=tk.X)
        self.lbl_conteggio = ttk.Label(rt, text="", style="Campo.TLabel")
        self.lbl_conteggio.pack(side=tk.LEFT)
        fz = ttk.Frame(rt)
        fz.pack(side=tk.RIGHT)
        ttk.Label(fz, text="Miniature", style="Campo.TLabel").pack(side=tk.LEFT, padx=4)
        ttk.Button(fz, text="−", width=2, style="Grande.TButton", command=lambda: self._liv_min(-1)).pack(side=tk.LEFT)
        ttk.Button(fz, text="+", width=2, style="Grande.TButton", command=lambda: self._liv_min(+1)).pack(side=tk.LEFT, padx=(2, 0))
        nav = ttk.Frame(cen)
        nav.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 2))
        ttk.Button(nav, text="◀  Pagina precedente", style="Grande.TButton", command=lambda: self._vai_pagina(-1)).pack(side=tk.LEFT)
        ttk.Button(nav, text="Pagina successiva  ▶", style="Grande.TButton", command=lambda: self._vai_pagina(+1)).pack(side=tk.LEFT, padx=6)
        self.lbl_pagina = ttk.Label(nav, text="")
        self.lbl_pagina.pack(side=tk.LEFT, padx=8)
        self.griglia = tk.Canvas(cen, background="#14161c", highlightthickness=0)
        self.griglia.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        self.griglia.bind("<Configure>", lambda e: self._disegna_presto())
        self.griglia.bind("<Button-1>", self._clic_griglia)
        self.griglia.bind("<Double-Button-1>", lambda e: self._cerca_fits())
        for ev, d in (("<Button-4>", -1), ("<Button-5>", 1)):
            self.griglia.bind(ev, lambda e, d=d: self._vai_pagina(d))
        self.griglia.bind("<MouseWheel>", lambda e: self._vai_pagina(-1 if e.delta > 0 else 1))
        self.lbl_foto = tk.Label(dx, background="#14161c")
        self.lbl_foto.pack(fill=tk.X)
        self.lbl_nome = ttk.Label(dx, text="", style="Titolo.TLabel", wraplength=420)
        self.lbl_nome.pack(fill=tk.X, pady=(6, 0))
        self.txt_scheda = tk.Text(dx, height=6, wrap="word", relief="flat", font="TkDefaultFont",
                                  background=self.st.lookup("TFrame", "background") or "#dcdad5", cursor="arrow")
        self.txt_scheda.pack(fill=tk.BOTH, expand=True, pady=(4, 4))
        self.txt_scheda.tag_configure("b", font=self.f_grassetto)
        bb = ttk.Frame(dx)
        bb.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 6), before=self.txt_scheda)
        self.btn_lista = ttk.Button(bb, text="⭐  Aggiungi alla lista da cercare", style="Grande.TButton",
                                    command=self._commuta_lista)
        self.btn_lista.pack(fill=tk.X)
        ttk.Button(bb, text="🔍  Cerca i FITS ora (Ricerca archivi)", style="Grande.TButton",
                   command=self._cerca_fits).pack(fill=tk.X, pady=(4, 0))
        r2 = ttk.Frame(bb)
        r2.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(r2, text="📋 Coordinate", command=self._copia).pack(side=tk.LEFT, expand=True, fill=tk.X)
        ttk.Button(r2, text="🌐 Wikipedia", command=self._wikipedia).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=4)
        ttk.Button(r2, text="↻ Foto", command=self._riscarica).pack(side=tk.LEFT, expand=True, fill=tk.X)

    def _larghezza_scheda(self):
        w = max(320, min(int(self.winfo_width() * 0.30), int(620 * self.zoom / 1.4)))
        if abs(int(self.dx.cget("width")) - w) > 4:
            self.dx.configure(width=w)
            self.lbl_nome.configure(wraplength=w - 20)
            if self.selezionato is not None:
                self.after(80, self._mostra_scheda)

    def _costruisci_filtri(self, f):
        sel = self.cfg.get("filtri", {})
        ttk.Label(f, text="Cataloghi", style="Campo.TLabel").pack(anchor="w")
        self.var_cat = {}
        for c in CATALOGHI:
            v = tk.BooleanVar(value=sel.get("cat", {}).get(c, True))
            Casella(f, c, v, self._aggiorna).pack(fill=tk.X)
            self.var_cat[c] = v
        ttk.Label(f, text="Tipo", style="Campo.TLabel").pack(anchor="w", pady=(10, 0))
        rr = ttk.Frame(f)
        rr.pack(fill=tk.X)
        ttk.Button(rr, text="Tutti", command=lambda: self._tutti_tipi(True)).pack(side=tk.LEFT)
        ttk.Button(rr, text="Nessuno", command=lambda: self._tutti_tipi(False)).pack(side=tk.LEFT, padx=4)
        self.var_gruppi = {}
        for g in GRUPPI:
            v = tk.BooleanVar(value=sel.get("gruppi", {}).get(g, True))
            Casella(f, g, v, self._aggiorna).pack(fill=tk.X)
            self.var_gruppi[g] = v
        ttk.Label(f, text="Costellazione", style="Campo.TLabel").pack(anchor="w", pady=(10, 0))
        self.var_cost = tk.StringVar(value="Tutte")
        self.cb_cost = ttk.Combobox(f, textvariable=self.var_cost, state="readonly", values=["Tutte"])
        self.cb_cost.pack(fill=tk.X)
        self.cb_cost.bind("<<ComboboxSelected>>", lambda e: self._aggiorna())
        ttk.Label(f, text="Magnitudine massima", style="Campo.TLabel").pack(anchor="w", pady=(10, 0))
        self.var_mag = tk.DoubleVar(value=sel.get("mag", 20.0))
        self.lbl_mag = ttk.Label(f, text="")
        self.lbl_mag.pack(anchor="w")
        tk.Scale(f, from_=2, to=20, resolution=0.5, orient=tk.HORIZONTAL, variable=self.var_mag, showvalue=False,
                 command=lambda v: self._aggiorna_presto(), width=22, sliderlength=34).pack(fill=tk.X)
        self.var_senza_mag = tk.BooleanVar(value=sel.get("senza_mag", True))
        Casella(f, "Includi quelli senza magnitudine", self.var_senza_mag, self._aggiorna).pack(fill=tk.X)
        ttk.Label(f, text="Dimensione minima (′)", style="Campo.TLabel").pack(anchor="w", pady=(10, 0))
        self.var_dim = tk.DoubleVar(value=sel.get("dim", 0.0))
        self.lbl_dim = ttk.Label(f, text="")
        self.lbl_dim.pack(anchor="w")
        tk.Scale(f, from_=0, to=60, resolution=0.5, orient=tk.HORIZONTAL, variable=self.var_dim, showvalue=False,
                 command=lambda v: self._aggiorna_presto(), width=22, sliderlength=34).pack(fill=tk.X)
        ttk.Label(f, text="Altro", style="Campo.TLabel").pack(anchor="w", pady=(10, 0))
        self.var_foto = tk.BooleanVar(value=sel.get("solo_foto", False))
        Casella(f, "Solo con la foto", self.var_foto, self._aggiorna).pack(fill=tk.X)
        self.var_solo_lista = tk.BooleanVar(value=False)
        Casella(f, "Solo quelli ⭐ da cercare", self.var_solo_lista, self._aggiorna).pack(fill=tk.X)
        ttk.Button(f, text="↺ Azzera i filtri", command=self._azzera_filtri).pack(fill=tk.X, pady=(12, 4))

    def _tutti_tipi(self, v):
        for x in self.var_gruppi.values():
            x.set(v)
        self._aggiorna()

    def _azzera_filtri(self):
        for x in list(self.var_cat.values()) + list(self.var_gruppi.values()):
            x.set(True)
        self.var_cost.set("Tutte")
        self.var_mag.set(20.0)
        self.var_dim.set(0.0)
        self.var_senza_mag.set(True)
        self.var_foto.set(False)
        self.var_solo_lista.set(False)
        self.var_testo.set("")
        self._aggiorna()

    # ---------------------------------------------------------------- dati
    def _carica(self):
        self.oggetti = carica_database(self.cartella)
        cost = sorted({o["costellazione"] for o in self.oggetti if o.get("costellazione")})
        self.cb_cost.configure(values=["Tutte"] + cost)
        if not self.oggetti:
            self.lbl_stato.configure(text=f"Nessun database in {self.cartella}. Menu Database → 1. Crea l'elenco "
                                          f"degli oggetti, poi 2. Scarica le foto.")
        else:
            n_foto = sum(1 for o in self.oggetti if o["ha_foto"])
            self.lbl_stato.configure(text=f"{len(self.oggetti)} oggetti, {n_foto} con foto  ·  {self.cartella}")
        self._aggiorna()

    def _aggiorna_presto(self):
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(250, self._aggiorna)

    def _aggiorna(self):
        self._timer = None
        mag = float(self.var_mag.get())
        self.lbl_mag.configure(text="tutte" if mag >= 20 else f"fino a {mag:g}")
        dim = float(self.var_dim.get())
        self.lbl_dim.configure(text="qualsiasi" if dim <= 0 else f"almeno {dim:g}′")
        self.lista = leggi_lista()
        nomi_lista = {x["nome"] for x in self.lista}
        self.risultati = filtra(
            self.oggetti, self.var_testo.get(),
            cataloghi={c for c, v in self.var_cat.items() if v.get()},
            gruppi={g for g, v in self.var_gruppi.items() if v.get()},
            costellazione="" if self.var_cost.get() == "Tutte" else self.var_cost.get(),
            mag_max=None if mag >= 20 else mag, senza_mag=self.var_senza_mag.get(), dim_min=dim,
            solo_foto=self.var_foto.get(), solo_lista=self.var_solo_lista.get(), nomi_lista=nomi_lista,
            ordine=self.var_ordine.get())
        self.cfg["filtri"] = {"cat": {c: v.get() for c, v in self.var_cat.items()},
                              "gruppi": {g: v.get() for g, v in self.var_gruppi.items()},
                              "mag": mag, "dim": dim, "senza_mag": self.var_senza_mag.get(),
                              "solo_foto": self.var_foto.get()}
        self.cfg["ordine"] = self.var_ordine.get()
        salva_config(self.cfg)
        self.pagina = 0
        self.lbl_conteggio.configure(text=f"{len(self.risultati)} oggetti trovati" if self.oggetti else "")
        self._disegna_griglia()

    # ---------------------------------------------------------------- griglia
    def _lato(self):
        return int(LATI_MINIATURA[min(max(self.livello_min, 0), len(LATI_MINIATURA) - 1)] * self.zoom / 1.4)

    def _liv_min(self, d):
        self.livello_min = min(max(self.livello_min + d, 0), len(LATI_MINIATURA) - 1)
        self.cfg["miniature"] = self.livello_min
        salva_config(self.cfg)
        self.pagina = 0
        self._disegna_griglia()

    def _disposizione(self):
        W, H = max(self.griglia.winfo_width(), 100), max(self.griglia.winfo_height(), 100)
        lato = self._lato()
        alt_testo = int(tkfont.nametofont("TkDefaultFont").metrics("linespace") * 2.2)
        cella_w, cella_h = lato + 12, lato + alt_testo + 12
        ncol, nrig = max(1, W // cella_w), max(1, H // cella_h)
        return ncol, nrig, lato, cella_w, cella_h

    def _per_pagina(self):
        ncol, nrig, *_ = self._disposizione()
        return ncol * nrig

    def _vai_pagina(self, d):
        n = self._per_pagina()
        tot = max(1, math.ceil(len(self.risultati) / n))
        self.pagina = min(max(self.pagina + d, 0), tot - 1)
        self._disegna_griglia()

    def _disegna_presto(self):
        if getattr(self, "_t_dis", None):
            self.after_cancel(self._t_dis)
        self._t_dis = self.after(120, self._disegna_griglia)

    def miniatura(self, o, lato):
        k = (o["id"], lato)
        if k in self.cache:
            return self.cache[k]
        p = self.cartella / CARTELLA_FOTO / f"{o['id']}.jpg"
        if not p.exists():
            return None
        try:
            from PIL import Image, ImageTk
            im = Image.open(p)
            im.draft("RGB", (lato, lato))
            im = im.convert("RGB")
            im.thumbnail((lato, lato), Image.LANCZOS)
            ph = ImageTk.PhotoImage(im)
        except Exception:
            return None
        if len(self.cache) > 800:
            self.cache.clear()
        self.cache[k] = ph
        return ph

    def _disegna_griglia(self):
        self._t_dis = None
        g = self.griglia
        g.delete("all")
        self._celle = []
        if not self.oggetti:
            g.create_text(20, 20, anchor="nw", fill="#dddddd", font=self.f_titolo, width=max(200, g.winfo_width() - 40),
                          text="Il database non c'è ancora.\n\nMenu Database →\n  1. Crea / aggiorna l'elenco degli oggetti\n"
                               "  2. Scarica le foto\n\nServe Internet solo per questi due passi.")
            self.lbl_pagina.configure(text="")
            return
        ncol, nrig, lato, cw, ch = self._disposizione()
        n = ncol * nrig
        tot = max(1, math.ceil(len(self.risultati) / n))
        self.pagina = min(self.pagina, tot - 1)
        self.lbl_pagina.configure(text=f"pagina {self.pagina + 1} di {tot}")
        lista = {x["nome"] for x in getattr(self, "lista", [])}
        x0 = max(0, (g.winfo_width() - ncol * cw) // 2)
        f_pic = ("TkDefaultFont", max(7, round(8 * self.zoom)))
        for i, o in enumerate(self.risultati[self.pagina * n:(self.pagina + 1) * n]):
            r, c = divmod(i, ncol)
            x, y = x0 + c * cw + 6, r * ch + 6
            ph = self.miniatura(o, lato)
            if ph is not None:
                g.create_image(x + lato // 2, y + lato // 2, image=ph)
            else:
                g.create_rectangle(x, y, x + lato, y + lato, fill="#2a2d36", outline="")
                g.create_text(x + lato // 2, y + lato // 2, text=f"{o['tipo']}\n(foto non\nancora scaricata)",
                              fill="#8a8f9c", justify="center", font=f_pic, width=lato - 8)
            if o is self.selezionato:
                g.create_rectangle(x - 3, y - 3, x + lato + 3, y + lato + 3, outline="#ffcc33", width=3)
            stella = "⭐ " if o["nome"] in lista else ""
            g.create_text(x + lato // 2, y + lato + 4, anchor="n", fill="#ffffff", font=self.f_grassetto,
                          text=f"{stella}{o['nome']}", width=lato + 8)
            sotto = (o.get("nomi_comuni") or "").split(",")[0] or o["tipo"]
            g.create_text(x + lato // 2, y + lato + 4 + tkfont.nametofont("TkDefaultFont").metrics("linespace") + 2,
                          anchor="n", fill="#9fb3cc", font=f_pic, text=sotto[:40], width=lato + 8)
            self._celle.append((x, y, x + lato, y + ch - 12, o))

    def _clic_griglia(self, e):
        for x0, y0, x1, y1, o in getattr(self, "_celle", []):
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                self.selezionato = o
                self._disegna_griglia()
                self._mostra_scheda()
                return

    # ---------------------------------------------------------------- scheda
    def _mostra_scheda(self):
        o = self.selezionato
        t = self.txt_scheda
        t.configure(state="normal")
        t.delete("1.0", tk.END)
        if o is None:
            self.lbl_nome.configure(text="Clicca su un oggetto")
            self.lbl_foto.configure(image="", text="")
            t.insert(tk.END, "La scheda mostra foto grande, tipo, coordinate e dimensioni.\n"
                             "Doppio clic su una miniatura = cerca subito i FITS.")
            t.configure(state="disabled")
            return
        larg = max(240, int(self.dx.cget("width")) - 20)
        larg = min(larg, max(220, int(self.winfo_height() * 0.42)))
        ph = self.miniatura(o, larg)
        self._foto_grande = ph
        self.lbl_foto.configure(image=ph if ph else "", text="" if ph else "\n\nFoto non ancora scaricata\n\n",
                                fg="#9fb3cc", font=self.f_grassetto)
        self.lbl_nome.configure(text=o["nome"], wraplength=max(200, larg))
        righe = [("Altri nomi", o.get("altri_nomi")), ("Nomi comuni", o.get("nomi_comuni")),
                 ("Tipo", o["tipo"]), ("Costellazione", o.get("costellazione")),
                 ("Ascensione retta", f"{formatta_ra(o['ra'])}   ({o['ra']:.5f}°)"),
                 ("Declinazione", f"{formatta_dec(o['dec'])}   ({o['dec']:+.5f}°)"),
                 ("Dimensione", f"{o['dimensione']:.1f}′" if o.get("dimensione") else None),
                 ("Magnitudine", f"{o['magnitudine']:.1f}" if o.get("magnitudine") is not None else None),
                 ("Catalogo", f"{o['catalogo']}  (dati: {o.get('fonte_dati')})"),
                 ("Foto", f"{o['fonte_foto']}, campo {o['campo_foto'] * 60:.0f}′" if o.get("fonte_foto") and o.get("campo_foto")
                  else ("scaricata" if o.get("ha_foto") else "non ancora scaricata"))]
        for k, v in righe:
            if v:
                t.insert(tk.END, f"{k}: ", "b")
                t.insert(tk.END, f"{v}\n")
        t.configure(state="disabled")
        nella = any(x["nome"] == o["nome"] for x in leggi_lista())
        self.btn_lista.configure(text="⭐  Togli dalla lista da cercare" if nella else "⭐  Aggiungi alla lista da cercare")

    def _commuta_lista(self):
        o = self.selezionato
        if not o:
            return
        lista = leggi_lista()
        if any(x["nome"] == o["nome"] for x in lista):
            lista = [x for x in lista if x["nome"] != o["nome"]]
            self.lbl_stato.configure(text=f"{o['nome']} tolto dalla lista da cercare")
        else:
            lista.append({"nome": o["nome"], "ra": round(o["ra"], 6), "dec": round(o["dec"], 6),
                          "tipo": o["tipo"], "aggiunto": datetime.now().strftime("%Y-%m-%d %H:%M")})
            self.lbl_stato.configure(text=f"⭐ {o['nome']} aggiunto: lo trovi in Ricerca archivi FITS, tendina «Da cercare»")
        try:
            scrivi_lista(lista)
        except OSError as e:
            messagebox.showerror("Lista", f"Non riesco a salvare la lista: {e}")
        self.lista = lista
        self._mostra_scheda()
        self._disegna_griglia()

    def _cerca_fits(self):
        o = self.selezionato
        if not o:
            return
        cmd = comando_ricerca(o, self.cfg.get("programma_ricerca"))
        if not cmd:
            if messagebox.askyesno("Ricerca archivi FITS",
                                   "Non trovo il programma Ricerca archivi FITS.\n\nVuoi indicare dove si trova?"):
                self._scegli_programma_ricerca()
                cmd = comando_ricerca(o, self.cfg.get("programma_ricerca"))
            if not cmd:
                return
        try:
            programma = Path(cmd[1] if cmd[0] == sys.executable else cmd[0])
            subprocess.Popen(cmd, cwd=str(programma.parent))
            self.lbl_stato.configure(text=f"Aperto Ricerca archivi FITS per {o['nome']}")
        except OSError as e:
            messagebox.showerror("Ricerca archivi FITS", f"Avvio non riuscito: {e}")

    def _scegli_programma_ricerca(self):
        p = filedialog.askopenfilename(title="Dov'è il programma Ricerca archivi FITS?",
                                       initialdir=str(Path.home() / ".local" / "bin"))
        if p:
            self.cfg["programma_ricerca"] = p
            salva_config(self.cfg)

    def _copia(self):
        o = self.selezionato
        if o:
            self.clipboard_clear()
            self.clipboard_append(f"{formatta_ra(o['ra'])} {formatta_dec(o['dec'])}".replace("−", "-"))
            self.lbl_stato.configure(text="Coordinate copiate")

    def _wikipedia(self):
        o = self.selezionato
        if o:
            nome = (o.get("nomi_comuni") or "").split(",")[0].strip() or o["nome"]
            webbrowser.open("https://it.wikipedia.org/w/index.php?search=" + urllib.parse.quote(nome))

    def _riscarica(self):
        o = self.selezionato
        if not o:
            return

        def lavoro():
            try:
                fonte, campo = scarica_foto(o, self.cartella)
                self.coda.put(("foto", (o["id"], fonte, campo)))
                self.coda.put(("stato", f"Foto di {o['nome']} scaricata ({fonte})"))
            except Exception as e:
                self.coda.put(("stato", f"Foto di {o['nome']} non scaricata: {str(e)[:200]}"))
        self.lbl_stato.configure(text=f"Scarico la foto di {o['nome']}...")
        threading.Thread(target=lavoro, daemon=True).start()

    # ---------------------------------------------------------------- database
    def _scegli_cartella(self):
        d = filedialog.askdirectory(title="Cartella del database (foto comprese, ~2,5 GB)",
                                    initialdir=str(self.cartella.parent if self.cartella.parent.exists() else Path.home()))
        if d:
            self.cartella = Path(d)
            self.cfg["cartella"] = d
            salva_config(self.cfg)
            self.cache.clear()
            self._carica()

    def _apri_cartella(self):
        self.cartella.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(self.cartella)
            else:
                subprocess.Popen(["xdg-open", str(self.cartella)])
        except Exception:
            pass

    def _crea_db(self):
        if self.occupato:
            return
        if not messagebox.askyesno("Elenco degli oggetti",
                                   f"Creo l'elenco degli oggetti in:\n{self.cartella}\n\n"
                                   f"NGC, IC e Messier sono inclusi nel programma; Sharpless, Barnard, LDN, LBN e "
                                   f"van den Bergh vengono scaricati da VizieR se la rete lo permette (pochi minuti).\n"
                                   f"Le foto già scaricate restano.\n\nProcedo?"):
            return
        self.occupato = True
        self.prog.configure(mode="indeterminate")
        self.prog.start(12)

        def lavoro():
            try:
                n = crea_database(self.cartella, True, lambda m: self.coda.put(("stato", m)))
                self.coda.put(("db_fatto", n))
            except Exception as e:
                self.coda.put(("db_fatto", e))
        threading.Thread(target=lavoro, daemon=True).start()

    def _scarica_foto(self):
        if self.scaricando:
            return
        if not self.oggetti:
            messagebox.showinfo("Foto", "Crea prima l'elenco degli oggetti (Database → 1).")
            return
        mancanti = sorted([o for o in self.oggetti if not o["ha_foto"]], key=lambda o: -o.get("importanza", 0))
        if not mancanti:
            messagebox.showinfo("Foto", "Tutte le foto sono già state scaricate.")
            return
        libero = shutil.disk_usage(self.cartella if self.cartella.exists() else Path.home()).free / 1024**3
        stima = len(mancanti) * 0.19 / 1024 * 1.0
        if not messagebox.askyesno("Scarica le foto",
                                   f"Da scaricare: {len(mancanti)} foto ({PIXEL_FOTO} pixel, a colori).\n"
                                   f"Spazio stimato: circa {stima:.1f} GB (liberi {libero:.0f} GB).\n"
                                   f"Tempo: alcune ore. Puoi fermare quando vuoi e riprendere dopo: "
                                   f"le foto già scaricate restano.\n\n"
                                   f"Prima gli oggetti più importanti (Messier, nomi comuni, più luminosi).\n\nInizio?"):
            return
        self.scaricando = True
        self.ferma.clear()
        self.prog.configure(mode="determinate", value=0)
        tot = len(mancanti)

        def una(o):
            if self.ferma.is_set():
                return
            try:
                fonte, campo = scarica_foto(o, self.cartella)
                self.coda.put(("foto", (o["id"], fonte, campo)))
            except Exception as e:
                self.coda.put(("errore_foto", (o["nome"], str(e))))

        def lavoro():
            t0 = time.time()
            fatte = 0
            with ThreadPoolExecutor(max_workers=DOWNLOAD_PARALLELI) as ex:
                for _ in ex.map(una, mancanti):
                    fatte += 1
                    if fatte % 3 == 0 or fatte == tot:
                        v = fatte / max(1, time.time() - t0)
                        resto = (tot - fatte) / v if v > 0 else 0
                        self.coda.put(("progresso", (fatte, tot, v, resto)))
                    if self.ferma.is_set():
                        break
            self.coda.put(("fine_foto", fatte))
        threading.Thread(target=lavoro, daemon=True).start()

    def _controlla_foto(self):
        if self.scaricando or self.occupato:
            messagebox.showinfo("Controllo", "Aspetta che finisca il download in corso (o fermalo).")
            return
        self.occupato = True
        self.prog.configure(mode="determinate", value=0)

        def lavoro():
            dif = foto_difettose(self.cartella, lambda k, t: self.coda.put(("controllo", (k, t))))
            for ident in dif:
                try:
                    (self.cartella / CARTELLA_FOTO / f"{ident}.jpg").unlink()
                    segna_foto(self.cartella, ident, None, None)
                except (OSError, sqlite3.Error):
                    pass
            self.coda.put(("controllo_fatto", dif))
        self.lbl_stato.configure(text="Controllo delle foto scaricate...")
        threading.Thread(target=lavoro, daemon=True).start()

    def _ferma(self):
        if self.scaricando:
            self.ferma.set()
            self.lbl_stato.configure(text="Fermo il download dopo le foto in corso...")

    def _prova_rete(self):
        def lavoro():
            for r in prova_servizi():
                self.coda.put(("stato", r))
            self.coda.put(("prova_fatta", None))
        self.lbl_stato.configure(text="Provo i servizi in rete (circa un minuto)...")
        self._righe_prova = []
        threading.Thread(target=lavoro, daemon=True).start()

    def _controlla_coda(self):
        try:
            while True:
                tipo, d = self.coda.get_nowait()
                if tipo == "stato":
                    self.lbl_stato.configure(text=d)
                    if hasattr(self, "_righe_prova"):
                        self._righe_prova.append(d)
                elif tipo == "prova_fatta":
                    messagebox.showinfo("Servizi in rete", "\n".join(self._righe_prova))
                    del self._righe_prova
                elif tipo == "db_fatto":
                    self.occupato = False
                    self.prog.stop()
                    self.prog.configure(mode="determinate", value=0)
                    if isinstance(d, Exception):
                        messagebox.showerror("Database", f"Errore: {d}")
                    else:
                        self._carica()
                        messagebox.showinfo("Database", f"Elenco creato: {d} oggetti.\n\n"
                                                        f"Ora: Database → 2. Scarica le foto.")
                elif tipo == "foto":
                    ident, fonte, campo = d
                    try:
                        segna_foto(self.cartella, ident, fonte, campo)
                    except sqlite3.Error:
                        pass
                    for o in self.oggetti:
                        if o["id"] == ident:
                            o.update(ha_foto=True, fonte_foto=fonte, campo_foto=campo)
                            self.cache = {k: v for k, v in self.cache.items() if k[0] != ident}
                            if o is self.selezionato:
                                self._mostra_scheda()
                            break
                elif tipo == "controllo":
                    k, t = d
                    self.prog.configure(value=1000 * k / max(t, 1))
                    self.lbl_stato.configure(text=f"Controllo delle foto: {k}/{t}")
                elif tipo == "controllo_fatto":
                    self.occupato = False
                    self.prog.configure(value=0)
                    self.cache.clear()
                    self._carica()
                    messagebox.showinfo("Controllo delle foto",
                                        f"Foto incomplete trovate e tolte: {len(d)}.\n\n"
                                        + ("Ora usa Database → 2. Scarica le foto: verranno riscaricate "
                                           "da una fonte che le mostra intere." if d else "Tutte le foto sono a posto."))
                elif tipo == "errore_foto":
                    self._errori_foto = getattr(self, "_errori_foto", 0) + 1
                elif tipo == "progresso":
                    fatte, tot, v, resto = d
                    self.prog.configure(value=1000 * fatte / tot)
                    err = getattr(self, "_errori_foto", 0)
                    self.lbl_stato.configure(
                        text=f"Foto {fatte}/{tot}  ·  {v * 60:.0f} al minuto  ·  mancano circa {resto / 3600:.1f} ore"
                             + (f"  ·  {err} non riuscite" if err else ""))
                    if fatte % 30 == 0:
                        self._disegna_griglia()
                elif tipo == "fine_foto":
                    self.scaricando = False
                    err = getattr(self, "_errori_foto", 0)
                    self._errori_foto = 0
                    n_foto = sum(1 for o in self.oggetti if o["ha_foto"])
                    self.lbl_stato.configure(text=f"Download {'fermato' if self.ferma.is_set() else 'finito'}: "
                                                  f"{n_foto}/{len(self.oggetti)} oggetti con foto"
                                                  + (f", {err} non riuscite (riprova più tardi)" if err else ""))
                    self._disegna_griglia()
        except queue.Empty:
            pass
        self.after(150, self._controlla_coda)

    def _informazioni(self):
        messagebox.showinfo(f"Informazioni su {NOME_PROGRAMMA}",
                            f"{NOME_PROGRAMMA} {VERSIONE}\n{COPYRIGHT}\n\n"
                            f"Dati: OpenNGC di Mattia Verga (CC BY-SA 4.0); Sharpless, Barnard, Lynds, "
                            f"van den Bergh dal servizio VizieR (CDS).\n"
                            f"Foto: Digitized Sky Survey (STScI/AURA, Palomar/Caltech, UK Schmidt) tramite "
                            f"NASA SkyView; Pan-STARRS1 (STScI).")

    def _chiudi(self):
        self.ferma.set()
        self.destroy()


# =============================================================================
# PROVE
# =============================================================================
def prova_servizi():
    """Prova in rete: foto (M 16) dalle tre fonti e una copia di VizieR."""
    out = []
    o = {"ra": 274.70071, "dec": -13.80722, "dimensione": 7.0, "gruppo": "Nebulose a emissione"}
    for nome, f in FONTI_FOTO:
        t0 = time.time()
        try:
            dati = f(o["ra"], o["dec"], 0.2, PIXEL_FOTO)
            prova = Path.cwd() / f"prova_foto_{f.__name__.replace('foto_', '')}.jpg"
            try:
                prova.write_bytes(dati)
            except OSError:
                pass
            out.append(f"[ok] {nome}: {len(dati) // 1024} kB, salvata in {prova.name} ({time.time() - t0:.0f} s)")
        except Exception as e:
            out.append(f"[ERRORE] {nome}: {type(e).__name__} {str(e)[:100]} ({time.time() - t0:.0f} s)")
    for cat in CATALOGHI_EXTRA:
        if not cat.get("heasarc"):
            continue
        t0 = time.time()
        try:
            righe = scarica_heasarc(cat)
            ex = oggetti_da_vizier(cat, righe)
            out.append(f"[ok] HEASARC {cat['heasarc']}: {len(ex)} oggetti, es. {ex[0]['nome']} "
                       f"dim {ex[0]['dimensione'] and round(ex[0]['dimensione'], 1)}′ ({time.time() - t0:.0f} s)")
        except Exception as e:
            out.append(f"[ERRORE] HEASARC {cat['heasarc']}: {type(e).__name__} {str(e)[:100]} ({time.time() - t0:.0f} s)")
    for m in MIRROR_VIZIER:
        t0 = time.time()
        try:
            q = {"-source": "VII/20", "-out.max": "3", "-out.all": "", "-out.add": "_RAJ,_DEJ", "-oc.form": "dec"}
            righe = leggi_tsv_vizier(scarica(f"{m}/viz-bin/asu-tsv?" + urllib.parse.urlencode(q), 20).decode("utf-8", "replace"))
            out.append(f"[ok] VizieR {m}: {len(righe)} righe di prova, colonne {list(righe[0])[:6] if righe else []} "
                       f"({time.time() - t0:.0f} s)")
        except Exception as e:
            out.append(f"[ERRORE] VizieR {m}: {type(e).__name__} {str(e)[:80]} ({time.time() - t0:.0f} s)")
    return out


def autotest():
    import tempfile
    print(f"AUTOTEST {NOME_PROGRAMMA} {VERSIONE} - {COPYRIGHT}")
    ok = True

    def v(c, t):
        nonlocal ok
        print(("[ok] " if c else "[ERRORE] ") + t, flush=True)
        ok &= bool(c)

    global FILE_LISTA_DA_CERCARE, FILE_CONFIG
    d = Path(tempfile.mkdtemp(prefix="autotest_atlante_"))
    try:
        ogg = leggi_openngc()
        m16 = next(o for o in ogg if o["nome"] == "M 16")
        v(len(ogg) > 13000 and abs(m16["ra"] - 274.70) < 0.01, f"catalogo OpenNGC: {len(ogg)} oggetti, M 16 trovato")
        v(costellazioni([m16["ra"], 10.6847], [m16["dec"], 41.2690]) == ["Serpens", "Andromeda"],
          "costellazioni (M 16 nel Serpente, M 31 in Andromeda)")
        tsv = "#comment\n_RAJ2000\t_DEJ2000\tSh2\tDiam\n deg\t deg\t \tarcmin\n--------\t--------\t---\t----\n" \
              "274.70\t-13.81\t49\t120\n310.0\t+42.0\t117\t240\n"
        righe = leggi_tsv_vizier(tsv)
        ex = oggetti_da_vizier(CATALOGHI_EXTRA[0], righe)
        v(len(ex) == 2 and ex[0]["nome"] == "Sh2-49" and ex[0]["dimensione"] == 120, "lettura di un catalogo VizieR")
        n = crea_database(d, extra=False, log=lambda m: None)
        tutti = carica_database(d)
        v(n == len(tutti) and n > 13000, f"database SQLite creato ({n} oggetti)")
        r = filtra(tutti, "M16")
        v(r and r[0]["nome"] == "M 16", "ricerca per codice: M16")
        r = filtra(tutti, "eagle")
        v(any(o["nome"] == "M 16" for o in r), "ricerca per nome comune: eagle")
        r = filtra(tutti, "pilastri")
        v(any(o["nome"] == "M 16" for o in r), "ricerca per nome italiano: pilastri")
        r = filtra(tutti, gruppi={"Nebulose planetarie"}, costellazione="Lyra")
        v(any(o["nome"] == "M 57" for o in r), f"filtri tipo + costellazione: {len(r)} planetarie nella Lira")
        r = filtra(tutti, cataloghi={"Messier"}, mag_max=5, senza_mag=False, ordine="magnitudine")
        v(r and all(o["magnitudine"] <= 5 for o in r), f"filtro magnitudine: {len(r)} Messier fino a mag 5")
        v(abs(campo_foto({"dimensione": 30}) - 0.8) < 1e-9 and campo_foto({"dimensione": None}) == 0.25,
          "campo delle foto")
        from PIL import Image
        Image.new("RGB", (800, 800), (40, 60, 90)).save(d / CARTELLA_FOTO / "M_16.jpg", quality=85)
        segna_foto(d, "M_16", "prova", 0.2)
        tutti = carica_database(d)
        v(next(o for o in tutti if o["nome"] == "M 16")["ha_foto"], "foto riconosciuta nel database")
        FILE_LISTA_DA_CERCARE = d / "lista.json"
        scrivi_lista([{"nome": "M 16", "ra": 274.7, "dec": -13.8, "tipo": "nebulosa"}])
        v(leggi_lista()[0]["nome"] == "M 16", "lista 'da cercare' condivisa")
        cmd = comando_ricerca({"nome": "M 16", "ra": 274.7, "dec": -13.8}, d / "nessuno")
        v(cmd is None or "--oggetto" in cmd, f"comando per Ricerca archivi FITS: {cmd[0] if cmd else 'non installato'}")
        FILE_CONFIG = d / "cfg.json"
        salva_config({"cartella": str(d)})
        app = App()
        app.geometry("1280x800+0+0")
        app.update()
        time.sleep(0.5)
        app.update()
        v(len(app.oggetti) == n and len(app.risultati) > 0, f"finestra: {len(app.risultati)} oggetti nella griglia")
        app.var_testo.set("M 16")
        app._aggiorna()
        app.update()
        app.selezionato = app.risultati[0]
        app._mostra_scheda()
        app.update()
        v(app.lbl_nome.cget("text") == "M 16" and app._foto_grande is not None, "scheda con foto")
        app._commuta_lista()
        v(any(x["nome"] == "M 16" for x in leggi_lista()) is False, "togli dalla lista dalla scheda")
        app._liv_min(+2)
        app.update()
        menu = app.nametowidget(app.cget("menu"))
        voci = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) == "cascade"]
        v(voci == ["File", "Database", "Opzioni", "Informazioni"], f"menu: {' / '.join(voci)}")
        app.destroy()
    except Exception:
        traceback.print_exc()
        ok = False
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("AUTOTEST SUPERATO" if ok else "AUTOTEST FALLITO")
    return 0 if ok else 1


def diagnostica():
    print(f"DIAGNOSTICA {NOME_PROGRAMMA} - {datetime.now():%Y-%m-%d %H:%M}")
    for r in prova_servizi():
        print(r, flush=True)
    return 0


def _uscita_testo(nome):
    if sys.stdout is None or not hasattr(sys.stdout, "write"):
        sys.stdout = sys.stderr = open(Path.cwd() / f"{nome}_risultato.txt", "w", encoding="utf-8", buffering=1)


def main():
    if "--autotest" in sys.argv:
        _uscita_testo("autotest")
        sys.exit(autotest())
    if "--diagnostica" in sys.argv:
        _uscita_testo("diagnostica")
        sys.exit(diagnostica())
    if getattr(sys, "frozen", False) or sys.stderr is None:
        try:
            log = open(Path.home() / ".atlante_celeste.log", "a", encoding="utf-8", buffering=1)
            log.write(f"\n--- avvio {datetime.now():%Y-%m-%d %H:%M:%S} ---\n")
            sys.stdout = sys.stderr = log
        except OSError:
            sys.stdout = sys.stderr = open(os.devnull, "w")
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App().mainloop()


if __name__ == "__main__":
    main()
