import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import paho.mqtt.client as mqtt


API_URL = os.environ.get("ENERGY_API_URL", "http://127.0.0.1:5000/api/readings")
API_TOKEN = os.environ.get("ENERGY_API_TOKEN", "")
BROKER = os.environ.get("ENERGY_MQTT_BROKER", "")
PORT = int(os.environ.get("ENERGY_MQTT_PORT", "1883"))
TOPIC = os.environ.get("ENERGY_MQTT_TOPIC", "energy/readings")


def forward_message(_client, _userdata, message):
    try:
        payload = json.loads(message.payload.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("MQTT payload must be a JSON object.")
        request = Request(
            API_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-API-Key": API_TOKEN},
            method="POST",
        )
        with urlopen(request, timeout=10) as response:
            print(f"Forwarded MQTT reading ({response.status}).")
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, HTTPError, URLError) as error:
        print(f"Could not forward MQTT reading: {error}", file=sys.stderr)


def main():
    if not BROKER:
        raise SystemExit("Set ENERGY_MQTT_BROKER to the MQTT broker hostname.")
    if not API_TOKEN:
        raise SystemExit("Set ENERGY_API_TOKEN to the token configured in the Flask server.")
    if not 1 <= PORT <= 65535:
        raise SystemExit("ENERGY_MQTT_PORT must be between 1 and 65535.")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    username = os.environ.get("ENERGY_MQTT_USERNAME")
    if username:
        client.username_pw_set(username, os.environ.get("ENERGY_MQTT_PASSWORD"))
    client.on_message = forward_message
    client.connect(BROKER, PORT, keepalive=60)
    client.subscribe(TOPIC)
    print(f"Listening on {BROKER}:{PORT}, topic {TOPIC}")
    client.loop_forever()


if __name__ == "__main__":
    main()
