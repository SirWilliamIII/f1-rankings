from flask import Flask, render_template, jsonify
from apscheduler.schedulers.background import BackgroundScheduler
import fastf1
import pandas as pd
import numpy as np
import plotly.graph_objs as go
import plotly.utils
import json
from datetime import datetime, timedelta
import logging
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

cache_dir = os.path.join(os.path.dirname(__file__), 'cache')
os.makedirs(cache_dir, exist_ok=True)
fastf1.Cache.enable_cache(cache_dir)

scheduler = BackgroundScheduler()
scheduler.start()

championship_data = {
    'last_update': None,
    'driver_standings': [],
    'championship_odds': {},
    'race_positions': {},
    'races_completed': 0,
    'total_races': 0
}

def fetch_f1_data():
    """Fetch current F1 season data from FastF1 API"""
    global championship_data
    
    try:
        logger.info("Fetching F1 data...")
        current_year = datetime.now().year
        
        # Get the current season schedule
        schedule = fastf1.get_event_schedule(current_year)
        total_races = len(schedule[schedule['EventFormat'] != 'testing'])
        
        # Initialize data structures
        driver_standings = {}
        race_positions = {}
        races_completed = 0
        
        # Process each completed race
        for idx, event in schedule.iterrows():
            if event['EventFormat'] == 'testing':
                continue
                
            race_name = event['EventName']
            
            # Check if race has happened
            if pd.Timestamp(event['Session5DateUtc']) > pd.Timestamp.now(tz='UTC'):
                continue
                
            try:
                # Get race session
                session = fastf1.get_session(current_year, event['RoundNumber'], 'R')
                session.load(laps=False, telemetry=False, weather=False, messages=False)
                
                # Get results
                results = session.results
                if results.empty:
                    continue
                    
                races_completed += 1
                
                # Store race positions for each driver
                race_positions[race_name] = {}
                
                for _, driver in results.iterrows():
                    driver_abbr = driver['Abbreviation']
                    position = driver['Position']
                    points = driver['Points']
                    
                    if pd.notna(driver_abbr) and pd.notna(position):
                        # Update standings
                        if driver_abbr not in driver_standings:
                            driver_standings[driver_abbr] = {
                                'name': driver['FullName'],
                                'team': driver['TeamName'],
                                'points': 0,
                                'positions': []
                            }
                        
                        driver_standings[driver_abbr]['points'] += points if pd.notna(points) else 0
                        driver_standings[driver_abbr]['positions'].append(int(position))
                        race_positions[race_name][driver_abbr] = int(position)
                        
            except Exception as e:
                logger.warning(f"Could not load data for {race_name}: {e}")
                continue
        
        # Convert to sorted list
        standings_list = []
        for abbr, data in driver_standings.items():
            standings_list.append({
                'abbreviation': abbr,
                'name': data['name'],
                'team': data['team'],
                'points': data['points'],
                'average_position': np.mean(data['positions']) if data['positions'] else 20
            })
        
        standings_list.sort(key=lambda x: x['points'], reverse=True)
        
        # Calculate championship odds
        odds = calculate_championship_odds(standings_list, races_completed, total_races)
        
        # Update global data
        championship_data = {
            'last_update': datetime.now().isoformat(),
            'driver_standings': standings_list,
            'championship_odds': odds,
            'race_positions': race_positions,
            'races_completed': races_completed,
            'total_races': total_races
        }
        
        logger.info(f"Data updated successfully. {races_completed}/{total_races} races completed")
        
    except Exception as e:
        logger.error(f"Error fetching F1 data: {e}")

