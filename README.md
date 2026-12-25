# IoT-Based Smart Energy Monitoring and Power Management System

Voltwise is a full-stack Flask application for simulated or ESP32-fed energy readings. It includes secure user accounts, a live dashboard, consumption and bill estimates, reports, alerts, and administrator user management. SQLite is initialized automatically on first run.

## Project structure

```text
Smart_Energy_Monitoring/
├── app.py
├── config.py
├── database.py
├── requirements.txt
├── requirements-mqtt.txt       # Optional MQTT bridge dependency
├── mqtt_bridge.py              # Optional MQTT-to-REST bridge
├── README.md
├── tests/
│   └── test_app.py
├── database/
│   ├── energy.sql
│   └── .gitkeep
├── images/
│   └── .gitkeep
├── static/
│   ├── css/style.css
│   └── js/script.js
└── templates/
    ├── admin.html
    ├── alerts.html
    ├── base.html
    ├── dashboard.html
    ├── error.html
    ├── index.html
    ├── login.html
    ├── monitoring.html
    ├── register.html
    └── reports.html
```

## Run in Windows and VS Code

1. Open this folder in VS Code (`File > Open Folder`) and open its integrated PowerShell terminal.
2. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that terminal, then activate again. Alternatively, use `.\.venv\Scripts\python.exe` instead of activating.

3. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Set a stable session secret and create the first administrator account:

   ```powershell
   $env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
   python -m flask --app app create-admin
   ```

   The administrator command prompts for a username, email, and password. Passwords must be at least 10 characters. Regular users can register from the home page.

5. Start the development server and open `http://127.0.0.1:5000`:

   ```powershell
   python -m flask --app app run --debug
   ```

The SQLite database is created at `database/energy.db` on first launch. The simulator is enabled by default and produces a new reading every three seconds while the dashboard or monitoring page is open. Set `SIMULATE_SENSOR=false` to stop simulated readings and use device/API readings instead. Set `ELECTRICITY_RATE` to change the bill estimate per kWh.

Run the included integration tests with `python -m unittest discover -s tests`.

## ESP32 REST API

Configure the same API token in the Flask server and ESP32 client before sending readings. For example, in the PowerShell server terminal:

```powershell
$env:ENERGY_API_TOKEN = "replace-with-a-long-random-token"
$env:SIMULATE_SENSOR = "false"
python -m flask --app app run
```

Send JSON to `POST /api/readings` with the `X-API-Key` header:

```json
{
  "device_id": "esp32-kitchen",
  "voltage": 230.2,
  "current": 1.42,
  "power": 326.9,
  "energy_kwh": 12.75
}
```

`voltage`, `current`, and `energy_kwh` are required finite numbers; `power` is optional and defaults to voltage multiplied by current. If your device reports a cumulative energy meter, send its cumulative kWh value. Readings are validated and stored with the device ID. High power (>2000 W), voltage outside 207–253 V, and current above 10 A create alerts. `GET /api/readings` and `GET /api/status` require a signed-in user.

The app binds to localhost by default. For a device on the same LAN, run Flask with `--host 0.0.0.0`, allow the selected port in your firewall, and use the computer's LAN IP in the ESP32 endpoint. Use a strong `SECRET_KEY` and `ENERGY_API_TOKEN`, do not expose the development server directly to the public internet, and enable `COOKIE_SECURE=true` only when serving over HTTPS.

## Optional MQTT bridge

The optional bridge subscribes to an MQTT topic and forwards each JSON sensor message to the same authenticated REST endpoint. Install its additional dependency:

```powershell
python -m pip install -r requirements-mqtt.txt
$env:ENERGY_API_TOKEN = "the-same-token-configured-for-flask"
$env:ENERGY_MQTT_BROKER = "localhost"
$env:ENERGY_MQTT_TOPIC = "energy/readings"
python mqtt_bridge.py
```

Configure the MQTT publisher to send the same JSON shape as the REST example. The bridge also supports `ENERGY_MQTT_PORT` (default `1883`), `ENERGY_MQTT_USERNAME`, `ENERGY_MQTT_PASSWORD`, and `ENERGY_API_URL` (default `http://127.0.0.1:5000/api/readings`).

## Common issues

- **`No module named flask`:** activate `.venv` and run `python -m pip install -r requirements.txt` using that environment's Python.
- **PowerShell activation is blocked:** use the process-scoped execution-policy command above, or invoke `.venv\Scripts\python.exe -m pip ...` and `.venv\Scripts\python.exe -m flask ...`.
- **Port 5000 is busy:** start with `python -m flask --app app run --port 5001` and open `http://127.0.0.1:5001`.
- **API returns 401:** check that the request's `X-API-Key` exactly matches the server's `ENERGY_API_TOKEN`; a logged-in administrator can also submit readings.
- **API returns 400:** verify valid JSON, finite numeric values within supported ranges, and required `voltage`, `current`, and `energy_kwh` fields.
- **Login/forms report an invalid token:** reload the page and submit its current form; the session-bound CSRF token expires when the session changes.
- **ESP32 cannot connect:** bind Flask to `0.0.0.0`, use the computer's LAN IP (not `127.0.0.1`) on the device, and check firewall rules and the configured API token.
