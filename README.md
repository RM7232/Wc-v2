# Predictor de Partidos Mundial — Ensamble de 5 Modelos

## ⚡ Forma recomendada de usarlo: app/index.html

Esta es la versión actual y más simple: **un solo archivo HTML, corre en el
navegador, sin necesitar Python ni el resto del repo para funcionar.**

### Qué trae
- **5 modelos matemáticos ponderados:** Elo, Bradley-Terry (con extensión
  Davidson para empates), Dixon-Coles (Poisson bivariado), Cadena de Markov
  (dinámica de game-state minuto a minuto), y Boosting de features.
- **Datos reales, no inventados:**
  - Ataque/Defensa: calculados de los últimos 15 partidos REALES de cada
    selección, traídos en vivo de **API-Football** (api-sports.io).
  - Elo: traído en vivo de **eloratings.net**.
- Dropdowns para sede, clima, fase del torneo, bloque de presión, fatiga,
  bajas, cohesión, moral — y sliders para pesar cada modelo en el resultado final.
- Gráficas interactivas (Chart.js vía CDN).

### Cómo correrlo
1. Crea una cuenta gratis en **https://dashboard.api-football.com** (plan
   free: 100 requests/día) y copia tu API key.
2. **No abras el HTML con doble clic** — los navegadores bloquean `fetch()`
   en archivos abiertos como `file://`. Sirve la carpeta con un servidor local:
   ```bash
   cd app
   python -m http.server 8000
   ```
   y abre `http://localhost:8000` en el navegador.
3. Pega tu API key en el panel "00 — Conexión a API-Football" → Guardar y conectar.
4. Busca tus selecciones (mínimo 3 letras) en local y visitante, elige de
   la lista, ajusta dropdowns, corre la simulación.

### Si algo falla
- Abre la consola del navegador (F12 → Console/Network) y revisa el error real.
- Errores genéricos tipo "Script error." casi siempre significan que lo
  abriste como `file://` en vez de `http://localhost`. Usa el paso 2 de arriba.
- El plan free de API-Football no incluye posesión por partido (queda
  editable a mano, default 50%).
- Si el nombre de un equipo no calza con eloratings.net, usa 1700 de Elo
  por defecto — corrígelo en el campo editable si sabes el valor real.

### Publicarlo en GitHub Pages (para tener una URL pública, sin servidor propio)
1. Sube este repo a GitHub.
2. Settings → Pages → Source: rama `main`, carpeta `/app` (o usa el
   workflow de Actions incluido, que publica `app/` automáticamente).
3. Tu URL pública: `https://TU_USUARIO.github.io/TU_REPO/`
   (sigues necesitando pegar tu API key ahí la primera vez que la abras).

---

## Ruta alternativa (legacy): pipeline en Python con scraping de FBref/Understat

El repo también incluye un pipeline en Python (`src/*.py`, `config.yaml`,
`teams_list.yaml`) que scrapea FBref/Understat desde un servidor (no desde
el navegador, así que sí esquiva el bloqueo CORS) y genera reportes
markdown + un JSON que un HTML anterior podía consumir. Se mantiene en el
repo por si prefieres automatizar todo por GitHub Actions sin depender de
que el usuario final tenga su propia API key de API-Football.

```bash
pip install -r requirements.txt
python src/build_teams_data.py   # FBref + Understat + Elo -> app/data/teams_data.json
python src/main.py               # corre Dixon-Coles + Elo para partidos en config.yaml -> reports/
```

El workflow `.github/workflows/daily.yml` corre esto cada día automáticamente.

**Nota:** los `fbref_id` en `teams_list.yaml` deben verificarse en fbref.com
(algunos son aproximados). El scraping de FBref puede ser bloqueado por su
sistema anti-bot al correr en GitHub Actions; si eso pasa, usa la ruta de
API-Football de arriba, que es más confiable.

## Límites honestos
- Ningún modelo aquí es perfecto ni reemplaza análisis profesional con
  datos de Opta/Wyscout/Catapult (PPDA real, biomecánica, heatmaps).
- Los factores tácticos/contextuales (presión, fatiga, cohesión, moral)
  son inputs manuales que tú defines — el modelo los traduce a matemática,
  pero el juicio de qué valor poner es tuyo.
