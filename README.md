# NFC Door Lock — IoT Final Project

Student: Akbarshoh Boymirzayev · SE1-24

ESP32 + RC522 reads an NFC card UID and asks the Flask backend over MQTT
(broker.emqx.io) whether the card is allowed. The backend checks SQLite,
answers granted / denied, and logs every scan. A login-protected web
dashboard shows the live log and lock state, manages the card list and can
unlock the door remotely.

```
ESP32 --check--> MQTT broker --> Flask (SQLite) --result--> MQTT broker --> ESP32
Browser --(login, HTTP)--> Flask --cmd--> MQTT broker --> ESP32
```

## Structure

| Folder | What |
|---|---|
| `backend/app.py` | Flask server: MQTT client, SQLite (`uids`, `logs`), login, `/api/...` routes |
| `backend/templates/` | Frontend: `login.html` and the dashboard `index.html` |
| `firmware/nfc_door.cpp` | ESP32 firmware (PlatformIO / Arduino): RC522, servo, LEDs, MQTT |

## Run

Backend: see `backend/README.md` (`cp .env.example .env`, `pip install -r requirements.txt`, `python app.py`).

Firmware: `cp firmware/secrets.example.h firmware/secrets.h`, fill in WiFi,
then build and upload with PlatformIO (libraries: PubSubClient, MFRC522, ESP32Servo).

## Secrets

No secret is in this archive: backend settings live in `backend/.env`,
WiFi credentials in `firmware/secrets.h`; both are git-ignored and only
their `.example` templates are included.

## Presentation

https://claude.ai/artifact/CZiiAvNzBEvHRW1s8ye8Yh
