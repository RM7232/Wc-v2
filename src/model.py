"""
model.py
========
Núcleo matemático de la predicción.

1) Calcula fuerza de ataque/defensa de cada selección combinando:
     - xG/xGA reales recientes (Understat)
     - Goles reales recientes
     - Stats agregadas de FBref (posesión como proxy de control)
   usando un promedio ponderado (xg_weight / goals_weight de config.yaml).

2) Aplica el modelo de Dixon-Coles (Poisson bivariado con corrección
   para marcadores bajos 0-0, 1-0, 0-1, 1-1) para obtener la matriz de
   probabilidad de cada marcador exacto.

3) Aplica los AJUSTES TÁCTICOS/CONTEXTUALES (config.yaml) como
   multiplicadores explícitos sobre lambda_home y lambda_away:
     - bloque_presion alto resta a la finalización rival (más PPDA-like)
     - fatiga_liga_origen, cohesion_microciclo, bajas_clave, factor_localia,
       moral_racha
   Esto traduce el análisis cualitativo (que no es scrapeable gratis)
   en parámetros matemáticos transparentes y editables.

4) Corre una simulación de Monte Carlo (n_simulations) muestreando de
   Poisson(lambda_home_ajustado) y Poisson(lambda_away_ajustado) para
   obtener:
     - Probabilidad 1X2
     - Distribución de marcadores más probables
     - Probabilidad over/under goles
     - Probabilidad ambos anotan (BTTS)
"""

import numpy as np
from scipy.stats import poisson

import elo as elo_module

PRESSURE_FACTOR = {
    "alto": 1.08,   # presión alta del rival reduce mi ataque -> se aplica al rival
    "medio": 1.00,
    "bajo": 0.94,
}


def estimate_team_strength(team_data: dict, xg_weight: float, goals_weight: float) -> dict:
    """
    Retorna lambda base de ataque (goles esperados a favor) y
    lambda base de defensa (goles esperados en contra) por 90 minutos.
    """
    hist = team_data.get("understat_history", [])
    fbref = team_data.get("fbref", {})

    if hist:
        avg_xg_for = np.mean([m["xg_for"] for m in hist])
        avg_xg_against = np.mean([m["xg_against"] for m in hist])
        avg_goals_for = np.mean([m["goals_for"] for m in hist])
        avg_goals_against = np.mean([m["goals_against"] for m in hist])
    else:
        # fallback: usar solo FBref si no hay historial de Understat
        avg_xg_for = fbref.get("xg", 1.3)
        avg_xg_against = fbref.get("xga", 1.1)
        avg_goals_for = avg_xg_for
        avg_goals_against = avg_xg_against

    attack = xg_weight * avg_xg_for + goals_weight * avg_goals_for
    defense = xg_weight * avg_xg_against + goals_weight * avg_goals_against

    return {"attack": max(attack, 0.1), "defense": max(defense, 0.1)}


def _apply_qualitative_adjustments(lam: float, adj: dict, opponent_adj: dict) -> float:
    """Aplica multiplicadores tácticos/contextuales a un lambda de goles."""
    factor = 1.0
    factor *= adj.get("fatiga_liga_origen", 1.0)
    factor *= adj.get("cohesion_microciclo", 1.0)
    factor *= adj.get("bajas_clave", 1.0)
    factor *= adj.get("factor_localia", 1.0)
    factor *= adj.get("moral_racha", 1.0)

    # el bloque de presión del RIVAL reduce mi capacidad ofensiva
    opp_pressure = opponent_adj.get("bloque_presion", "medio")
    factor /= PRESSURE_FACTOR.get(opp_pressure, 1.0)

    return lam * factor


def dixon_coles_tau(x: int, y: int, lam_home: float, lam_away: float, rho: float = -0.05) -> float:
    """Factor de corrección de Dixon-Coles para marcadores bajos."""
    if x == 0 and y == 0:
        return 1 - lam_home * lam_away * rho
    elif x == 0 and y == 1:
        return 1 + lam_home * rho
    elif x == 1 and y == 0:
        return 1 + lam_away * rho
    elif x == 1 and y == 1:
        return 1 - rho
    return 1.0


def build_score_matrix(lam_home: float, lam_away: float, max_goals: int = 8) -> np.ndarray:
    matrix = np.zeros((max_goals + 1, max_goals + 1))
    for x in range(max_goals + 1):
        for y in range(max_goals + 1):
            p = poisson.pmf(x, lam_home) * poisson.pmf(y, lam_away)
            p *= dixon_coles_tau(x, y, lam_home, lam_away)
            matrix[x, y] = max(p, 0)
    matrix /= matrix.sum()
    return matrix


