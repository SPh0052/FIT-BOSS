#include "BluetoothSerial.h"
BluetoothSerial SerialBT;
const int EMG_PIN = 32;

void setup() {
  Serial.begin(9600);
  SerialBT.begin("ESP32_EMG");
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);
}

void loop() {
  int emg = analogRead(EMG_PIN);
  unsigned long ts = millis();
  
  // JSON 형식으로 전송
  String json = "{\"ts\":" + String(ts) + ",\"emg\":" + String(emg) + "}";
  
  Serial.println(json);
  SerialBT.println(json);
  delay(100);
}