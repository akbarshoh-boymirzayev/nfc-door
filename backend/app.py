import os
import json
import random
import sqlite3
from datetime import datetime
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
import paho.mqtt.client as mqtt

load_dotenv()

# ---------------- Sozlamalar (.env faylidan) ----------------
MQTT_HOST = os.getenv("MQTT_HOST", "broker.emqx.io")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "")
MQTT_PASS = os.getenv("MQTT_PASS", "")
PREFIX = os.getenv("TOPIC_PREFIX", "se16017/door")

ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASS = os.getenv("ADMIN_PASS", "admin123")

T_CHECK = PREFIX + "/check"     # ESP -> backend: "3597BEE0"
T_RESULT = PREFIX + "/result"   # backend -> ESP: "3597BEE0:granted"
T_CMD = PREFIX + "/cmd"         # backend -> ESP: "open"
T_STATUS = PREFIX + "/status"   # ESP -> backend: "open" / "locked"
T_ONLINE = PREFIX + "/online"   # ESP -> backend: "online" / "offline"

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "door.db")

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-key")

# Qurilmaning oxirgi holati (xotirada)
device = {"online": "unknown", "status": "unknown", "mqtt": False}


# ---------------- Database (SQLite) ----------------
def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS uids (
            uid      TEXT PRIMARY KEY,
            name     TEXT,
            added_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS logs (
            id     INTEGER PRIMARY KEY AUTOINCREMENT,
            time   TEXT,
            uid    TEXT,
            result TEXT,
            source TEXT
        )
    """)
    conn.commit()
    conn.close()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def uid_exists(uid):
    conn = get_db()
    row = conn.execute("SELECT uid FROM uids WHERE uid = ?", (uid,)).fetchone()
    conn.close()
    return row is not None


def add_log(uid, result, source):
    conn = get_db()
    conn.execute(
        "INSERT INTO logs (time, uid, result, source) VALUES (?, ?, ?, ?)",
        (now(), uid, result, source),
    )
    conn.commit()
    conn.close()


# ---------------- MQTT ----------------
def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        device["mqtt"] = True
        print("MQTT ulandi:", MQTT_HOST)
        client.subscribe(T_CHECK)
        client.subscribe(T_STATUS)
        client.subscribe(T_ONLINE)
    else:
        print("MQTT ulanmadi:", reason_code)


def on_disconnect(client, userdata, flags, reason_code, properties):
    device["mqtt"] = False
    print("MQTT uzildi")


def on_message(client, userdata, msg):
    text = msg.payload.decode().strip()

    # ESP karta UID'sini yubordi -> bazadan tekshiramiz -> javob qaytaramiz
    if msg.topic == T_CHECK:
        uid = text.upper()
        if uid_exists(uid):
            result = "granted"
        else:
            result = "denied"
        client.publish(T_RESULT, uid + ":" + result)
        add_log(uid, result, "card")
        print("Tekshiruv:", uid, "->", result)

    elif msg.topic == T_STATUS:
        device["status"] = text

    elif msg.topic == T_ONLINE:
        device["online"] = text


mqtt_client = mqtt.Client(
    mqtt.CallbackAPIVersion.VERSION2,
    client_id="flask-door-" + str(random.randint(1000, 9999)),
)
mqtt_client.on_connect = on_connect
mqtt_client.on_disconnect = on_disconnect
mqtt_client.on_message = on_message


def start_mqtt():
    if MQTT_USER:
        mqtt_client.username_pw_set(MQTT_USER, MQTT_PASS)
    mqtt_client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=30)
    mqtt_client.loop_start()


# ---------------- Avtorizatsiya ----------------
def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not session.get("user"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "unauthorized"}), 401
            return redirect(url_for("login"))
        return func(*args, **kwargs)
    return wrapper


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if username == ADMIN_USER and password == ADMIN_PASS:
            session["user"] = username
            return redirect(url_for("index"))
        error = "Login yoki parol noto'g'ri"
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------- Sahifa va API ----------------
@app.route("/")
@login_required
def index():
    return render_template("index.html", user=session["user"])


@app.route("/api/state")
@login_required
def api_state():
    conn = get_db()
    logs = conn.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 50").fetchall()
    uids = conn.execute("SELECT * FROM uids ORDER BY added_at DESC").fetchall()
    total = conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
    granted = conn.execute("SELECT COUNT(*) FROM logs WHERE result = 'granted'").fetchone()[0]
    conn.close()

    return jsonify({
        "device": device,
        "stats": {"total": total, "granted": granted, "denied": total - granted},
        "logs": [dict(row) for row in logs],
        "uids": [dict(row) for row in uids],
    })


@app.route("/api/open", methods=["POST"])
@login_required
def api_open():
    if not device["mqtt"]:
        return jsonify({"error": "MQTT ulanmagan"}), 503
    mqtt_client.publish(T_CMD, "open")
    add_log("REMOTE", "granted", session["user"])
    return jsonify({"ok": True})


@app.route("/api/uids", methods=["POST"])
@login_required
def api_add_uid():
    data = request.get_json() or {}
    uid = str(data.get("uid", "")).replace(" ", "").upper()
    name = str(data.get("name", "")).strip()
    if not uid:
        return jsonify({"error": "UID bo'sh"}), 400

    conn = get_db()
    conn.execute(
        "INSERT OR REPLACE INTO uids (uid, name, added_at) VALUES (?, ?, ?)",
        (uid, name, now()),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/uids/<uid>", methods=["DELETE"])
@login_required
def api_delete_uid(uid):
    conn = get_db()
    conn.execute("DELETE FROM uids WHERE uid = ?", (uid.upper(),))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/logs", methods=["DELETE"])
@login_required
def api_clear_logs():
    conn = get_db()
    conn.execute("DELETE FROM logs")
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


if __name__ == "__main__":
    init_db()
    start_mqtt()
    port = int(os.getenv("PORT", "5001"))
    print("Dashboard: http://127.0.0.1:" + str(port))
    app.run(host="0.0.0.0", port=port, debug=False)
