"""
main.py
=======
Punto de entrada. Se ejecuta UNA vez al día (vía GitHub Actions, cron, etc.).

Flujo:
  1. Lee config.yaml (partidos + ajustes).
  2. Para cada partido: scrapea datos de ambos equipos (con caché de 20h).
  3. Corre el modelo Dixon-Coles + Monte Carlo.
  4. Escribe un reporte Markdown en reports/YYYY-MM-DD.md
     y actualiza reports/latest.md (siempre el más reciente).

Uso:
  python src/main.py
"""

import os
import sys
import datetime as dt

import yaml

sys.path.append(os.path.dirname(__file__))
from scraper import get_team_data
from model import predict_match
from html_report import generate_html_report

ROOT = os.path.join(os.path.dirname(__file__), "..")
CONFIG_PATH = os.path.join(ROOT, "config.yaml")
REPORTS_DIR = os.path.join(ROOT, "reports")
os.makedirs(REPORTS_DIR, exist_ok=True)


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def render_match_report(match_cfg: dict, prediction: dict) -> str:
    mc = prediction["monte_carlo"]
    top_scores_md = "\n".join(
        f"  - {h}-{a}: {p*100:.1f}%" for h, a, p in mc["top_scores"]
    )
    return f"""
## {match_cfg['home']} vs {match_cfg['away']}
**Fecha:** {match_cfg['date']} | **Sede:** {match_cfg.get('venue')} | **Clima:** {match_cfg.get('weather')}

### Goles esperados (lambda ajustado por contexto/táctica)
- {match_cfg['home']}: **{prediction['lambda_home']}**
- {match_cfg['away']}: **{prediction['lambda_away']}**

### Probabilidades (Monte Carlo, {mc.get('n_simulations', '')} simulaciones)
| Resultado | Probabilidad |
|---|---|
| Gana {match_cfg['home']} | {mc['home_win_pct']}% |
| Empate | {mc['draw_pct']}% |
| Gana {match_cfg['away']} | {mc['away_win_pct']}% |
| Ambos anotan (BTTS) | {mc['btts_pct']}% |
| Más de 2.5 goles | {mc['over_2_5_pct']}% |

### Marcadores más probables
{top_scores_md}

### Ajustes tácticos/contextuales aplicados
- **{match_cfg['home']}**: {match_cfg['adjustments']['home']}
- **{match_cfg['away']}**: {match_cfg['adjustments']['away']}

---
"""


def main():
    cfg = load_config()
    today = dt.date.today().isoformat()
    report_parts = [f"# Predicción Mundial — {today}\n"]
    all_predictions = []

    for match_cfg in cfg["matches"]:
        home_name, away_name = match_cfg["home"], match_cfg["away"]
        print(f"[INFO] Procesando {home_name} vs {away_name}...")

        try:
            home_data = get_team_data(home_name, cfg["recent_matches_window"])
            away_data = get_team_data(away_name, cfg["recent_matches_window"])
        except Exception as e:
            report_parts.append(
                f"## {home_name} vs {away_name}\n⚠️ Error obteniendo datos: {e}\n\n---\n"
            )
            print(f"[ERROR] {e}")
            continue

        prediction = predict_match(home_data, away_data, match_cfg, cfg)
        report_parts.append(render_match_report(match_cfg, prediction))
        all_predictions.append({"match_cfg": match_cfg, "prediction": prediction})

    report_text = "\n".join(report_parts)

    dated_path = os.path.join(REPORTS_DIR, f"{today}.md")
    latest_path = os.path.join(REPORTS_DIR, "latest.md")
    html_dated_path = os.path.join(REPORTS_DIR, f"{today}.html")
    html_latest_path = os.path.join(REPORTS_DIR, "latest.html")

    with open(dated_path, "w", encoding="utf-8") as f:
        f.write(report_text)
    with open(latest_path, "w", encoding="utf-8") as f:
        f.write(report_text)

    if all_predictions:
        generate_html_report(all_predictions, html_dated_path, today)
        generate_html_report(all_predictions, html_latest_path, today)

    print(f"[OK] Reporte generado: {dated_path} y {html_dated_path}")


if __name__ == "__main__":
    main()
