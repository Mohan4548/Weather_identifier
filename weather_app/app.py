from flask import Flask, render_template, request, jsonify
import os
import sqlite3
import tempfile
from dotenv import load_dotenv

try:
    from weather_app.service.weather_service import get_weather_data, get_city_suggestions, get_hourly_history
except ImportError:
    from service.weather_service import get_weather_data, get_city_suggestions, get_hourly_history

load_dotenv()
app = Flask(__name__)


@app.after_request
def add_no_cache_headers(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


# SQLITE DATABASE SETUP
DB_PATH = (
    os.path.join(tempfile.gettempdir(), 'weather.db')
    if os.getenv('VERCEL')
    else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'weather.db')
)


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        # UNIQUE ensures not saving "London" 5 times in a row
        conn.execute('''CREATE TABLE IF NOT EXISTS searches 
                        (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                        city TEXT UNIQUE, 
                        last_searched DATETIME DEFAULT CURRENT_TIMESTAMP)''')


init_db()


def add_to_history(city):
    with sqlite3.connect(DB_PATH) as conn:
        # If the city exists, just update the timestamp
        conn.execute(
            'INSERT INTO searches (city, last_searched) VALUES (?, CURRENT_TIMESTAMP) ON CONFLICT(city) DO UPDATE SET last_searched=CURRENT_TIMESTAMP',
            (city,))


def get_history():
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.execute('SELECT city FROM searches ORDER BY last_searched DESC LIMIT 5')
        return [row[0] for row in cur.fetchall()]


@app.route('/', methods=['GET', 'POST'])
def home():
    load_dotenv(override=True)
    api_key = os.getenv("API_KEY")
    weather_result = None
    lat, lon = request.args.get('lat'), request.args.get('lon')
    history = get_history()  # Grab the latest history for the UI

    if request.method == 'POST':
        city_name = request.form.get('city', '').strip()
        if city_name:
            weather_result = get_weather_data(api_key=api_key, city_name=city_name)
            if weather_result and weather_result.get("success"):
                add_to_history(weather_result["city"])  # Save to SQLite
                history = get_history()  # Refresh history list
    elif lat and lon:
        weather_result = get_weather_data(api_key=api_key, lat=lat, lon=lon)

    if weather_result:
        if weather_result.get("success"):
            return render_template('index.html', data=weather_result, history=history)
        else:
            return render_template('index.html', error=weather_result.get("error"), history=history)

    return render_template('index.html', history=history)


@app.route('/autocomplete', methods=['GET'])
def autocomplete():
    load_dotenv(override=True)
    query = request.args.get('q', '')
    api_key = os.getenv("API_KEY")
    return jsonify(get_city_suggestions(api_key, query))


@app.route('/weather-history', methods=['GET'])
def weather_history():
    lat = request.args.get('lat')
    lon = request.args.get('lon')
    date_str = request.args.get('date')
    if lat is None or lon is None or not date_str:
        return jsonify({"success": False, "error": "Missing location or date."}), 400
    result = get_hourly_history(lat, lon, date_str)
    return jsonify(result), (200 if result.get("success") else 400)


if __name__ == '__main__':
    app.run(debug=True)