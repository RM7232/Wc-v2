"""
html_report.py
===============
Genera un reporte HTML interactivo (gráficas con Chart.js vía CDN) a
partir de las predicciones. No requiere servidor: se abre directo en
el navegador (doble clic) o se publica como GitHub Pages.
"""

import os
import json

TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>Predicciones Mundial — {date}</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.0/chart.umd.min.js"></script>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; background:#0d1117; color:#e6edf3; margin:0; padding:24px; }}
  h1 {{ font-size:22px; }}
  .match {{ background:#161b22; border:1px solid #30363d; border-radius:10px; padding:20px; margin-bottom:24px; }}
  .match h2 {{ margin-top:0; }}
  .grid {{ display:grid; grid-template-columns: 1fr 1fr; gap:20px; }}
  .badge {{ display:inline-block; padding:4px 10px; border-radius:20px; font-size:12px; margin-right:6px; background:#21262d; }}
  table {{ width:100%; border-collapse:collapse; font-size:14px; }}
  td, th {{ padding:6px 8px; border-bottom:1px solid #30363d; text-align:left; }}
  .tabs {{ display:flex; gap:8px; margin-bottom:12px; }}
  .tab-btn {{ background:#21262d; border:1px solid #30363d; color:#e6edf3; padding:6px 14px; border-radius:6px; cursor:pointer; font-size:13px; }}
  .tab-btn.active {{ background:#2f81f7; border-color:#2f81f7; }}
  .tab-content {{ display:none; }}
  .tab-content.active {{ display:block; }}
  canvas {{ max-height: 260px; }}
</style>
</head>
<body>
<h1>⚽ Predicciones Mundial — {date}</h1>
{matches_html}

<script>
function showTab(matchId, tabName) {{
  document.querySelectorAll(`[data-match="${{matchId}}"]`).forEach(el => el.classList.remove('active'));
  document.querySelector(`[data-match="${{matchId}}"][data-tab="${{tabName}}"]`).classList.add('active');
  document.querySelector(`.tab-btn[data-match="${{matchId}}"][data-tabbtn="${{tabName}}"]`).classList.add('active');
}}

const chartData = {chart_data_json};

Object.keys(chartData).forEach(matchId => {{
  const d = chartData[matchId];

  new Chart(document.getElementById(`chart1x2-${{matchId}}`), {{
    type: 'doughnut',
    data: {{
      labels: [d.home_name, 'Empate', d.away_name],
      datasets: [{{ data: [d.home_win, d.draw, d.away_win], backgroundColor: ['#2f81f7','#8b949e','#f85149'] }}]
    }},
    options: {{ plugins: {{ legend: {{ labels: {{ color: '#e6edf3' }} }} }} }}
  }});

  new Chart(document.getElementById(`chartCompare-${{matchId}}`), {{
    type: 'bar',
    data: {{
      labels: ['Solo Poisson/MC', 'Solo Elo', 'Combinado (final)'],
      datasets: [
        {{ label: d.home_name, data: [d.poisson_home, d.elo_home, d.home_win], backgroundColor: '#2f81f7' }},
        {{ label: 'Empate', data: [d.poisson_draw, d.elo_draw, d.draw], backgroundColor: '#8b949e' }},
        {{ label: d.away_name, data: [d.poisson_away, d.elo_away, d.away_win], backgroundColor: '#f85149' }}
      ]
    }},
    options: {{ scales: {{ x: {{ ticks: {{ color: '#e6edf3' }} }}, y: {{ ticks: {{ color: '#e6edf3' }} }} }}, plugins: {{ legend: {{ labels: {{ color: '#e6edf3' }} }} }} }}
  }});
}});
</script>
</body>
</html>
"""

MATCH_TEMPLATE = """
<div class="match">
  <h2>{home} vs {away}</h2>
  <span class="badge">{date}</span>
  <span class="badge">{venue}</span>
  <span class="badge">xG esperados: {lam_home} - {lam_away}</span>

  <div class="tabs">
    <button class="tab-btn active" data-match="{mid}" data-tabbtn="resumen" onclick="showTab('{mid}','resumen')">Resumen</button>
    <button class="tab-btn" data-match="{mid}" data-tabbtn="comparacion" onclick="showTab('{mid}','comparacion')">Poisson vs Elo</button>
    <button class="tab-btn" data-match="{mid}" data-tabbtn="marcadores" onclick="showTab('{mid}','marcadores')">Marcadores probables</button>
    <button class="tab-btn" data-match="{mid}" data-tabbtn="ajustes" onclick="showTab('{mid}','ajustes')">Ajustes tácticos</button>
  </div>

  <div class="tab-content active" data-match="{mid}" data-tab="resumen">
    <canvas id="chart1x2-{mid}"></canvas>
  </div>

  <div class="tab-content" data-match="{mid}" data-tab="comparacion">
    <canvas id="chartCompare-{mid}"></canvas>
    <p style="font-size:12px;color:#8b949e;">Elo: {elo_home_rating} vs {elo_away_rating} | peso Elo en mezcla final: {elo_weight}</p>
  </div>

  <div class="tab-content" data-match="{mid}" data-tab="marcadores">
    <table>
      <tr><th>Marcador</th><th>Probabilidad</th></tr>
      {top_scores_rows}
    </table>
  </div>

  <div class="tab-content" data-match="{mid}" data-tab="ajustes">
    <table>
      <tr><th>{home}</th><th>{away}</th></tr>
      {adjustments_rows}
    </table>
  </div>
</div>
"""


def _adjustments_rows(adj_home: dict, adj_away: dict) -> str:
    rows = []
    for key in adj_home.keys():
        rows.append(f"<tr><td>{key}: {adj_home[key]}</td><td>{key}: {adj_away.get(key,'')}</td></tr>")
    return "\n".join(rows)


def generate_html_report(predictions: list, output_path: str, date_str: str):
    """
    predictions: lista de dicts {match_cfg, prediction} ya calculados
    en main.py.
    """
    matches_html_parts = []
    chart_data = {}

    for idx, item in enumerate(predictions):
        match_cfg = item["match_cfg"]
        pred = item["prediction"]
        mc = pred["monte_carlo"]
        elo_info = pred.get("elo") or {}
        mid = f"m{idx}"

        top_scores_rows = "\n".join(
            f"<tr><td>{h}-{a}</td><td>{p*100:.1f}%</td></tr>" for h, a, p in mc["top_scores"]
        )

        matches_html_parts.append(MATCH_TEMPLATE.format(
            mid=mid,
            home=match_cfg["home"],
            away=match_cfg["away"],
            date=match_cfg["date"],
            venue=match_cfg.get("venue"),
            lam_home=pred["lambda_home"],
            lam_away=pred["lambda_away"],
            elo_home_rating=elo_info.get("elo_home", "N/D"),
            elo_away_rating=elo_info.get("elo_away", "N/D"),
            elo_weight=elo_info.get("elo_weight", "N/D"),
            top_scores_rows=top_scores_rows,
            adjustments_rows=_adjustments_rows(
                match_cfg["adjustments"]["home"], match_cfg["adjustments"]["away"]
            ),
        ))

        poisson_only = elo_info.get("poisson_only_probs", {})
        elo_only = elo_info.get("elo_only_probs", {})
        chart_data[mid] = {
            "home_name": match_cfg["home"],
            "away_name": match_cfg["away"],
            "home_win": mc["home_win_pct"],
            "draw": mc["draw_pct"],
            "away_win": mc["away_win_pct"],
            "poisson_home": poisson_only.get("home_win_pct", mc["home_win_pct"]),
            "poisson_draw": poisson_only.get("draw_pct", mc["draw_pct"]),
            "poisson_away": poisson_only.get("away_win_pct", mc["away_win_pct"]),
            "elo_home": elo_only.get("home_win_pct", 0),
            "elo_draw": elo_only.get("draw_pct", 0),
            "elo_away": elo_only.get("away_win_pct", 0),
        }

    html = TEMPLATE.format(
        date=date_str,
        matches_html="\n".join(matches_html_parts),
        chart_data_json=json.dumps(chart_data),
    )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
