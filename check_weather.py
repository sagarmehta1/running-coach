"""Pull real ambient weather for the May 23 run via Open-Meteo."""
import json, urllib.request

# Open-Meteo forecast endpoint includes recent past days (better than archive for recent runs)
url = ("https://api.open-meteo.com/v1/forecast"
       "?latitude=41.39068577438593"
       "&longitude=-73.54162492789328"
       "&past_days=3"
       "&forecast_days=1"
       "&hourly=temperature_2m,relative_humidity_2m,wind_speed_10m,apparent_temperature,dew_point_2m"
       "&temperature_unit=fahrenheit"
       "&wind_speed_unit=mph"
       "&timezone=America%2FNew_York")

with urllib.request.urlopen(url, timeout=20) as resp:
    data = json.load(resp)

h = data["hourly"]
times = h["time"]
temp = h["temperature_2m"]
app_temp = h["apparent_temperature"]
rh = h["relative_humidity_2m"]
dew = h["dew_point_2m"]
wind = h["wind_speed_10m"]

print(f"Location: ({data['latitude']}, {data['longitude']}), tz={data['timezone']}")
print(f"\nRun was 2026-05-23 19:24 local. Hourly data around that window:\n")
print(f"{'time':<18} {'temp_F':>7} {'feels_F':>8} {'RH%':>5} {'dew_F':>7} {'wind_mph':>9}")
for i, t in enumerate(times):
    if "2026-05-23T1" in t or "2026-05-23T2" in t:
        print(f"{t:<18} {temp[i]:>7.1f} {app_temp[i]:>8.1f} {rh[i]:>5.0f} {dew[i]:>7.1f} {wind[i]:>9.1f}")
