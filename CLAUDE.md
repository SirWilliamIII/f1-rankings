# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

**Note**: Always use `uv` instead of `pip` for package management.

```bash
# Install dependencies
uv sync

# Run the application
uv run python src/f1_driver_odds/app.py

# Alternative entry point (uses script defined in pyproject.toml)
uv run f1-driver-odds

# Build and run with Podman
podman build -t f1-driver-odds .
podman run -p 5050:5050 f1-driver-odds

# Build and run with volume for persistent cache
podman run -p 5050:5050 -v ./cache:/app/src/f1_driver_odds/cache f1-driver-odds
```

## Architecture Overview

This is a Flask web application that tracks F1 championship probabilities using Monte Carlo simulation.

### Data Flow
1. **FastF1 API** → Fetches official F1 race data for the current season (and historical 2020-present)
2. **Local Cache** → SQLite cache in `src/f1_driver_odds/cache/` minimizes API calls
3. **Data Processing** → Aggregates standings, points, and race positions
4. **Monte Carlo Simulation** → 10,000 iterations calculate win probabilities based on:
   - Current points standings  
   - Average finishing positions (weighted by 1.5 power)
   - Points leader advantage (√ current_points/leader_points)
   - Remaining races with normal distribution randomness (σ=0.3)
5. **Visualization** → Plotly generates interactive charts
6. **Web Frontend** → Single-page app polls for updates every 5 minutes

### Key Components

- **`app.py`**: Main Flask application (port 5050) with three routes:
  - `/` - Dashboard HTML
  - `/api/data` - Championship data JSON (supports ?year parameter)
  - `/api/charts` - Plotly chart configurations
- **Background Scheduler**: APScheduler with smart updates:
  - Checks every 10 minutes during race weekends
  - Updates 4 hours after race completion for data availability
  - Regular 6-hour updates otherwise
- **Monte Carlo Engine**: Simulates remaining races using F1 points system [25,18,15,12,10,8,6,4,2,1]
- **Multi-season Support**: Stores data for years 2020-present in `seasons_data` dict

### Important Implementation Details

**Timezone Handling**: 
```python
if race_date.tz is None:
    race_date = race_date.tz_localize('UTC')
```

**Data Update Strategy**:
- `smart_update_check()` runs every 10 minutes
- `get_current_f1_sessions()` detects active/upcoming sessions
- Updates scheduled 4 hours post-race for data availability
- Historical data (2020-2023) preloaded on startup

**Performance Optimization**:
- FastF1 session loading excludes telemetry: `session.load(laps=False, telemetry=False, weather=False, messages=False)`
- Local SQLite caching via FastF1.Cache
- Only top 10 drivers shown in probability chart

**Race Position Weighting Formula**:
```python
position_weight = 1.0 / (driver['average_position'] ** 1.5)
points_weight = (driver['points'] / max(1, standings[0]['points'])) ** 0.5
final_weight = position_weight * points_weight
```

## Dependencies

- **fastf1** ≥3.6.0 - Official F1 data API
- **flask** ≥3.1.1 - Web framework  
- **apscheduler** ≥3.11.0 - Background task scheduling
- **plotly** ≥6.2.0 - Interactive charts
- **pandas** ≥2.3.1 - Data manipulation
- **numpy** ≥2.3.2 - Monte Carlo calculations
- Python ≥3.13 required