#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <SPI.h>
#include <MFRC522.h>
#include <ESP32Servo.h>

#include "secrets.h"   // WIFI_SSID, WIFI_PASS (git'ga tushmaydi, namuna: secrets.example.h)

// ---------- Sozlamalar ----------

const char* MQTT_SERVER = "broker.emqx.io";
const int   MQTT_PORT   = 1883;
const char* MQTT_ID     = "esp32-se16017-door";

const char* T_CHECK  = "se16017/door/check";    // ESP -> backend: UID
const char* T_RESULT = "se16017/door/result";   // backend -> ESP: "UID:granted" / "UID:denied"
const char* T_CMD    = "se16017/door/cmd";      // backend -> ESP: "open"
const char* T_STATUS = "se16017/door/status";   // ESP -> backend: "open" / "locked"
const char* T_ONLINE = "se16017/door/online";   // ESP -> backend: "online" / "offline"

const int SERVO_PIN  = 13;
const int RED_LED    = 25;
const int YELLOW_LED = 27;
const int NFC_SS     = 2;
const int NFC_RST    = 4;

const unsigned long ANSWER_TIMEOUT = 5000;   // backend javobini kutish (ms)

// ---------- Obyektlar ----------
WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);
MFRC522 nfc(NFC_SS, NFC_RST);
Servo myServo;

// ---------- O'zgaruvchilar ----------
String waitingUid = "";          // javob kutilayotgan karta
unsigned long askedAt = 0;       // qachon so'raldi

unsigned long lastMqttTry = 0;
unsigned long lastNfcCheck = 0;

// =====================================================
//                 ESHIK VA LED
// =====================================================
void moveServo(int from, int to) {
  if (from < to) {
    for (int a = from; a <= to; a++) { myServo.write(a); delay(15); }
  } else {
    for (int a = from; a >= to; a--) { myServo.write(a); delay(15); }
  }
}

void openDoor() {
  digitalWrite(YELLOW_LED, HIGH);
  mqtt.publish(T_STATUS, "open", true);
  moveServo(0, 90);
  delay(5000);
  moveServo(90, 0);
  digitalWrite(YELLOW_LED, LOW);
  mqtt.publish(T_STATUS, "locked", true);
}

void denyAccess() {
  digitalWrite(RED_LED, HIGH);
  delay(2000);
  digitalWrite(RED_LED, LOW);
}

// =====================================================
//                 MQTT XABARLARI
// =====================================================
void onMessage(char* topic, byte* payload, unsigned int length) {
  String text = "";
  for (int i = 0; i < length; i++) {
    text += (char)payload[i];
  }
  String t = String(topic);
  Serial.println("Keldi [" + t + "]: " + text);

  // Backend javobi: "3597BEE0:granted"
  if (t == T_RESULT) {
    int colon = text.indexOf(':');
    if (colon == -1) return;
    String uid = text.substring(0, colon);
    String result = text.substring(colon + 1);

    if (uid != waitingUid) return;   // boshqa karta uchun javob
    waitingUid = "";

    if (result == "granted") {
      Serial.println("Ruxsat berildi");
      openDoor();
    } else {
      Serial.println("Ruxsat yo'q");
      denyAccess();
    }
  }

  // Masofadan ochish
  if (t == T_CMD && text == "open") {
    Serial.println("Masofadan ochildi");
    openDoor();
  }
}

// =====================================================
//                 RECONNECT FUNKSIYALARI
// =====================================================
void wifiReconnect() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.print("WiFi ulanmoqda");
  WiFi.disconnect();
  WiFi.begin(WIFI_SSID, WIFI_PASS);

  int tries = 0;
  while (WiFi.status() != WL_CONNECTED && tries < 20) {
    delay(500);
    Serial.print(".");
    tries++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println(" OK: " + WiFi.localIP().toString());
  } else {
    Serial.println(" ulanmadi, keyinroq qayta urinadi");
  }
}

void mqttReconnect() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (mqtt.connected()) return;
  if (millis() - lastMqttTry < 3000) return;
  lastMqttTry = millis();

  Serial.print("MQTT ulanmoqda...");
  if (mqtt.connect(MQTT_ID, T_ONLINE, 1, true, "offline")) {
    Serial.println(" OK");
    mqtt.publish(T_ONLINE, "online", true);
    mqtt.publish(T_STATUS, "locked", true);
    mqtt.subscribe(T_RESULT);
    mqtt.subscribe(T_CMD);
  } else {
    Serial.println(" xato (" + String(mqtt.state()) + ")");
  }
}

void nfcReconnect() {
  if (millis() - lastNfcCheck < 5000) return;
  lastNfcCheck = millis();

  byte version = nfc.PCD_ReadRegister(MFRC522::VersionReg);
  if (version == 0x00 || version == 0xFF) {
    Serial.println("NFC reader javob bermayapti, qayta ishga tushirilmoqda...");
    nfc.PCD_Init();
  }
}

// =====================================================
//                 KARTA O'QISH VA SO'RASH
// =====================================================
String readCard() {
  if (!nfc.PICC_IsNewCardPresent()) return "";
  if (!nfc.PICC_ReadCardSerial()) return "";

  String uid = "";
  for (int i = 0; i < nfc.uid.size; i++) {
    if (nfc.uid.uidByte[i] < 0x10) uid += "0";
    uid += String(nfc.uid.uidByte[i], HEX);
  }
  uid.toUpperCase();
  nfc.PICC_HaltA();
  return uid;
}

// UID'ni backend'ga yuboradi: "shu karta bazada bormi?"
void askBackend(String uid) {
  Serial.println("UID: " + uid);

  if (!mqtt.connected()) {
    Serial.println("Internet yo'q - ruxsat berilmaydi");
    denyAccess();
    return;
  }

  mqtt.publish(T_CHECK, uid.c_str());
  waitingUid = uid;
  askedAt = millis();
}

// Backend 5 soniyada javob bermasa - rad etamiz
void checkTimeout() {
  if (waitingUid == "") return;
  if (millis() - askedAt < ANSWER_TIMEOUT) return;

  Serial.println("Backend javob bermadi - ruxsat berilmaydi");
  waitingUid = "";
  denyAccess();
}

// =====================================================
//                 SETUP VA LOOP
// =====================================================
void setup() {
  Serial.begin(115200);
  pinMode(RED_LED, OUTPUT);
  pinMode(YELLOW_LED, OUTPUT);

  myServo.attach(SERVO_PIN);
  myServo.write(0);

  SPI.begin();
  nfc.PCD_Init();

  mqtt.setServer(MQTT_SERVER, MQTT_PORT);
  mqtt.setCallback(onMessage);

  wifiReconnect();
  mqttReconnect();
  Serial.println("Kartani tekkizing...");
}

void loop() {
  wifiReconnect();
  mqttReconnect();
  nfcReconnect();
  mqtt.loop();
  checkTimeout();

  if (waitingUid != "") return;   // javob kutilyapti, yangi karta o'qimaymiz

  String uid = readCard();
  if (uid != "") {
    askBackend(uid);
  }
}