def monte_carlo_simulate(lam_home: float, lam_away: float, n_simulations: int = 20000, seed: int = None):
    rng = np.random.default_rng(seed)
    home_goals = rng.poisson(lam_home, n_simulations)
    away_goals = rng.poisson(lam_away, n_simulations)

    home_win = np.mean(home_goals > away_goals)
    draw = np.mean(home_goals == away_goals)
    away_win = np.mean(home_goals < away_goals)
    btts = np.mean((home_goals > 0) & (away_goals > 0))
    over_2_5 = np.mean((home_goals + away_goals) > 2.5)

    # marcador más frecuente
    scores, counts = np.unique(
        np.array(list(zip(home_goals, away_goals)), dtype="int,int"), return_counts=True
    )
    top_idx = np.argsort(-counts)[:5]
    top_scores = [(int(scores[i][0]), int(scores[i][1]), counts[i] / n_simulations) for i in top_idx]

    return {
        "home_win_pct": round(home_win * 100, 1),
        "draw_pct": round(draw * 100, 1),
        "away_win_pct": round(away_win * 100, 1),
        "btts_pct": round(btts * 100, 1),
        "over_2_5_pct": round(over_2_5 * 100, 1),
        "expected_goals_home": round(float(np.mean(home_goals)), 2),
        "expected_goals_away": round(float(np.mean(away_goals)), 2),
        "top_scores": top_scores,
    }


def predict_match(home_data: dict, away_data: dict, match_cfg: dict, model_cfg: dict) -> dict:
    home_strength = estimate_team_strength(home_data, model_cfg["xg_weight"], model_cfg["goals_weight"])
    away_strength = estimate_team_strength(away_data, model_cfg["xg_weight"], model_cfg["goals_weight"])

    league_avg = model_cfg["tournament_avg_goals"] / 2

    # lambda base = ataque propio combinado con debilidad defensiva rival,
    # normalizado contra el promedio del torneo
    lam_home = (home_strength["attack"] / league_avg) * (away_strength["defense"] / league_avg) * league_avg
    lam_away = (away_strength["attack"] / league_avg) * (home_strength["defense"] / league_avg) * league_avg

    adj_home = match_cfg["adjustments"]["home"]
    adj_away = match_cfg["adjustments"]["away"]

    # ventaja de localía si no es sede neutral
    if match_cfg.get("venue") != "neutral":
        lam_home *= 1.10

    lam_home = _apply_qualitative_adjustments(lam_home, adj_home, adj_away)
    lam_away = _apply_qualitative_adjustments(lam_away, adj_away, adj_home)

    score_matrix = build_score_matrix(lam_home, lam_away)
    mc = monte_carlo_simulate(lam_home, lam_away, model_cfg["n_simulations"])

    # --- Sistema Elo de selecciones (eloratings.net) ---
    elo_info = None
    try:
        elo_home_rating = elo_module.get_elo_rating(match_cfg["home"])
        elo_away_rating = elo_module.get_elo_rating(match_cfg["away"])
        is_neutral = match_cfg.get("venue") == "neutral"
        elo_probs = elo_module.elo_win_probability(elo_home_rating, elo_away_rating, neutral=is_neutral)

        poisson_probs = {
            "home_win_pct": mc["home_win_pct"],
            "draw_pct": mc["draw_pct"],
            "away_win_pct": mc["away_win_pct"],
        }
        elo_weight = model_cfg.get("elo_weight", 0.35)
        blended = elo_module.blend_predictions(poisson_probs, elo_probs, elo_weight)

        elo_info = {
            "elo_home": elo_home_rating,
            "elo_away": elo_away_rating,
            "elo_only_probs": elo_probs,
            "poisson_only_probs": poisson_probs,
            "blended_probs": blended,
            "elo_weight": elo_weight,
        }
        # el resultado final mostrado al usuario es el blended
        mc["home_win_pct"] = blended["home_win_pct"]
        mc["draw_pct"] = blended["draw_pct"]
        mc["away_win_pct"] = blended["away_win_pct"]
    except Exception as e:
        elo_info = {"error": str(e)}

    return {
        "lambda_home": round(lam_home, 2),
        "lambda_away": round(lam_away, 2),
        "score_matrix_most_likely": np.unravel_index(np.argmax(score_matrix), score_matrix.shape),
        "monte_carlo": mc,
        "elo": elo_info,
    }
