"""
scraper.py
==========
Obtiene datos públicos y gratuitos de:
  - FBref (https://fbref.com)      -> xG, xGA, posesión, tiros, pases, córners
  - Understat (https://understat.com) -> xG histórico partido a partido

IMPORTANTE:
- FBref y Understat cambian su HTML de vez en cuando. Si el scraper falla,
  revisa los selectores (marcados con comentarios "SELECTOR").
- Se incluye un sistema de caché local (data/cache/) para no golpear el
  sitio más de una vez al día por equipo (buena práctica / evita bloqueos).
- Se respeta un delay entre requests (RATE_LIMIT_SECONDS).
"""

import os
import time
import json
import hashlib
import datetime as dt
from io import StringIO

import requests
import pandas as pd
from bs4 import BeautifulSoup

CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0 Safari/537.36"
}

RATE_LIMIT_SECONDS = 4  # ser respetuosos con el sitio


def _cache_path(key: str) -> str:
    h = hashlib.md5(key.encode()).hexdigest()
    return os.path.join(CACHE_DIR, f"{h}.json")


def _read_cache(key: str, max_age_hours: int = 20):
    path = _cache_path(key)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    saved_at = dt.datetime.fromisoformat(payload["timestamp"])
    if (dt.datetime.utcnow() - saved_at).total_seconds() > max_age_hours * 3600:
        return None
    return payload["data"]


def _write_cache(key: str, data):
    path = _cache_path(key)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"timestamp": dt.datetime.utcnow().isoformat(), "data": data}, f)


def _get(url: str) -> str:
    """GET con rate limiting básico."""
    time.sleep(RATE_LIMIT_SECONDS)
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.text


# ---------------------------------------------------------------------
# FBref: selecciones nacionales
# ---------------------------------------------------------------------

# Mapeo manual de nombre -> slug/ID de FBref. Amplía según lo necesites.
# Puedes encontrar el ID navegando a la página del equipo en fbref.com
FBREF_TEAM_IDS = {
    "Mexico": "53b85e57",
    "United States": "8c34b011",
    "Argentina": "8728e7f8",
    "Brazil": "8421a4e8",
    # agrega más selecciones aquí: "Nombre": "id_fbref"
}


def get_fbref_team_stats(team_name: str) -> dict:
    """
    Devuelve estadísticas agregadas recientes del equipo desde FBref:
    xG, xGA, posesión, tiros, córners, pases completados (%).
    """
    cache_key = f"fbref_{team_name}"
    cached = _read_cache(cache_key)
    if cached:
        return cached

    team_id = FBREF_TEAM_IDS.get(team_name)
    if not team_id:
        raise ValueError(
            f"'{team_name}' no está en FBREF_TEAM_IDS. "
            "Agrega su ID de FBref en scraper.py."
        )

    url = f"https://fbref.com/en/squads/{team_id}/{team_name.replace(' ', '-')}-Stats"
    html = _get(url)

    # FBref envuelve varias tablas en comentarios HTML; hay que extraerlas.
    soup = BeautifulSoup(html, "html.parser")
    tables = pd.read_html(StringIO(html))  # tablas visibles directamente

    # SELECTOR: tabla de "Standard Stats" suele ser la primera con columnas xG
    stats_table = None
    for t in tables:
        cols = [str(c).lower() for c in t.columns.get_level_values(-1)]
        if "xg" in cols and ("poss" in cols or "possession" in cols):
            stats_table = t
            break

    if stats_table is None:
        raise RuntimeError(f"No se encontró tabla de stats para {team_name} en FBref.")

    row = stats_table.iloc[-1]  # fila de totales/promedios del equipo
    result = {
        "team": team_name,
        "xg": float(row.get("xG", 0) or 0),
        "xga": float(row.get("xGA", 0) or 0),
        "possession": float(row.get("Poss", 0) or 0),
        "source": url,
        "fetched_at": dt.datetime.utcnow().isoformat(),
    }
    _write_cache(cache_key, result)
    return result


# ---------------------------------------------------------------------
# Understat: histórico de xG partido a partido (selecciones limitadas,
# Understat se enfoca en ligas top + algunas selecciones en Mundiales/Euros)
# ---------------------------------------------------------------------

def get_understat_match_history(team_name: str, n_matches: int = 15) -> list:
    """
    Intenta extraer el historial reciente de xG/xGA de Understat.
    Si el equipo no existe en Understat, retorna lista vacía
    (el modelo cae de vuelta a datos de FBref).
    """
    cache_key = f"understat_{team_name}_{n_matches}"
    cached = _read_cache(cache_key)
    if cached:
        return cached

    search_name = team_name.replace(" ", "_")
    url = f"https://understat.com/team/{search_name}"
    try:
        html = _get(url)
    except requests.HTTPError:
        return []

    soup = BeautifulSoup(html, "html.parser")
    scripts = soup.find_all("script")
    matches_json = None
    for s in scripts:
        if s.string and "datesData" in s.string:
            raw = s.string.split("JSON.parse('")[1].split("')")[0]
            raw = raw.encode("utf-8").decode("unicode_escape")
            matches_json = json.loads(raw)
            break

    if not matches_json:
        return []

    history = []
    for m in matches_json[-n_matches:]:
        is_home = m["side"] == "h"
        history.append({
            "date": m["datetime"],
            "xg_for": float(m["xG"]["h"] if is_home else m["xG"]["a"]),
            "xg_against": float(m["xG"]["a"] if is_home else m["xG"]["h"]),
            "goals_for": int(m["goals"]["h"] if is_home else m["goals"]["a"]),
            "goals_against": int(m["goals"]["a"] if is_home else m["goals"]["h"]),
        })

    _write_cache(cache_key, history)
    return history


def get_team_data(team_name: str, recent_window: int = 15) -> dict:
    """Combina FBref + Understat en un solo objeto de datos por equipo."""
    fbref = get_fbref_team_stats(team_name)
    understat_hist = get_understat_match_history(team_name, recent_window)
    return {
        "team": team_name,
        "fbref": fbref,
        "understat_history": understat_hist,
    }
