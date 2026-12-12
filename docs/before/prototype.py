"""Initial synchronous slice. Run with python3 docs/before/prototype.py."""
import json
from datetime import datetime, timedelta
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo


def earliest(fetch=urlopen, today=None):
    zone = "America/Los_Angeles"
    today = today or datetime.now(ZoneInfo(zone)).date()
    tomorrow = (today + timedelta(days=1)).isoformat()
    query = urlencode(dict(latitude=33.68, longitude=-117.83, timezone=zone,
                           forecast_days=2,
                           hourly="precipitation_probability,relative_humidity_2m,wind_speed_10m"))
    with fetch("https://api.open-meteo.com/v1/forecast?" + query, timeout=8) as response:
        data = json.load(response)["hourly"]
    for start in range(8, 16):
        i = data["time"].index(f"{tomorrow}T{start:02d}:00")
        rain = max(data["precipitation_probability"][i:i+3])
        humidity = sum(data["relative_humidity_2m"][i:i+3]) / 3
        wind = sum(data["wind_speed_10m"][i:i+3]) / 3
        if rain < 30 and (humidity < 70 or (humidity < 80 and wind >= 10)):
            return start
    return None


if __name__ == "__main__":
    print("First eligible start hour in Irvine:", earliest())
