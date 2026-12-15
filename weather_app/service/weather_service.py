from datetime import datetime, timedelta, timezone
import requests


AQI_MAPPING = {1: "Good", 2: "Fair", 3: "Moderate", 4: "Poor", 5: "Very Poor"}

WMO_WEATHER_MAP = {
    0: ("Clear Sky", "clear", "01"),
    1: ("Mainly Clear", "clear", "01"),
    2: ("Partly Cloudy", "clouds", "02"),
    3: ("Overcast Clouds", "clouds", "04"),
    45: ("Fog", "fog", "50"),
    48: ("Depositing Rime Fog", "fog", "50"),
    51: ("Light Drizzle", "drizzle", "09"),
    53: ("Moderate Drizzle", "drizzle", "09"),
    55: ("Dense Drizzle", "drizzle", "09"),
    56: ("Freezing Drizzle", "drizzle", "09"),
    57: ("Dense Freezing Drizzle", "drizzle", "09"),
    61: ("Slight Rain", "rain", "10"),
    63: ("Moderate Rain", "rain", "10"),
    65: ("Heavy Rain", "rain", "10"),
    66: ("Freezing Rain", "rain", "10"),
    67: ("Heavy Freezing Rain", "rain", "10"),
    71: ("Slight Snow", "snow", "13"),
    73: ("Moderate Snow", "snow", "13"),
    75: ("Heavy Snow", "snow", "13"),
    77: ("Snow Grains", "snow", "13"),
    80: ("Slight Rain Showers", "rain", "09"),
    81: ("Moderate Rain Showers", "rain", "09"),
    82: ("Violent Rain Showers", "rain", "09"),
    85: ("Slight Snow Showers", "snow", "13"),
    86: ("Heavy Snow Showers", "snow", "13"),
    95: ("Thunderstorm", "thunderstorm", "11"),
    96: ("Thunderstorm With Hail", "thunderstorm", "11"),
    99: ("Heavy Thunderstorm", "thunderstorm", "11"),
}


def _format_forecast_date(date_str, index):
    """Formats YYYY-MM-DD into a clear weekday/Today label and '15 Dec' date."""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        day_name = "Today" if index == 0 else dt.strftime("%a")
        short_date = dt.strftime("%d %b").lstrip("0")
        return day_name, short_date
    except ValueError:
        return "", date_str


def _has_api_key(api_key):
    return bool(api_key and str(api_key).strip() and api_key != "openweathermap_api_key_here")


def _map_wmo_weather(code, is_day=1):
    description, weather_type, icon_base = WMO_WEATHER_MAP.get(code, ("Cloudy", "clouds", "03"))
    suffix = "d" if is_day else "n"
    if weather_type == "clear":
        weather_type = "clear-day" if is_day else "clear-night"
    elif weather_type == "clouds" and icon_base == "02":
        weather_type = "clouds-day" if is_day else "clouds-night"
    return description, weather_type, f"{icon_base}{suffix}"


def _map_european_aqi(eu_aqi):
    if eu_aqi is None:
        return 1
    if eu_aqi <= 20:
        return 1
    if eu_aqi <= 40:
        return 2
    if eu_aqi <= 60:
        return 3
    if eu_aqi <= 80:
        return 4
    return 5


def _build_daily_item(date_str, wmo_code, temp_max, temp_min, wind_max, precip, is_today=False):
    description, _, day_icon = _map_wmo_weather(wmo_code, 1)
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        day_name = "Today" if is_today else dt.strftime("%a")
        short_date = dt.strftime("%d %b").lstrip("0")
    except ValueError:
        day_name, short_date = "", date_str
    return {
        "day_name": day_name,
        "date": short_date,
        "full_date": date_str,
        "temp": round(temp_max, 1) if temp_max is not None else 0,
        "temp_min": round(temp_min, 1) if temp_min is not None else 0,
        "weather": description,
        "wind": round(wind_max or 0.0, 1),
        "precip": round(precip or 0.0, 1),
        "icon": day_icon,
    }


