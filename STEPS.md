# IntentSnap AI - setup steps (phone + ESP32 screen)

Nothing here has been tested on your real car or screen yet. Do the steps in order and tell me where it stops.

## A. Phone (control with the phone's camera and microphone)
1. On the laptop double-click `run_web.bat`. Wait for the box that prints
   `This computer:` and `Phones/tablets: https://<laptop-ip>:8443`.
2. Put the phone on the SAME Wi-Fi as the laptop. With the car, that is the car's Wi-Fi (ELEGOO-xxxxxx),
   so the phone has no internet while you use it. Close the ELEGOO phone app first.
3. On the phone open the `https://<laptop-ip>:8443` address from step 1 (Safari on iPhone, Chrome on Android).
4. A certificate warning appears (the app signs its own certificate). Tap Advanced / Show details > Continue / Visit website.
5. Allow Camera and Microphone when asked. The phone must use the https address, otherwise it cannot use them.
6. On the page choose the phone as the camera/microphone source, then look at the camera and speak a command.
7. iPhone, optional: Share button > Add to Home Screen. It then opens like an app.
8. If Windows asks about the firewall the first time, tick Private networks and Allow.
9. Phone as the car's screen: open `http://<laptop-ip>:8080/screen.html` and tap once for full screen.

## B. ESP32 screen (the small display on the car)
Needs: the ESP32 touch display (2.8" "Cheap Yellow Display", ESP32-2432S028 or similar), a USB data cable, Arduino IDE.
1. Arduino IDE > File > Preferences > "Additional boards manager URLs", add
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
   Then Tools > Board > Boards Manager > install "esp32" by Espressif Systems.
2. Tools > Manage Libraries > install **LovyanGFX** (by lovyan03).
3. Open `esp32_screen/esp32_screen.ino` (keep `screen_logic.h` in the same folder).
4. Find the laptop's address: connect the laptop to the car's Wi-Fi, open Command Prompt, type `ipconfig`,
   and copy the IPv4 Address of the Wi-Fi adapter (for example 192.168.4.2).
5. At the top of the sketch edit `WIFI_SSID` (the car's Wi-Fi name) and `LAPTOP_IP` (from step 4).
   Put the Wi-Fi password in `WIFI_PASS` only if the network has one.
6. Plug the display in. Tools > Board > "ESP32 Dev Module", Tools > Port > its COM port, then Upload.
   If it stays on "Connecting...", hold the BOOT button on the board until the upload starts.
7. At start it shows RED / GREEN / BLUE words. If the colours are wrong, set `RGB_ORDER` to true or `INVERT` to true.
   Picture sideways or upside down: change `ROTATION` (1 or 3 for landscape). White screen: try `USE_ST7789 1`.
8. Start `run_web.bat` on the laptop. The screen should show GO / WAIT / STOP. If it says NO LINK, the laptop
   address or Wi-Fi name is wrong, or Windows firewall is blocking port 8080.
9. Power it on the car from a 5V USB power bank or the car's 5V.
If the IP changes after a restart, update `LAPTOP_IP` and upload again (or give the laptop a fixed IP in Windows
Wi-Fi properties: IPv4 > Manual).

## What was checked
- The code that decides what the screen shows was tested on a PC against real app data (all cases passed).
- The screen drawing code compiled only against stand-in library definitions. If Arduino IDE shows a compile
  error, send me the exact message.
