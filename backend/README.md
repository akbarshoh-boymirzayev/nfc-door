# NFC Door — Flask backend

ESP32 karta UID'sini MQTT orqali so'raydi, backend SQLite bazadan tekshirib javob beradi.
Dashboard faqat login bilan ochiladi; broker manzili va topic'lar faqat serverda turadi.

```
ESP32 --check--> MQTT broker --> Flask (SQLite) --result--> MQTT broker --> ESP32
Brauzer --(login, HTTP)--> Flask --cmd--> MQTT broker --> ESP32
```

## Ishga tushirish

```bash
cd backend
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # parol va SECRET_KEY ni o'zgartiring
python app.py
```

Brauzerda: http://127.0.0.1:5001 (port `.env` dagi `PORT` dan o'zgartiriladi) — `.env` dagi `ADMIN_USER` / `ADMIN_PASS` bilan kiring.

## MQTT topic'lari

| Topic | Kimdan → kimga | Xabar |
|---|---|---|
| `se16017/door/check` | ESP → backend | `3597BEE0` |
| `se16017/door/result` | backend → ESP | `3597BEE0:granted` yoki `3597BEE0:denied` |
| `se16017/door/cmd` | backend → ESP | `open` |
| `se16017/door/status` | ESP → backend | `open` / `locked` |
| `se16017/door/online` | ESP → backend | `online` / `offline` |

## API (hammasi login talab qiladi)

| Metod | Yo'l | Vazifa |
|---|---|---|
| GET | `/api/state` | Qurilma holati, statistika, log, kartalar |
| POST | `/api/open` | Eshikni masofadan ochish |
| POST | `/api/uids` | Karta qo'shish `{"uid": "...", "name": "..."}` |
| DELETE | `/api/uids/<uid>` | Kartani o'chirish |
| DELETE | `/api/logs` | Logni tozalash |

## Database (`door.db`)

- `uids(uid, name, added_at)` — ruxsat berilgan kartalar
- `logs(id, time, uid, result, source)` — barcha kirishlar
