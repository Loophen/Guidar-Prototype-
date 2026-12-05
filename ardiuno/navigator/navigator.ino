// Campus navigator device: a servo arrow + buzzer driven over USB serial.
//
// Wiring (Arduino Uno/Nano):
//   Servo signal -> D9   (servo power from 5V, GND shared)
//   Buzzer (+)   -> D8   (buzzer (-) to GND)
//
// Protocol from bridge.py, one line per update:
//   A,<arrow -180..180>,<distance m>,<beep ms>\n
//   arrow 0 = straight ahead, +90 = turn right, -90 = turn left.
//   beep ms = -1 means "arrived".
//
// The servo sweeps only 180 degrees, so the arrow shows -90..+90 directly.
// If the target is behind you (|arrow| > 90) the arrow points to the nearest
// side and the buzzer gives a double beep meaning "turn around".

#include <Servo.h>

const int SERVO_PIN = 9;
const int BUZZER_PIN = 8;

Servo arrow;
int arrowDeg = 0;
int distanceM = 0;
long beepMs = 2000;
bool arrived = false;
unsigned long lastBeep = 0;

char buf[40];
byte len = 0;

void setup() {
  Serial.begin(9600);
  pinMode(BUZZER_PIN, OUTPUT);
  arrow.attach(SERVO_PIN);
  arrow.write(90);  // pointing straight ahead
}

void parseLine() {
  buf[len] = '\0';
  int a, d;
  long b;
  if (sscanf(buf, "A,%d,%d,%ld", &a, &d, &b) == 3) {
    arrowDeg = a;
    distanceM = d;
    beepMs = b;
    arrived = (b < 0);
    int shown = constrain(a, -90, 90);
    arrow.write(90 + shown);  // 90 = centre
  }
}

void tone2(int hz, int ms) {
  tone(BUZZER_PIN, hz, ms);
  delay(ms);
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      parseLine();
      len = 0;
    } else if (len < sizeof(buf) - 1) {
      buf[len++] = c;
    }
  }

  unsigned long now = millis();
  if (arrived) {
    if (now - lastBeep > 1500) {  // happy triple chirp
      tone2(1500, 80); delay(60); tone2(1800, 80); delay(60); tone2(2200, 120);
      lastBeep = now;
    }
    return;
  }
  if (now - lastBeep > (unsigned long)beepMs) {
    if (abs(arrowDeg) > 90) {  // behind you: double low beep
      tone2(500, 80); delay(80); tone2(500, 80);
    } else {
      tone2(1000, 60);
    }
    lastBeep = now;
  }
}