def _fetch_open_meteo_history(lat, lon):
    """Fetches past 7 days daily and hourly weather history from Open-Meteo."""
    try:
        res = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "hourly": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,precipitation",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
                "wind_speed_unit": "ms",
                "past_days": 7,
                "forecast_days": 1,
                "timezone": "auto",
            },
            timeout=5,
        )
        res.raise_for_status()
        payload = res.json()
        daily = payload.get("daily", {})
        times = daily.get("time", [])
        today_str = times[-1] if times else ""
        history_daily = []
        for date_str, wmo, tmax, tmin, precip, wind in zip(
            times,
            daily.get("weather_code", []),
            daily.get("temperature_2m_max", []),
            daily.get("temperature_2m_min", []),
            daily.get("precipitation_sum", []),
            daily.get("wind_speed_10m_max", []),
        ):
            if date_str < today_str:
                history_daily.append(_build_daily_item(date_str, wmo, tmax, tmin, wind, precip))
        hourly_points = _extract_hourly_points(payload.get("hourly", {}))
        history_hourly = [p for p in hourly_points if p["full_date"] < today_str]
        return history_daily, history_hourly
    except Exception:
        return [], []


def _build_hourly_point(t_str, temp, hum, wmo, wind, precip):
    date_part, time_part = (t_str.split("T") + [""])[:2]
    desc, _, _ = _map_wmo_weather(wmo, 1)
    try:
        dt = datetime.strptime(date_part, "%Y-%m-%d")
        short_date = dt.strftime("%d %b").lstrip("0")
        day_name = dt.strftime("%a")
    except ValueError:
        short_date, day_name = date_part, ""
    try:
        display_time = datetime.strptime(time_part, "%H:%M").strftime("%I:%M %p").lstrip("0")
    except ValueError:
        display_time = time_part
    return {
        "full_date": date_part,
        "date": short_date,
        "day_name": day_name,
        "time": display_time,
        "is_day_start": time_part == "00:00",
        "temp": round(temp, 1),
        "humidity": round(hum) if hum is not None else 0,
        "wind": round(wind or 0.0, 1),
        "precip": round(precip or 0.0, 1),
        "weather": desc,
    }


def _extract_hourly_points(hourly):
    points = []
    for t_str, temp, hum, wmo, wind, precip in zip(
        hourly.get("time", []),
        hourly.get("temperature_2m", []),
        hourly.get("relative_humidity_2m", []),
        hourly.get("weather_code", []),
        hourly.get("wind_speed_10m", []),
        hourly.get("precipitation", []),
    ):
        if temp is not None:
            points.append(_build_hourly_point(t_str, temp, hum, wmo, wind, precip))
    return points


def get_hourly_history(lat, lon, date_str):
    """Fetches 24-hour weather history for a specific date (YYYY-MM-DD) at (lat, lon)."""
    try:
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return {"success": False, "error": "Please select a valid date (YYYY-MM-DD)."}

    today = datetime.now().date()
    use_forecast_api = target_date >= (today - timedelta(days=5))
    endpoint = (
        "https://api.open-meteo.com/v1/forecast"
        if use_forecast_api
        else "https://archive-api.open-meteo.com/v1/archive"
    )

    try:
        res = requests.get(
            endpoint,
            params={
                "latitude": float(lat),
                "longitude": float(lon),
                "start_date": date_str,
                "end_date": date_str,
                "hourly": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,precipitation",
                "wind_speed_unit": "ms",
                "timezone": "auto",
            },
            timeout=6,
        )
        res.raise_for_status()
        points = _extract_hourly_points(res.json().get("hourly", {}))

        if not points:
            return {"success": False, "error": "No historical data available for that date."}

        return {
            "success": True,
            "date": target_date.strftime("%d %b %Y").lstrip("0"),
            "points": points,
        }
    except requests.exceptions.Timeout:
        return {"success": False, "error": "Timed out fetching historical data."}
    except requests.exceptions.RequestException:
        return {"success": False, "error": "Unable to fetch historical weather for that date."}