def calculate_championship_odds(standings, races_completed, total_races):
    """Calculate championship winning probability for each driver using Monte Carlo simulation"""
    
    if not standings or races_completed == 0:
        return {}
    
    remaining_races = total_races - races_completed
    
    if remaining_races == 0:
        # Season complete
        odds = {}
        winner_points = standings[0]['points']
        for driver in standings:
            odds[driver['abbreviation']] = 100.0 if driver['points'] == winner_points else 0.0
        return odds
    
    # Points for positions (current F1 points system)
    points_system = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1] + [0] * 10
    
    # Monte Carlo simulation
    n_simulations = 10000
    wins = {driver['abbreviation']: 0 for driver in standings}
    
    for _ in range(n_simulations):
        # Copy current points
        sim_points = {driver['abbreviation']: driver['points'] for driver in standings}
        
        # Simulate remaining races
        for _ in range(remaining_races):
            # Generate race result based on current form
            drivers = list(sim_points.keys())
            
            # Weight by current standings and average position
            weights = []
            for driver in standings:
                # Better average position = higher weight
                position_weight = 1.0 / (driver['average_position'] ** 1.5)
                # Current points leader gets slight advantage
                points_weight = (driver['points'] / max(1, standings[0]['points'])) ** 0.5
                weights.append(position_weight * points_weight)
            
            # Add randomness
            weights = np.array(weights)
            weights = weights + np.random.normal(0, 0.3, len(weights))
            weights = np.maximum(weights, 0.01)  # Ensure positive weights
            weights = weights / weights.sum()
            
            # Simulate race finish
            race_order = np.random.choice(drivers, size=len(drivers), replace=False, p=weights)
            
            # Award points
            for pos, driver_abbr in enumerate(race_order[:10]):
                sim_points[driver_abbr] += points_system[pos]
        
        # Determine winner
        winner = max(sim_points.items(), key=lambda x: x[1])[0]
        wins[winner] += 1
    
    # Convert to percentages
    odds = {driver: (count / n_simulations) * 100 for driver, count in wins.items()}
    
    return odds

@app.route('/')
def index():
    """Main page showing championship odds and driver progression"""
    return render_template('index.html')

@app.route('/api/data')
def get_data():
    """API endpoint for fetching current data"""
    return jsonify(championship_data)

@app.route('/api/charts')
def get_charts():
    """Generate Plotly charts for visualization"""
    
    if not championship_data['driver_standings']:
        return jsonify({'odds_chart': None, 'progression_chart': None})
    
    # Championship Odds Bar Chart
    standings = championship_data['driver_standings']
    odds = championship_data['championship_odds']
    
    drivers = [d['abbreviation'] for d in standings[:10]]  # Top 10 drivers
    probabilities = [odds.get(d, 0) for d in drivers]
    
    odds_chart = go.Figure(data=[
        go.Bar(
            x=drivers,
            y=probabilities,
            text=[f'{p:.1f}%' for p in probabilities],
            textposition='auto',
            marker_color=['#1f77b4' if i == 0 else '#ff7f0e' if i == 1 else '#2ca02c' if i == 2 else '#d62728' 
                         for i in range(len(drivers))],
            hovertemplate='<b>%{x}</b><br>Win Probability: %{y:.1f}%<extra></extra>'
        )
    ])
    
    odds_chart.update_layout(
        title='F1 Championship Win Probability',
        xaxis_title='Driver',
        yaxis_title='Win Probability (%)',
        template='plotly_dark',
        height=500,
        showlegend=False
    )
    
    # Driver Position Progression Line Chart
    race_positions = championship_data['race_positions']
    
    if race_positions:
        races = list(race_positions.keys())
        
        # Create traces for top drivers
        traces = []
        for driver in standings[:10]:
            driver_abbr = driver['abbreviation']
            positions = []
            
            for race in races:
                if driver_abbr in race_positions[race]:
                    positions.append(race_positions[race][driver_abbr])
                else:
                    positions.append(None)
            
            if any(p is not None for p in positions):
                traces.append(go.Scatter(
                    x=races,
                    y=positions,
                    mode='lines+markers',
                    name=driver_abbr,
                    line=dict(width=2),
                    marker=dict(size=8),
                    hovertemplate='<b>%{fullData.name}</b><br>%{x}<br>Position: P%{y}<extra></extra>'
                ))
        
        progression_chart = go.Figure(data=traces)
        
        progression_chart.update_layout(
            title='Driver Championship Position by Race',
            xaxis_title='Race',
            yaxis_title='Position',
            yaxis=dict(
                autorange='reversed',
                dtick=1,
                range=[0.5, 20.5]
            ),
            xaxis=dict(
                tickangle=45
            ),
            template='plotly_dark',
            height=600,
            hovermode='x unified'
        )
    else:
        progression_chart = None
    
    odds_json = json.dumps(odds_chart, cls=plotly.utils.PlotlyJSONEncoder) if odds_chart else None
    progression_json = json.dumps(progression_chart, cls=plotly.utils.PlotlyJSONEncoder) if progression_chart else None
    
    return jsonify({
        'odds_chart': odds_json,
        'progression_chart': progression_json
    })

# Schedule data updates
scheduler.add_job(
    func=fetch_f1_data,
    trigger="interval",
    hours=6,  # Update every 6 hours
    id='fetch_f1_data',
    name='Fetch F1 data',
    replace_existing=True
)

# Initial data fetch
fetch_f1_data()

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)