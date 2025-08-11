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

# Store data for multiple seasons
seasons_data = {}
current_year = datetime.now().year

# Initialize with empty data for current year
championship_data = {
    'last_update': None,
    'driver_standings': [],
    'championship_odds': {},
    'race_positions': {},
    'races_completed': 0,
    'total_races': 0,
    'year': current_year
}

def get_next_race_date():
    """Get the date of the next race from the F1 schedule"""
    try:
        current_year = datetime.now().year
        schedule = fastf1.get_event_schedule(current_year)
        
        # Filter out testing sessions
        race_schedule = schedule[schedule['EventFormat'] != 'testing']
        
        # Find the next race
        now = pd.Timestamp.now(tz='UTC')
        for idx, event in race_schedule.iterrows():
            race_date = pd.Timestamp(event['Session5DateUtc'])
            if pd.isna(race_date):
                continue
            if race_date.tz is None:
                race_date = race_date.tz_localize('UTC')
            
            # Return the first future race date
            if race_date > now:
                # Add a few hours after race ends for data availability
                return race_date + timedelta(hours=4)
        
        return None  # Season complete
    except Exception as e:
        logger.error(f"Error getting next race date: {e}")
        return None

def get_current_f1_sessions():
    """Get all F1 sessions happening now or within the next few hours"""
    try:
        current_year = datetime.now().year
        schedule = fastf1.get_event_schedule(current_year)
        
        now = pd.Timestamp.now(tz='UTC')
        active_sessions = []
        upcoming_sessions = []
        
        for idx, event in schedule.iterrows():
            if event['EventFormat'] == 'testing':
                continue
            
            # Check all 5 sessions for this event
            for session_num in range(1, 6):
                session_key = f'Session{session_num}DateUtc'
                session_name_key = f'Session{session_num}'
                
                if session_key in event and not pd.isna(event[session_key]):
                    session_time = pd.Timestamp(event[session_key])
                    if session_time.tz is None:
                        session_time = session_time.tz_localize('UTC')
                    
                    # Session duration estimates (in hours)
                    duration_map = {
                        'Practice 1': 1.5,
                        'Practice 2': 1.5, 
                        'Practice 3': 1,
                        'Sprint Qualifying': 1,
                        'Sprint': 1,
                        'Qualifying': 1,
                        'Race': 2
                    }
                    
                    session_name = event[session_name_key]
                    duration = duration_map.get(session_name, 1.5)
                    session_end = session_time + timedelta(hours=duration)
                    
                    # Check if session is currently active (started but not finished)
                    if session_time <= now <= session_end:
                        active_sessions.append({
                            'event_name': event['EventName'],
                            'session_name': session_name,
                            'start_time': session_time,
                            'end_time': session_end,
                            'round': event['RoundNumber']
                        })
                    # Check if session starts in the next 24 hours
                    elif session_time > now and session_time <= now + timedelta(hours=24):
                        upcoming_sessions.append({
                            'event_name': event['EventName'],
                            'session_name': session_name,
                            'start_time': session_time,
                            'end_time': session_end,
                            'round': event['RoundNumber']
                        })
        
        return active_sessions, upcoming_sessions
        
    except Exception as e:
        logger.error(f"Error getting F1 sessions: {e}")
        return [], []

def is_f1_session_active():
    """Check if any F1 session is currently active"""
    active_sessions, _ = get_current_f1_sessions()
    return len(active_sessions) > 0

def should_update_data():
    """Check if we should update data based on races completed"""
    global championship_data
    
    try:
        current_year = datetime.now().year
        schedule = fastf1.get_event_schedule(current_year)
        
        # Count completed races
        races_completed = 0
        now = pd.Timestamp.now(tz='UTC')
        
        for idx, event in schedule.iterrows():
            if event['EventFormat'] == 'testing':
                continue
            
            race_date = pd.Timestamp(event['Session5DateUtc'])
            if pd.isna(race_date):
                continue
            if race_date.tz is None:
                race_date = race_date.tz_localize('UTC')
            
            if race_date < now:
                races_completed += 1
        
        # Check if more races have been completed since last update
        if championship_data['races_completed'] < races_completed:
            logger.info(f"New race detected! {races_completed} races now complete (was {championship_data['races_completed']})")
            return True
        
        return False
    except Exception as e:
        logger.error(f"Error checking for updates: {e}")
        return True  # Update on error to be safe