def _get_open_meteo_weather(city_name=None, lat=None, lon=None):
    """Fallback weather + AQI provider using Open-Meteo (no API key required)."""
    try:
        resolved_name = city_name
        if lat is None or lon is None:
            if not city_name:
                return {"success": False, "error": "Please enter a city name."}
            geo_res = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city_name, "count": 1, "language": "en", "format": "json"},
                timeout=5,
            )
            geo_res.raise_for_status()
            results = geo_res.json().get("results")
            if not results:
                return {"success": False, "error": "City not found. Please check your spelling."}
            place = results[0]
            lat = place["latitude"]
            lon = place["longitude"]
            resolved_name = place["name"]
        else:
            lat = float(lat)
            lon = float(lon)
            resolved_name = f"Location ({lat:.2f}, {lon:.2f})"
            try:
                rev_res = requests.get(
                    "https://nominatim.openstreetmap.org/reverse",
                    params={"lat": lat, "lon": lon, "format": "jsonv2"},
                    headers={"User-Agent": "WeatherDashboard/1.0"},
                    timeout=3,
                )
                if rev_res.ok:
                    addr = rev_res.json().get("address", {})
                    resolved_name = (
                        addr.get("city")
                        or addr.get("town")
                        or addr.get("village")
                        or addr.get("state")
                        or resolved_name
                    )
            except requests.exceptions.RequestException:
                pass

        fore_res = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,pressure_msl,wind_speed_10m",
                "hourly": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,precipitation",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
                "wind_speed_unit": "ms",
                "past_days": 7,
                "forecast_days": 5,
                "timezone": "auto",
            },
            timeout=5,
        )
        fore_res.raise_for_status()
        fore_data = fore_res.json()
        current = fore_data["current"]
        daily = fore_data["daily"]
        current_time_raw = current.get("time", "")
        today_str, current_hm = (current_time_raw.split("T") + ["00:00"])[:2]
        try:
            updated_at = datetime.strptime(current_hm, "%H:%M").strftime("%I:%M %p").lstrip("0")
        except ValueError:
            updated_at = current_hm
        current_hour_prefix = current_hm.split(":")[0] + ":00"
        try:
            current_hour_display = datetime.strptime(current_hour_prefix, "%H:%M").strftime("%I:%M %p").lstrip("0")
        except ValueError:
            current_hour_display = updated_at

        hourly_points = _extract_hourly_points(fore_data.get("hourly", {}))
        history_hourly = [p for p in hourly_points if p["full_date"] < today_str]
        forecast_hourly = [p for p in hourly_points if p["full_date"] >= today_str]
        current_forecast_index = next(
            (i for i, p in enumerate(forecast_hourly) if p["full_date"] == today_str and p["time"] == current_hour_display),
            0,
        )

        description, weather_type, icon = _map_wmo_weather(
            current.get("weather_code"),
            current.get("is_day", 1),
        )

        daily_forecast = []
        history_daily = []
        for date_str, wmo_code, temp_max, temp_min, precip, wind_max in zip(
            daily.get("time", []),
            daily.get("weather_code", []),
            daily.get("temperature_2m_max", []),
            daily.get("temperature_2m_min", []),
            daily.get("precipitation_sum", []),
            daily.get("wind_speed_10m_max", []),
        ):
            if date_str < today_str:
                history_daily.append(
                    _build_daily_item(date_str, wmo_code, temp_max, temp_min, wind_max, precip)
                )
            else:
                daily_forecast.append(
                    _build_daily_item(
                        date_str, wmo_code, temp_max, temp_min, wind_max, precip,
                        is_today=(date_str == today_str),
                    )
                )

        aqi_val = 1
        pm25 = 0.0
        pm10 = 0.0
        try:
            aqi_res = requests.get(
                "https://air-quality-api.open-meteo.com/v1/air-quality",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "european_aqi,pm2_5,pm10",
                },
                timeout=5,
            )
            if aqi_res.ok:
                aqi_current = aqi_res.json().get("current", {})
                aqi_val = _map_european_aqi(aqi_current.get("european_aqi"))
                pm25 = round(aqi_current.get("pm2_5") or 0.0, 2)
                pm10 = round(aqi_current.get("pm10") or 0.0, 2)
        except requests.exceptions.RequestException:
            pass

        return {
            "success": True,
            "city": resolved_name,
            "lat": lat,
            "lon": lon,
            "updated_at": updated_at,
            "source": "Open-Meteo Live",
            "current_forecast_index": current_forecast_index,
            "temp": round(current["temperature_2m"], 1),
            "weather": description,
            "weather_type": weather_type,
            "icon": icon,
            "humidity": round(current["relative_humidity_2m"]),
            "wind": round(current["wind_speed_10m"], 1),
            "feels_like": round(current["apparent_temperature"], 1),
            "pressure": round(current["pressure_msl"], 1),
            "forecast": daily_forecast,
            "history_daily": history_daily,
            "forecast_hourly": forecast_hourly,
            "history_hourly": history_hourly,
            "aqi": aqi_val,
            "aqi_text": AQI_MAPPING.get(aqi_val, "Unknown"),
            "pm25": pm25,
            "pm10": pm10,
        }

    except requests.exceptions.Timeout:
        return {"success": False, "error": "API timeout. The weather service is taking too long."}
    except requests.exceptions.HTTPError as e:
        return {"success": False, "error": f"API Error: Received status code {e.response.status_code}"}
    except requests.exceptions.ConnectionError:
        return {"success": False, "error": "Network error. Please check your internet connection."}
    except requests.exceptions.RequestException:
        return {"success": False, "error": "A network error occurred while fetching data."}
    except Exception:
        return {"success": False, "error": "An unexpected internal error occurred."}


