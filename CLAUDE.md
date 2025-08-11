# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```zsh
# Install dependencies
uv sync

# Run the application
uv run python src/f1_driver_odds/app.py

# Alternative entry point (uses script defined in pyproject.toml)
uv run f1-driver-odds
```

## Architecture Overview

This is a Flask web application that tracks F1 championship probabilities using Monte Carlo simulation.

### Data Flow
1. **FastF1 API** → Fetches official F1 race data for the current season
2. **Local Cache** → SQLite cache in `src/f1_driver_odds/cache/` minimizes API calls
3. **Data Processing** → Aggregates standings, points, and race positions
4. **Monte Carlo Simulation** → 10,000 iterations calculate win probabilities based on:
   - Current points standings
   - Average finishing positions (weighted by 1.5 power)
   - Remaining races with normal distribution randomness (σ=0.3)
5. **Visualization** → Plotly generates interactive charts
6. **Web Frontend** → Single-page app polls for updates every 5 minutes

### Key Components

- **`app.py`**: Main Flask application with three routes:
  - `/` - Dashboard HTML
  - `/api/data` - Championship data JSON
  - `/api/charts` - Plotly chart configurations
- **Background Scheduler**: APScheduler updates data every 6 hours
- **Monte Carlo Engine**: Simulates remaining races using F1 points system [25,18,15,12,10,8,6,4,2,1]
- **Cache System**: FastF1 built-in caching with SQLite database

### Important Implementation Details

**Timezone Issue**: When comparing dates, ensure timezone awareness. The code handles this by:
```python
if race_date.tz is None:
    race_date = race_date.tz_localize('UTC')
```

**Data Update Pattern**: 
- Initial fetch on startup via `fetch_f1_data()`
- Scheduled updates every 6 hours via APScheduler
- Frontend auto-refreshes every 5 minutes without page reload

**Performance Optimization**:
- FastF1 session loading excludes telemetry/weather data: `session.load(laps=False, telemetry=False, weather=False, messages=False)`
- Local caching prevents redundant API calls
- Only top 10 drivers shown in visualizations

## Dependencies

- **fastf1** ≥3.6.0 - Official F1 data API
- **flask** ≥3.1.1 - Web framework
- **apscheduler** ≥3.11.0 - Background task scheduling
- **plotly** ≥6.2.0 - Interactive charts
- **pandas** ≥2.3.1 - Data manipulation
- **numpy** ≥2.3.2 - Monte Carlo calculations
- Python ≥3.13 required