def fetch_f1_data(year=None):
    """Fetch F1 season data from FastF1 API for a specific year"""
    global championship_data, seasons_data
    
    if year is None:
        year = datetime.now().year
    
    # For current year, check if we need to update
    if year == datetime.now().year:
        if championship_data['last_update'] is not None:
            if not should_update_data():
                logger.info("No new races detected, using cached data")
                return
    
    # Check if we already have complete data for past seasons
    if year < datetime.now().year and year in seasons_data:
        if seasons_data[year].get('season_complete', False):
            logger.info(f"Using cached complete data for {year} season")
            return seasons_data[year]
    
    try:
        logger.info(f"Fetching F1 data for {year}...")
        
        # Get the season schedule for the specified year
        schedule = fastf1.get_event_schedule(year)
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
            race_date = pd.Timestamp(event['Session5DateUtc'])
            if pd.isna(race_date):
                continue
            
            # Make race_date timezone aware if it isn't already
            if race_date.tz is None:
                race_date = race_date.tz_localize('UTC')
            
            if race_date > pd.Timestamp.now(tz='UTC'):
                continue
                
            try:
                # Get race session
                session = fastf1.get_session(year, event['RoundNumber'], 'R')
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
        
        # Calculate championship odds only for current season
        odds = {}
        if year == datetime.now().year:
            odds = calculate_championship_odds(standings_list, races_completed, total_races)
        
        # Prepare season data
        season_data = {
            'last_update': datetime.now().isoformat(),
            'driver_standings': standings_list,
            'championship_odds': odds,
            'race_positions': race_positions,
            'races_completed': races_completed,
            'total_races': total_races,
            'year': year,
            'season_complete': races_completed == total_races
        }
        
        # Store in appropriate place
        if year == datetime.now().year:
            championship_data = season_data
        
        # Always cache the season data
        seasons_data[year] = season_data
        
        logger.info(f"Data updated successfully for {year}. {races_completed}/{total_races} races completed")
        
        return season_data
        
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
@app.route('/api/data/<int:year>')
def get_data(year=None):
    """API endpoint for fetching data for a specific year"""
    global seasons_data
    
    if year is None:
        year = datetime.now().year
    
    # Fetch data if not cached
    if year not in seasons_data:
        season_data = fetch_f1_data(year)
        if season_data is None:
            return jsonify({'error': f'No data available for {year}'}), 404
    
    # Get the data for the requested year
    if year == datetime.now().year:
        data = championship_data.copy()
    else:
        data = seasons_data.get(year, {}).copy()
    
    # Add next race info only for current year
    if year == datetime.now().year:
        next_race = get_next_race_date()
        if next_race:
            data['next_race_date'] = next_race.isoformat()
        else:
            data['next_race_date'] = None
        
        # Add current session status
        active_sessions, upcoming_sessions = get_current_f1_sessions()
        data['active_sessions'] = active_sessions
        data['upcoming_sessions'] = upcoming_sessions[:3]  # Next 3 sessions
        data['is_session_active'] = len(active_sessions) > 0
    
    # Add available years list
    available_years = list(range(2020, datetime.now().year + 1))
    data['available_years'] = available_years
    
    return jsonify(data)

