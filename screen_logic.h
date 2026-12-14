// Pure C++ (no Arduino calls) so it can be tested on a PC. Turns the laptop's /api/state JSON into what the screen shows.
#pragma once
#include <string.h>
#include <stdlib.h>
#include <ctype.h>
#include <stdio.h>

enum ScreenTone { TONE_GO = 0, TONE_WAIT = 1, TONE_STOP = 2, TONE_LOOK = 3, TONE_OFF = 4 };

struct View {
  char word[12];      // big word: GO, WAIT, STOP, LEFT, RIGHT, LOOK, NO LINK
  char sub[40];       // reason line under it
  ScreenTone tone;
  int dist;           // front distance in cm, -1 = unknown
  bool linkOk;        // laptop sees the car
};

// finds  "key": <value>  and returns a pointer to the first character of the value (or NULL)
static const char* jfind(const char* j, const char* key) {
  char pat[40]; snprintf(pat, sizeof(pat), "\"%s\"", key);
  const char* p = strstr(j, pat);
  if (!p) return NULL;
  p += strlen(pat);
  while (*p == ' ' || *p == ':') p++;
  return p;
}
static bool jstr(const char* j, const char* key, char* out, size_t n) {
  const char* p = jfind(j, key);
  if (!p || *p != '"') { if (n) out[0] = 0; return false; }
  p++; size_t i = 0;
  while (*p && *p != '"' && i + 1 < n) { if (*p == '\\' && p[1]) p++; out[i++] = *p++; }
  out[i] = 0; return true;
}
static bool jbool(const char* j, const char* key, bool def) {
  const char* p = jfind(j, key);
  if (!p) return def;
  if (!strncmp(p, "true", 4)) return true;
  if (!strncmp(p, "false", 5)) return false;
  return def;
}
static void upper(char* s) { for (; *s; s++) *s = (char)toupper((unsigned char)*s); }
static void setv(View& v, const char* word, const char* sub, ScreenTone t) {
  snprintf(v.word, sizeof(v.word), "%s", word); snprintf(v.sub, sizeof(v.sub), "%s", sub); v.tone = t;
}

// same decision order as the phone page (web/screen.html)
static void computeView(const char* j, View& v) {
  char decision[16], movement[16], reason[48], ostat[48], obst[24];
  jstr(j, "decision", decision, sizeof(decision)); jstr(j, "movement", movement, sizeof(movement));
  jstr(j, "reason", reason, sizeof(reason)); jstr(j, "obstacle_status", ostat, sizeof(ostat)); jstr(j, "obstacle", obst, sizeof(obst));
  upper(reason); upper(ostat);
  bool emergency = jbool(j, "emergency", false), robotOk = jbool(j, "robot_ok", true), v2v = jbool(j, "v2v_blocked", false);
  v.linkOk = robotOk; v.dist = obst[0] && isdigit((unsigned char)obst[0]) ? atoi(obst) : -1;
  if (emergency)                    setv(v, "STOP", "EMERGENCY STOP", TONE_STOP);
  else if (!robotOk)                setv(v, "NO LINK", "CAR NOT CONNECTED", TONE_OFF);
  else if (v2v)                     setv(v, "WAIT", "V2V: OTHER CAR HAS PRIORITY", TONE_WAIT);
  else if (strstr(ostat, "REFUSED"))setv(v, "STOP", "OBSTACLE AHEAD", TONE_STOP);
  else if (strstr(ostat, "LOOKING"))setv(v, "LOOK", "CHECKING THE SIDE", TONE_LOOK);
  else if (!strcmp(decision, "PASS")) {
    const char* w = !strcmp(movement, "LEFT") ? "LEFT" : !strcmp(movement, "RIGHT") ? "RIGHT" : "GO";
    setv(v, w, "DRIVER INTENT CONFIRMED", TONE_GO);
  }
  else if (!strcmp(decision, "WAIT")) setv(v, "WAIT", reason[0] ? reason : "WAITING FOR A CLEAR COMMAND", TONE_WAIT);
  else                              setv(v, "STOP", reason[0] ? reason : "NO COMMAND", TONE_STOP);
}
