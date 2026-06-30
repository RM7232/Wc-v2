"""
build_teams_data.py
====================
Genera data/teams_data.json combinando datos REALES de:
  - FBref (xG, xGA, posesión)              -> scraper.py
  - Understat (histórico xG reciente)       -> scraper.py
  - eloratings.net (rating Elo actual)      -> elo.py

Este JSON es lo que consume el HTML interactivo (predictor_mundial_ensamble.html)
en vez de usar números inventados a mano.

Uso:
  python src/build_teams_data.py

Se ejecuta automáticamente cada día vía GitHub Actions (ver .github/workflows/daily.yml).
"""

import os
import sys
import json
import datetime as dt

import yaml

sys.path.append(os.path.dirname(__file__))
from scraper import get_team_data
import elo as elo_module

ROOT = os.path.join(os.path.dirname(__file__), "..")
TEAMS_LIST_PATH = os.path.join(ROOT, "teams_list.yaml")
OUTPUT_PATH = os.path.join(ROOT, "app", "data", "teams_data.json")
os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)


def load_teams_list():
    with open(TEAMS_LIST_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["teams"]


def build_team_entry(team_cfg: dict) -> dict:
    """
    Combina FBref + Understat + Elo en el mismo formato que usa el HTML:
    {attack, defense, elo, possession}
    """
    name = team_cfg["name"]

    # registrar el fbref_id temporalmente para que scraper.py lo encuentre
    import scraper as scraper_module
    scraper_module.FBREF_TEAM_IDS[name] = team_cfg["fbref_id"]

    data = get_team_data(name, recent_window=15)
    hist = data.get("understat_history", [])
    fbref = data.get("fbref", {})

    if hist:
        attack = sum(m["xg_for"] for m in hist) / len(hist)
        defense = sum(m["xg_against"] for m in hist) / len(hist)
    else:
        attack = fbref.get("xg", 1.3)
        defense = fbref.get("xga", 1.1)

    possession = fbref.get("possession", 50)

    try:
        elo_rating = elo_module.get_elo_rating(team_cfg.get("elo_name", name))
    except Exception as e:
        print(f"[WARN] Elo no encontrado para {name}: {e}")
        elo_rating = None

    return {
        "attack": round(float(attack), 2),
        "defense": round(float(defense), 2),
        "elo": round(elo_rating) if elo_rating else None,
        "possession": round(float(possession), 1),
        "source": fbref.get("source"),
        "fetched_at": dt.datetime.utcnow().isoformat(),
    }


def main():
    teams_cfg = load_teams_list()
    output = {"generated_at": dt.datetime.utcnow().isoformat(), "teams": {}}

    for team_cfg in teams_cfg:
        name = team_cfg["name"]
        print(f"[INFO] Procesando {name}...")
        try:
            entry = build_team_entry(team_cfg)
            if entry["elo"] is None:
                print(f"[SKIP] {name} sin Elo válido, se omite del dataset final.")
                continue
            output["teams"][name] = entry
            print(f"[OK] {name}: {entry}")
        except Exception as e:
            print(f"[ERROR] {name}: {e}")
            continue

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\n[DONE] {len(output['teams'])} selecciones guardadas en {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