@app.route('/api/charts')
@app.route('/api/charts/<int:year>')
def get_charts(year=None):
    """Generate Plotly charts for visualization"""
    global seasons_data
    
    if year is None:
        year = datetime.now().year
    
    # Get data for the requested year
    if year == datetime.now().year:
        data = championship_data
    else:
        data = seasons_data.get(year, {})
    
    if not data or not data.get('driver_standings'):
        return jsonify({'odds_chart': None, 'progression_chart': None})
    
    # Championship Odds Bar Chart (only for current year)
    standings = data['driver_standings']
    odds = data.get('championship_odds', {})
    
    # Only create odds chart for current year
    odds_chart = None
    if year == datetime.now().year and odds:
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
            title=f'{year} F1 Championship Win Probability',
            xaxis_title='Driver',
            yaxis_title='Win Probability (%)',
            template='plotly_dark',
            height=500,
            showlegend=False
        )
    
    # Points chart for historical seasons
    elif year < datetime.now().year:
        drivers = [d['abbreviation'] for d in standings[:10]]  # Top 10 drivers
        points = [d['points'] for d in standings[:10]]
        
        odds_chart = go.Figure(data=[
            go.Bar(
                x=drivers,
                y=points,
                text=[f'{p} pts' for p in points],
                textposition='auto',
                marker_color=['#FFD700' if i == 0 else '#C0C0C0' if i == 1 else '#CD7F32' if i == 2 else '#4ECDC4' 
                             for i in range(len(drivers))],
                hovertemplate='<b>%{x}</b><br>Points: %{y}<extra></extra>'
            )
        ])
        
        odds_chart.update_layout(
            title=f'{year} F1 Championship Final Standings',
            xaxis_title='Driver',
            yaxis_title='Points',
            template='plotly_dark',
            height=500,
            showlegend=False
        )
    
    # Driver Position Progression Line Chart
    race_positions = data.get('race_positions', {})
    
    if race_positions:
        races = list(race_positions.keys())
        
        # Define color scheme for better distinction
        colors = [
            '#FFD700',  # Gold for 1st
            '#C0C0C0',  # Silver for 2nd
            '#CD7F32',  # Bronze for 3rd
            '#FF6B6B',  # Red for 4th
            '#4ECDC4',  # Teal for 5th
            '#95E77E',  # Green
            '#FFA07A',  # Light salmon
            '#87CEEB',  # Sky blue
            '#DDA0DD',  # Plum
            '#F0E68C'   # Khaki
        ]
        
        # Create traces for top drivers (reduced to 5 by default for clarity)
        traces = []
        for idx, driver in enumerate(standings[:5]):  # Reduced from 10 to 5
            driver_abbr = driver['abbreviation']
            positions = []
            
            for race in races:
                if driver_abbr in race_positions[race]:
                    positions.append(race_positions[race][driver_abbr])
                else:
                    positions.append(None)
            
            if any(p is not None for p in positions):
                # Thinner lines for cleaner look
                line_width = 1.5
                marker_size = 6
                
                traces.append(go.Scatter(
                    x=races,
                    y=positions,
                    mode='lines+markers',
                    name=f"{driver_abbr} (P{idx+1})",
                    line=dict(
                        width=line_width,
                        color=colors[idx],
                        dash='dot'  # Dotted lines for all
                    ),
                    marker=dict(
                        size=marker_size,
                        color=colors[idx],
                        line=dict(color='white', width=0.5)
                    ),
                    hovertemplate='<b>%{fullData.name}</b><br>%{x}<br>Position: P%{y}<extra></extra>',
                    visible=True
                ))
        
        # Add remaining drivers (6-10) as hidden traces that can be toggled
        for idx, driver in enumerate(standings[5:10], start=5):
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
                    name=f"{driver_abbr} (P{idx+1})",
                    line=dict(
                        width=1.5,
                        color=colors[idx],
                        dash='dot'  # Dotted line for lower positions
                    ),
                    marker=dict(
                        size=5,
                        color=colors[idx],
                        line=dict(color='white', width=0.5)
                    ),
                    hovertemplate='<b>%{fullData.name}</b><br>%{x}<br>Position: P%{y}<extra></extra>',
                    visible='legendonly'  # Hidden by default, can be toggled via legend
                ))
        
        progression_chart = go.Figure(data=traces)
        
        progression_chart.update_layout(
            title=f'{year} Driver Championship Position by Race',
            xaxis_title='Race',
            yaxis_title='Position',
            yaxis=dict(
                autorange='reversed',
                dtick=1,
                range=[0.5, 20.5],
                gridcolor='rgba(255,255,255,0.1)'
            ),
            xaxis=dict(
                tickangle=45,
                gridcolor='rgba(255,255,255,0.1)'
            ),
            template='plotly_dark',
            height=600,
            hovermode='x unified',
            legend=dict(
                orientation="v",
                yanchor="middle",
                y=0.5,
                xanchor="left",
                x=1.02,
                bgcolor="rgba(0,0,0,0.5)",
                bordercolor="rgba(255,255,255,0.3)",
                borderwidth=1
            ),
            margin=dict(r=150)  # More space for legend
        )
    else:
        progression_chart = None
    
    odds_json = json.dumps(odds_chart, cls=plotly.utils.PlotlyJSONEncoder) if odds_chart else None
    progression_json = json.dumps(progression_chart, cls=plotly.utils.PlotlyJSONEncoder) if progression_chart else None
    
    return jsonify({
        'odds_chart': odds_json,
        'progression_chart': progression_json
    })

