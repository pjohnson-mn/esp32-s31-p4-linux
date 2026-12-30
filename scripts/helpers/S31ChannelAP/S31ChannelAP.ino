// Run on a spare Wi-Fi ESP32 with Arduino-ESP32, separate from the Linux S31.
// Set a temporary ASCII password below, upload once, then open Serial at 115200.
// Send A for channel 1, B for channel 11, or ? for status. Keep the port open.
// A channel change disconnects the test client. Verify the frequency on Linux.
// Reference: https://docs.espressif.com/projects/arduino-esp32/en/latest/api/wifi.html
#include <WiFi.h>

static const char kSSID[] = "S31-Channel-Test";
static const char kPassword[] = "";  // Choose 12 to 63 characters for this test.
static int requested = 0;

static void showState() {
  Serial.print("Requested channel ");
  Serial.println(requested);
  Serial.println("Send A for 2412 MHz, B for 2462 MHz, ? for status.");
}

static void startChannel(int channel) {
  if (sizeof(kPassword) < 13 || sizeof(kPassword) > 64) {
    Serial.println("Set a temporary 12 to 63 character password in the sketch first.");
    return;
  }
  if (channel == requested) {
    showState();
    return;
  }
  if (requested != 0) {
    if (!WiFi.softAPdisconnect(true)) {
      Serial.println("Could not stop the AP. Reset the spare board and retry.");
      return;
    }
    requested = 0;
    delay(1000);
  }
  if (!WiFi.mode(WIFI_AP) || !WiFi.softAP(kSSID, kPassword, channel, 0, 1)) {
    Serial.println("AP start failed. Reset the spare board and retry.");
    return;
  }
  requested = channel;
  Serial.println(kSSID);
  showState();
  Serial.println("Confirm frequency on the S31 before measuring.");
}

void setup() {
  Serial.begin(115200);
  delay(1200);
  startChannel(1);
}

void loop() {
  if (Serial.available()) {
    const int cmd = Serial.read();
    if (cmd == 'A' || cmd == 'a') startChannel(1);
    else if (cmd == 'B' || cmd == 'b') startChannel(11);
    else if (cmd == '?') showState();
  }
  delay(20);
}
