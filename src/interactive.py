"""
interactive.py
===============
Modo interactivo: corre una predicción al instante, preguntando los
datos por consola, sin tocar config.yaml ni esperar al cron diario.

Uso:
  python src/interactive.py
"""

import os
import sys

sys.path.append(os.path.dirname(__file__))
from scraper import get_team_data
from model import predict_match


def ask(prompt, default=None, cast=str):
    raw = input(f"{prompt}" + (f" [{default}]" if default is not None else "") + ": ").strip()
    if not raw and default is not None:
        return default
    return cast(raw)


def main():
    print("=== Predictor interactivo de partidos ===\n")

    home = ask("Selección local (nombre exacto FBref/Elo)")
    away = ask("Selección visitante (nombre exacto FBref/Elo)")
    date = ask("Fecha del partido (YYYY-MM-DD)", default="2026-06-30")
    venue = ask("Sede ('home_team_stadium' o 'neutral')", default="neutral")

    print(f"\n--- Ajustes tácticos/contextuales para {home} ---")
    home_adj = {
        "bloque_presion": ask("  Bloque de presión (alto/medio/bajo)", default="medio"),
        "fatiga_liga_origen": ask("  Fatiga liga origen (0.85-1.10)", default=1.0, cast=float),
        "cohesion_microciclo": ask("  Cohesión microciclo (0.85-1.10)", default=1.0, cast=float),
        "bajas_clave": ask("  Bajas clave (0.85-1.10)", default=1.0, cast=float),
        "factor_localia": ask("  Factor localía (1.0 si neutral)", default=1.0, cast=float),
        "moral_racha": ask("  Moral/racha (0.85-1.15)", default=1.0, cast=float),
    }

    print(f"\n--- Ajustes tácticos/contextuales para {away} ---")
    away_adj = {
        "bloque_presion": ask("  Bloque de presión (alto/medio/bajo)", default="medio"),
        "fatiga_liga_origen": ask("  Fatiga liga origen (0.85-1.10)", default=1.0, cast=float),
        "cohesion_microciclo": ask("  Cohesión microciclo (0.85-1.10)", default=1.0, cast=float),
        "bajas_clave": ask("  Bajas clave (0.85-1.10)", default=1.0, cast=float),
        "factor_localia": ask("  Factor localía", default=1.0, cast=float),
        "moral_racha": ask("  Moral/racha (0.85-1.15)", default=1.0, cast=float),
    }

    match_cfg = {
        "home": home, "away": away, "date": date, "venue": venue,
        "adjustments": {"home": home_adj, "away": away_adj},
    }
    model_cfg = {
        "tournament_avg_goals": 2.6,
        "n_simulations": 20000,
        "recent_matches_window": 15,
        "xg_weight": 0.65,
        "goals_weight": 0.35,
        "elo_weight": 0.35,
    }

    print("\n[INFO] Obteniendo datos y corriendo simulación...\n")
    home_data = get_team_data(home, model_cfg["recent_matches_window"])
    away_data = get_team_data(away, model_cfg["recent_matches_window"])
    pred = predict_match(home_data, away_data, match_cfg, model_cfg)

    mc = pred["monte_carlo"]
    print(f"=== {home} vs {away} ({date}) ===")
    print(f"Goles esperados: {pred['lambda_home']} - {pred['lambda_away']}")
    print(f"Gana {home}: {mc['home_win_pct']}%")
    print(f"Empate: {mc['draw_pct']}%")
    print(f"Gana {away}: {mc['away_win_pct']}%")
    print(f"BTTS: {mc['btts_pct']}%  |  Over 2.5: {mc['over_2_5_pct']}%")
    print("\nMarcadores más probables:")
    for h, a, p in mc["top_scores"]:
        print(f"  {h}-{a}: {p*100:.1f}%")

    if pred.get("elo") and "error" not in pred["elo"]:
        e = pred["elo"]
        print(f"\nElo: {home} {e['elo_home']} vs {away} {e['elo_away']} (peso en mezcla: {e['elo_weight']})")


if __name__ == "__main__":
    main()