def smart_update_check():
    """Smart update logic - only fetch during F1 sessions or after races"""
    try:
        active_sessions, upcoming_sessions = get_current_f1_sessions()
        
        if active_sessions:
            # F1 session is active - update data
            logger.info(f"F1 session active: {active_sessions[0]['session_name']} at {active_sessions[0]['event_name']}")
            fetch_f1_data()
        elif upcoming_sessions:
            # Session starting soon - check if we need to update
            next_session = min(upcoming_sessions, key=lambda s: s['start_time'])
            time_until_session = next_session['start_time'] - pd.Timestamp.now(tz='UTC')
            
            if time_until_session.total_seconds() < 3600:  # Less than 1 hour
                logger.info(f"F1 session starting soon: {next_session['session_name']} in {time_until_session}")
                fetch_f1_data()  # Pre-emptive update
            else:
                logger.info(f"No immediate F1 activity. Next session: {next_session['session_name']} in {time_until_session}")
        else:
            # No sessions today - check if we missed any completed races
            if should_update_data():
                logger.info("Checking for completed races...")
                fetch_f1_data()
            else:
                logger.info("No F1 sessions active and no new races to process")
                
    except Exception as e:
        logger.error(f"Error in smart update check: {e}")
        # Fallback - try to update anyway
        fetch_f1_data()

# Remove old fixed-schedule job if it exists
try:
    scheduler.remove_job('fetch_f1_data')
except:
    pass

# Smart scheduling: Check every 10 minutes but only update when necessary
scheduler.add_job(
    func=smart_update_check,
    trigger="interval",
    minutes=10,
    id='smart_f1_update',
    name='Smart F1 data updates during sessions',
    replace_existing=True
)

# Initial data fetch for current year
fetch_f1_data()

# Pre-fetch historical data (2020-2023) in background
def preload_historical_data():
    """Pre-load historical season data for better performance"""
    historical_years = [2020, 2021, 2022, 2023]
    for year in historical_years:
        if year != datetime.now().year:
            try:
                logger.info(f"Pre-loading historical data for {year}...")
                fetch_f1_data(year)
            except Exception as e:
                logger.warning(f"Could not pre-load data for {year}: {e}")

# Schedule historical data pre-loading
scheduler.add_job(
    func=preload_historical_data,
    trigger="interval",
    hours=24,  # Pre-load historical data once per day
    id='preload_historical_data',
    name='Pre-load historical F1 data',
    replace_existing=True
)

# Initial historical data load
preload_historical_data()

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5050)
