import requests

ESP32_IP = "10.80.37.12"

url = f"http://{ESP32_IP}/signal"

data = {
    "signals": [
        {"id": "SIGNAL_1", "state": "green"},
        {"id": "SIGNAL_2", "state": "red"},
        {"id": "SIGNAL_3", "state": "red"},
        {"id": "SIGNAL_4", "state": "red"}
    ]
}

try:
    response = requests.post(url, json=data)

    print("Status:", response.status_code)
    print("Response:", response.text)

except Exception as e:
    print("ERROR:", e)