def get_city_suggestions(api_key, query):
    """Returns autocomplete city suggestions using OWM or Open-Meteo fallback."""
    if len(query) < 3:
        return []

    try:
        if _has_api_key(api_key):
            url = f"http://api.openweathermap.org/geo/1.0/direct?q={query}&limit=5&appid={api_key}"
            res = requests.get(url, timeout=3)
            res.raise_for_status()
            suggestions = []
            for item in res.json():
                label = f"{item.get('name')}, {item.get('state', '')}, {item.get('country', '')}".replace(", ,", ",")
                if label not in suggestions:
                    suggestions.append(label)
            return suggestions

        res = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": query, "count": 5, "language": "en", "format": "json"},
            timeout=3,
        )
        res.raise_for_status()
        suggestions = []
        for item in res.json().get("results", []):
            parts = [item.get("name"), item.get("admin1"), item.get("country")]
            label = ", ".join(p for p in parts if p)
            if label and label not in suggestions:
                suggestions.append(label)
        return suggestions
    except Exception:
        return []


def get_weather_data(api_key, city_name=None, lat=None, lon=None):
    """Fetches weather + AQI and applies professional error handling."""
    if not _has_api_key(api_key):
        return _get_open_meteo_weather(city_name=city_name, lat=lat, lon=lon)

    base_url = "https://api.openweathermap.org/data/2.5"
    query = f"lat={lat}&lon={lon}" if lat else f"q={city_name}"

    try:
        # 1. Fetch Current Weather
        curr_res = requests.get(f"{base_url}/weather?{query}&appid={api_key}&units=metric", timeout=5)
        curr_res.raise_for_status()
        curr_data = curr_res.json()

        # Dynamic Background Logic
        api_icon = curr_data["weather"][0]["icon"]
        background_classes = {
            '01d': 'clear-day', '01n': 'clear-night',
            '02d': 'clouds-day', '02n': 'clouds-night',
        }
        weather_type = background_classes.get(api_icon, curr_data["weather"][0]["main"].lower())

        # 2. Fetch 5-Day Forecast
        fore_res = requests.get(f"{base_url}/forecast?{query}&appid={api_key}&units=metric", timeout=5)
        fore_res.raise_for_status()
        fore_data = fore_res.json()

        daily_forecast = []
        for idx, i in enumerate(range(0, len(fore_data['list']), 8)):
            day = fore_data['list'][i]
            date_str = day['dt_txt'].split(" ")[0]
            day_name, short_date = _format_forecast_date(date_str, idx)
            daily_forecast.append({
                "day_name": day_name,
                "date": short_date,
                "full_date": date_str,
                "temp": round(day['main']['temp'], 1),
                "temp_min": round(day['main'].get('temp_min', day['main']['temp']), 1),
                "weather": day['weather'][0]['description'].title(),
                "wind": round(day.get('wind', {}).get('speed', 0.0), 1),
                "precip": round(day.get('rain', {}).get('3h', 0.0), 1),
                "icon": day['weather'][0]['icon']
            })

        forecast_hourly = []
        tz_offset = fore_data.get('city', {}).get('timezone', 0)
        for idx, item in enumerate(fore_data.get('list', [])):
            local_dt = datetime.fromtimestamp(item['dt'] + tz_offset, tz=timezone.utc)
            forecast_hourly.append({
                "full_date": local_dt.strftime("%Y-%m-%d"),
                "date": local_dt.strftime("%d %b").lstrip("0"),
                "day_name": local_dt.strftime("%a"),
                "time": local_dt.strftime("%I:%M %p").lstrip("0"),
                "is_day_start": idx == 0 or local_dt.hour < 3,
                "temp": round(item['main']['temp'], 1),
                "humidity": round(item['main'].get('humidity', 0)),
                "wind": round(item.get('wind', {}).get('speed', 0.0), 1),
                "precip": round(item.get('rain', {}).get('3h', 0.0), 1),
                "weather": item['weather'][0]['description'].title(),
            })

        # Fetch Air Quality Index (AQI)
        # We use the exact coordinates returned from the first API call
        city_lat = curr_data['coord']['lat']
        city_lon = curr_data['coord']['lon']

        aqi_res = requests.get(f"{base_url}/air_pollution?lat={city_lat}&lon={city_lon}&appid={api_key}", timeout=5)
        aqi_res.raise_for_status()
        aqi_data = aqi_res.json()

        aqi_val = aqi_data['list'][0]['main']['aqi']
        aqi_mapping = {1: "Good", 2: "Fair", 3: "Moderate", 4: "Poor", 5: "Very Poor"}
        history_daily, history_hourly = _fetch_open_meteo_history(city_lat, city_lon)
        obs_dt = datetime.fromtimestamp(curr_data.get('dt', 0) + curr_data.get('timezone', 0), tz=timezone.utc)
        updated_at = obs_dt.strftime("%I:%M %p").lstrip("0")

        return {
            "success": True,
            "city": curr_data["name"],
            "lat": city_lat,
            "lon": city_lon,
            "updated_at": updated_at,
            "source": "OpenWeatherMap Live",
            "current_forecast_index": 0,
            "temp": round(curr_data["main"]["temp"], 1),
            "weather": curr_data["weather"][0]["description"].title(),
            "weather_type": weather_type,
            "icon": api_icon,
            "humidity": curr_data["main"]["humidity"],
            "wind": round(curr_data["wind"]["speed"], 1),
            "feels_like": round(curr_data["main"]["feels_like"], 1),
            "pressure": curr_data["main"]["pressure"],
            "forecast": daily_forecast,
            "history_daily": history_daily,
            "forecast_hourly": forecast_hourly,
            "history_hourly": history_hourly,
            # Pass the new AQI data to the frontend
            "aqi": aqi_val,
            "aqi_text": aqi_mapping.get(aqi_val, "Unknown"),
            "pm25": aqi_data['list'][0]['components']['pm2_5'],
            "pm10": aqi_data['list'][0]['components']['pm10']
        }

        # Error Handling
    except requests.exceptions.Timeout:
            # Handles when the OpenWeatherMap server is too slow
            return {"success": False, "error": "API timeout. The weather service is taking too long."}

    except requests.exceptions.HTTPError as e:
        # Handles specific API rejection codes
        if e.response.status_code == 404:
            return {"success": False, "error": "City not found. Please check your spelling."}
        elif e.response.status_code == 401:
            return {"success": False, "error": "Invalid API Key. Please check your configuration."}
        else:
            return {"success": False, "error": f"API Error: Received status code {e.response.status_code}"}

    except requests.exceptions.ConnectionError:
        # Handles when the user's internet is down
        return {"success": False, "error": "Network error. Please check your internet connection."}

    except requests.exceptions.RequestException:
        # A catch-all for any other requests-related issue
        return {"success": False, "error": "A network error occurred while fetching data."}

    except Exception as e:
        # A final safety net for internal code bugs
        return {"success": False, "error": "An unexpected internal error occurred."}