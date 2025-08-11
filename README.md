# F1 Driver Championship Odds Tracker

Real-time Formula 1 championship probability calculator with driver progression visualization.

## Features

- **Live Championship Odds**: Monte Carlo simulation calculates win probabilities for each driver
- **Driver Progression Chart**: Track how each driver position changes race by race  
- **Auto-Updates**: Data refreshes every 6 hours automatically
- **Current Standings**: View live championship points and rankings
- **Responsive Design**: Works on desktop and mobile devices

## Technology Stack

- **Backend**: Flask (Python web framework)
- **Data Source**: FastF1 API for official F1 data
- **Visualization**: Plotly for interactive charts
- **Scheduling**: APScheduler for automatic updates
- **Package Manager**: uv for fast Python dependency management

## Installation

1. Install uv if you haven not already:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

2. Clone the repository:
```bash
git clone https://github.com/yourusername/f1-driver-odds.git
cd f1-driver-odds
```

3. Install dependencies:
```bash
uv sync
```

## Running the Application

Start the Flask development server:
```bash
uv run python src/f1_driver_odds/app.py
```

The application will be available at `http://localhost:5000`

## How It Works

### Data Collection
- Fetches current season F1 data using FastF1 API
- Processes completed race results and driver standings
- Caches data locally to minimize API calls

### Championship Probability Calculation
- Uses Monte Carlo simulation (10,000 iterations)
- Considers:
  - Current points standings
  - Average finishing positions
  - Remaining races in the season
  - Historical performance weighting

### Visualization
- **Bar Chart**: Shows win probability percentage for top 10 drivers
- **Line Graph**: Displays position progression across all races
- **Standings Table**: Current championship points and rankings

### Automatic Updates
- Data refreshes every 6 hours
- Frontend polls for updates every 5 minutes
- Caches processed data to improve performance

## API Endpoints

- `/` - Main dashboard page
- `/api/data` - Raw championship data in JSON format
- `/api/charts` - Plotly chart configurations

## Project Structure

```
f1-driver-odds/
├── src/
│   └── f1_driver_odds/
│       ├── app.py          # Main Flask application
│       ├── templates/
│       │   └── index.html  # Dashboard template
│       └── cache/          # FastF1 cache directory
├── pyproject.toml          # Project configuration
└── README.md
```

## License

MIT
