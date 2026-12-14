// IntentSnap AI - car status screen for an ESP32 touch display ("Cheap Yellow Display" ESP32-2432S028, 2.8" 320x240).
// It joins the car's Wi-Fi, asks the laptop app what the AI decided and draws GO / WAIT / STOP.
// Libraries to install (Arduino IDE > Library Manager): "LovyanGFX" by lovyan03.   Board: "ESP32 Dev Module".
#include <WiFi.h>
#include <HTTPClient.h>
#include <LovyanGFX.hpp>
#include "screen_logic.h"

// ============================ EDIT THESE ============================
const char* WIFI_SSID = "ELEGOO-XXXXXX";   // the car's Wi-Fi name (same network the laptop is on)
const char* WIFI_PASS = "";                 // empty = open network (ELEGOO's default). Put the password here if yours has one.
const char* LAPTOP_IP = "192.168.4.100";    // the laptop's address on that Wi-Fi (see the steps: run ipconfig)
const int   LAPTOP_PORT = 8080;             // HTTP port of the laptop app (run_web.bat starts it)
#define ROTATION   1                        // picture sideways or upside down? try 1, 3 (landscape), or 0, 2 (portrait)
#define INVERT     false                    // colours look negative (white looks black)? set true
#define RGB_ORDER  false                    // red and blue swapped? set true
#define USE_ST7789 0                        // 1 if your board has TWO USB ports (some CYD versions use an ST7789 screen)
// ====================================================================

class LGFX : public lgfx::LGFX_Device {
#if USE_ST7789
  lgfx::Panel_ST7789 _panel;
#else
  lgfx::Panel_ILI9341 _panel;
#endif
  lgfx::Bus_SPI _bus; lgfx::Light_PWM _light;
public:
  LGFX() {
    { auto c = _bus.config(); c.spi_host = SPI2_HOST; c.spi_mode = 0; c.freq_write = 40000000; c.freq_read = 16000000;
      c.spi_3wire = false; c.use_lock = true; c.dma_channel = SPI_DMA_CH_AUTO;
      c.pin_sclk = 14; c.pin_mosi = 13; c.pin_miso = 12; c.pin_dc = 2; _bus.config(c); _panel.setBus(&_bus); }
    { auto c = _panel.config(); c.pin_cs = 15; c.pin_rst = -1; c.pin_busy = -1;
      c.memory_width = 240; c.memory_height = 320; c.panel_width = 240; c.panel_height = 320; c.offset_x = 0; c.offset_y = 0;
      c.offset_rotation = 0; c.readable = false; c.invert = INVERT; c.rgb_order = RGB_ORDER; c.bus_shared = false;
      _panel.config(c); }
    { auto c = _light.config(); c.pin_bl = 21; c.invert = false; c.freq = 44100; c.pwm_channel = 7; _light.config(c); _panel.setLight(&_light); }
    setPanel(&_panel);
  }
};
LGFX tft;

struct Pal { uint16_t main, dark; };
Pal palette(ScreenTone t) {
  switch (t) {
    case TONE_GO:   return { tft.color565(70, 255, 138), tft.color565(3, 23, 13) };
    case TONE_WAIT: return { tft.color565(255, 176, 32), tft.color565(26, 18, 2) };
    case TONE_STOP: return { tft.color565(255, 59, 74),  tft.color565(29, 4, 8) };
    case TONE_LOOK: return { tft.color565(61, 224, 255), tft.color565(2, 21, 32) };
    default:        return { tft.color565(111, 130, 150), tft.color565(5, 8, 12) };
  }
}

View shown; bool haveShown = false; int shownDist = -2; bool shownWifi = true;
unsigned long lastPoll = 0, lastWifiTry = 0; int fails = 0;

void drawDistance(const View& v, const Pal& p) {
  int W = tft.width(), H = tft.height(), y = H - 38;
  tft.fillRect(0, y, W, 38, p.dark);
  tft.setFont(&fonts::FreeSansBold9pt7b); tft.setTextDatum(middle_left); tft.setTextColor(0xFFFF, p.dark); tft.setTextSize(1);
  tft.drawString("FRONT", 12, y + 10);
  char b[16]; if (v.dist >= 0) snprintf(b, sizeof(b), "%d cm", v.dist); else snprintf(b, sizeof(b), "-- cm");
  tft.setTextDatum(middle_right); tft.drawString(b, W - 12, y + 10);
  int bw = W - 24; tft.fillRoundRect(12, y + 22, bw, 10, 5, tft.color565(20, 33, 48));
  if (v.dist >= 0) {
    int fw = v.dist * bw / 150; if (fw > bw) fw = bw; if (fw < 6) fw = 6;
    uint16_t c = v.dist < 25 ? tft.color565(255, 59, 74) : v.dist < 60 ? tft.color565(255, 176, 32) : tft.color565(70, 255, 138);
    tft.fillRoundRect(12, y + 22, fw, 10, 5, c);
  }
}

