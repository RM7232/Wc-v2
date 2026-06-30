"""
elo.py
======
Sistema Elo de selecciones nacionales, basado en el método de
World Football Elo Ratings (eloratings.net) — el estándar usado
para comparar selecciones (no existe Elo oficial de FIFA tan preciso
como este).

Funciones:
  - get_elo_rating(team): scrapea el rating Elo actual del equipo.
  - elo_win_probability(elo_home, elo_away, neutral): probabilidad
    1X2 según la fórmula logística estándar de Elo de fútbol.
  - blend_with_poisson(): combina la probabilidad Elo con la del
    modelo Dixon-Coles/Monte Carlo (promedio ponderado configurable).

La fórmula de probabilidad Elo de fútbol (no es el Elo de ajedrez puro,
incluye el ajuste de "goal difference" y ventaja de local que usa
eloratings.net):

  dr = elo_home - elo_away + home_advantage
  We = 1 / (10^(-dr/400) + 1)   -> probabilidad de "no perder" ponderada

Para descomponerlo en 1X2 usamos una aproximación estándar (Hvattum &
Arntzen) que reparte el resultado en victoria/empate/derrota a partir
de We.
"""

import datetime as dt
import json
import os
import re

import requests
from bs4 import BeautifulSoup

CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "cache")
os.makedirs(CACHE_DIR, exist_ok=True)
ELO_CACHE_FILE = os.path.join(CACHE_DIR, "elo_ratings.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}

ELO_URL = "https://www.eloratings.net/"

HOME_ADVANTAGE_ELO = 60  # estándar usado por eloratings.net


def _load_cache(max_age_hours: int = 20) -> dict:
    if not os.path.exists(ELO_CACHE_FILE):
        return {}
    with open(ELO_CACHE_FILE, "r", encoding="utf-8") as f:
        payload = json.load(f)
    saved_at = dt.datetime.fromisoformat(payload["timestamp"])
    if (dt.datetime.utcnow() - saved_at).total_seconds() > max_age_hours * 3600:
        return {}
    return payload["ratings"]


def _save_cache(ratings: dict):
    with open(ELO_CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump({"timestamp": dt.datetime.utcnow().isoformat(), "ratings": ratings}, f)


def fetch_all_elo_ratings() -> dict:
    """
    Descarga la tabla completa de Elo de eloratings.net (todas las
    selecciones) y la cachea localmente. eloratings.net carga los
    datos vía JS, así que se usa su API de datos JSON pública en vez
    del HTML renderizado.
    """
    cached = _load_cache()
    if cached:
        return cached

    # eloratings.net expone un World.json con los ratings actuales
    api_url = "https://www.eloratings.net/World.json"
    try:
        resp = requests.get(api_url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        raw = resp.json()
    except Exception:
        # Fallback: si la API cambia de forma, intenta parsear el HTML
        resp = requests.get(ELO_URL, headers=HEADERS, timeout=20)
        soup = BeautifulSoup(resp.text, "html.parser")
        ratings = {}
        rows = soup.select("tr")
        for row in rows:
            cells = row.find_all("td")
            if len(cells) >= 3:
                name = cells[1].get_text(strip=True)
                elo_text = cells[2].get_text(strip=True)
                if re.match(r"^\d+$", elo_text):
                    ratings[name] = int(elo_text)
        _save_cache(ratings)
        return ratings

    ratings = {}
    # Estructura típica: lista de entradas {"team": "...", "elo": ...}
    for entry in raw if isinstance(raw, list) else raw.get("teams", []):
        name = entry.get("team") or entry.get("name")
        elo = entry.get("elo") or entry.get("rating")
        if name and elo:
            ratings[name] = float(elo)

    _save_cache(ratings)
    return ratings


# Normalización de nombres: FBref/Understat usan nombres distintos a
# eloratings.net en varios casos. Agrega aquí los alias que necesites.
NAME_ALIASES = {
    "United States": "USA",
    "Mexico": "Mexico",
    "Argentina": "Argentina",
    "Brazil": "Brazil",
}


def get_elo_rating(team_name: str) -> float:
    ratings = fetch_all_elo_ratings()
    alias = NAME_ALIASES.get(team_name, team_name)
    if alias in ratings:
        return ratings[alias]
    # búsqueda flexible por coincidencia parcial
    for name, elo in ratings.items():
        if alias.lower() in name.lower() or name.lower() in alias.lower():
            return elo
    raise ValueError(
        f"No se encontró Elo para '{team_name}'. Agrega un alias en "
        f"elo.py -> NAME_ALIASES con el nombre exacto que usa eloratings.net."
    )


def elo_win_probability(elo_home: float, elo_away: float, neutral: bool = False) -> dict:
    """
    Probabilidad 1X2 a partir del rating Elo, usando la fórmula
    estándar de eloratings.net + descomposición Hvattum-Arntzen.
    """
    adj_home = elo_home + (0 if neutral else HOME_ADVANTAGE_ELO)
    dr = adj_home - elo_away

    we = 1 / (10 ** (-dr / 400) + 1)  # prob. ponderada de "no perder" del local

    # Descomposición empírica en 1X2 (aproximación estándar en literatura
    # de predicción de fútbol vía Elo, Hvattum & Arntzen 2010)
    home_win = we ** 1.6
    away_win = (1 - we) ** 1.6
    total = home_win + away_win
    home_win_norm = home_win / total
    away_win_norm = away_win / total

    # el empate se modela como función de qué tan cerca está we de 0.5
    draw_pct = 0.28 * (1 - abs(we - 0.5) * 2)

    remaining = 1 - draw_pct
    home_final = home_win_norm * remaining
    away_final = away_win_norm * remaining

    return {
        "elo_home": elo_home,
        "elo_away": elo_away,
        "home_win_pct": round(home_final * 100, 1),
        "draw_pct": round(draw_pct * 100, 1),
        "away_win_pct": round(away_final * 100, 1),
    }


def blend_predictions(poisson_probs: dict, elo_probs: dict, elo_weight: float = 0.35) -> dict:
    """
    Combina probabilidades del modelo Dixon-Coles/Monte Carlo con las
    del Elo, usando un promedio ponderado. elo_weight entre 0 y 1
    (0 = ignora Elo, 1 = solo Elo). Default 0.35: Elo es buen estimador
    de fuerza global pero peor capturando forma reciente/táctica.
    """
    poisson_weight = 1 - elo_weight
    blended = {
        "home_win_pct": round(
            poisson_probs["home_win_pct"] * poisson_weight + elo_probs["home_win_pct"] * elo_weight, 1
        ),
        "draw_pct": round(
            poisson_probs["draw_pct"] * poisson_weight + elo_probs["draw_pct"] * elo_weight, 1
        ),
        "away_win_pct": round(
            poisson_probs["away_win_pct"] * poisson_weight + elo_probs["away_win_pct"] * elo_weight, 1
        ),
    }
    return blended