void drawAll(const View& v) {
  Pal p = palette(v.tone); int W = tft.width(), H = tft.height();
  tft.fillScreen(p.dark);
  tft.drawRoundRect(3, 3, W - 6, H - 6, 14, p.main); tft.drawRoundRect(4, 4, W - 8, H - 8, 13, p.main);
  tft.setTextDatum(top_left); tft.setFont(&fonts::FreeSansBold9pt7b); tft.setTextSize(1); tft.setTextColor(tft.color565(61, 224, 255), p.dark);
  tft.drawString("INTENTSNAP AI", 12, 10);
  tft.setTextDatum(middle_center); tft.setFont(&fonts::FreeSansBold24pt7b); tft.setTextSize(1); tft.setTextColor(p.main, p.dark);
  float w1 = tft.textWidth(v.word); float s = (W - 40) / (w1 > 1 ? w1 : 1); if (s > 2.2f) s = 2.2f;
  tft.setTextSize(s); tft.drawString(v.word, W / 2, H / 2 - 18);
  tft.setFont(&fonts::FreeSansBold9pt7b); tft.setTextSize(1); tft.setTextColor(0xFFFF, p.dark);
  float w2 = tft.textWidth(v.sub); if (w2 > W - 20) tft.setTextSize((W - 20) / w2);
  tft.drawString(v.sub, W / 2, H / 2 + 42);
  drawDistance(v, p);
}

void splash(const char* a, const char* b) {
  tft.fillScreen(TFT_BLACK); tft.setTextDatum(middle_center); tft.setFont(&fonts::FreeSansBold12pt7b); tft.setTextSize(1);
  tft.setTextColor(tft.color565(61, 224, 255), TFT_BLACK); tft.drawString(a, tft.width() / 2, tft.height() / 2 - 16);
  tft.setFont(&fonts::FreeSansBold9pt7b); tft.setTextColor(0xFFFF, TFT_BLACK); tft.drawString(b, tft.width() / 2, tft.height() / 2 + 16);
}

void setup() {
  Serial.begin(115200);
  tft.init(); tft.setRotation(ROTATION); tft.setBrightness(255);
  // colour test: if the words do not match their colours, change RGB_ORDER or INVERT at the top
  tft.fillScreen(TFT_BLACK); tft.setFont(&fonts::FreeSansBold24pt7b); tft.setTextDatum(middle_center);
  tft.setTextColor(TFT_RED);   tft.drawString("RED",   tft.width() / 2, tft.height() * 1 / 4);
  tft.setTextColor(TFT_GREEN); tft.drawString("GREEN", tft.width() / 2, tft.height() * 2 / 4);
  tft.setTextColor(TFT_BLUE);  tft.drawString("BLUE",  tft.width() / 2, tft.height() * 3 / 4);
  delay(1500);
  splash("IntentSnap AI", "connecting to Wi-Fi...");
  WiFi.mode(WIFI_STA); WiFi.begin(WIFI_SSID, WIFI_PASS); lastWifiTry = millis();
}

void showFailure(const char* word, const char* sub) {
  View v; setv(v, word, sub, TONE_OFF); v.dist = -1; v.linkOk = false;
  if (!haveShown || strcmp(shown.word, v.word) || strcmp(shown.sub, v.sub)) { drawAll(v); shown = v; haveShown = true; shownDist = -1; }
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    showFailure("NO WI-FI", WIFI_SSID);
    if (millis() - lastWifiTry > 8000) { WiFi.disconnect(); WiFi.begin(WIFI_SSID, WIFI_PASS); lastWifiTry = millis(); }
    delay(200); return;
  }
  if (millis() - lastPoll < 200) return;
  lastPoll = millis();
  WiFiClient client; HTTPClient http; String url = String("http://") + LAPTOP_IP + ":" + LAPTOP_PORT + "/api/state";
  http.setConnectTimeout(700); http.setTimeout(900);
  if (http.begin(client, url) && http.GET() == 200) {
    String body = http.getString(); http.end(); fails = 0;
    View v; computeView(body.c_str(), v);
    if (!haveShown || strcmp(v.word, shown.word) || strcmp(v.sub, shown.sub) || v.tone != shown.tone) { drawAll(v); shown = v; haveShown = true; shownDist = v.dist; }
    else if (v.dist != shownDist) { drawDistance(v, palette(v.tone)); shownDist = v.dist; }
  } else {
    http.end();
    if (++fails >= 4) showFailure("NO LINK", "LAPTOP APP NOT REACHABLE");
  }
}
