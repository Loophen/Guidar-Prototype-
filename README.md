# Campus Navigator (prototype)

Phone and Arduino device share ONE brain: `backend/campus.py`. Both get the same
arrow angle, distance and beep speed, so they behave the same.

```
 phone browser ──GPS+compass──► server.py ──► campus.py (route, stairs, schedule)
                                   │
                          /api/device-frame
                                   │
                              bridge.py ──USB serial──► navigator.ino (servo arrow + buzzer)
```

## Accounts and admin
- Anyone can **Sign up** (username, password of 8+ characters, department BSIT or BSIS). Sign up
  always makes a *student*; nobody can make themselves an admin.
- The page and map need a login. The saved department picks the schedule on login.
- **Admin** is created the first time the server runs:
  - Set your own: `ADMIN_USERNAME=admin ADMIN_PASSWORD='your-long-password' python3 backend/server.py`
    (Windows PowerShell: `$env:ADMIN_PASSWORD='...'` first).
  - Or do nothing: the username is `admin` and a random password is printed ONCE in the server
    console. Copy it then; it is not shown again.
- Admins see a users table on the page: change a user's role, or delete a user (which also logs
  them out). An admin can't delete or demote themselves, so there is always one admin.
- Accounts are saved in `backend/data/users.json` (salted PBKDF2 password hashes, never the
  password). Keep that folder out of git; it is listed in `.gitignore`. To reset everything,
  stop the server and delete the `backend/data` folder.
- 5 wrong passwords for one username locks that username for 5 minutes.
- Restarting the server logs everyone out (sessions are kept in memory).
- Over the internet (ngrok etc.) use https so passwords and cookies are encrypted. Plain
  `http://<laptop-ip>:8000` on school Wi-Fi sends the password unencrypted.

## Run it: computer and phone
The server prints both addresses when it starts. Leave its window open while testing.

**On the computer**
1. `python3 backend/server.py` (Windows: `python` or `py`; change the port with `PORT=8765`).
2. Open `http://localhost:8000`. A computer has no real GPS or compass, so use the
   **Test controls** card: pick "I am at" any place and drag "Facing" to turn. The arrow,
   distance, route, stairs and beeps all update. **Simulate position** walks the whole route
   one tap at a time.

**On the phone (same Wi-Fi as the computer)**
- Quick test without GPS: open `http://<address the server printed>:8000`. The Test controls and
  Simulate work exactly as on the computer.
- Real GPS and compass: phones only allow these on https. Stop the server and run
  `HTTPS=1 python3 backend/server.py` (Windows Command Prompt: `set HTTPS=1` then
  `python backend\server.py`). It makes a certificate once (needs the `openssl` command; Git for
  Windows includes one) and prints an `https://` address. Open it on the phone, accept the one-time
  security warning (Advanced, then proceed), log in, and press **Start (use GPS)**. iPhones ask
  permission for the compass. Outdoors works best; indoors GPS drifts.
- If https will not work on your phone, a tunnel such as ngrok gives a proper https address.

**Arduino**
3. Open `arduino/navigator/navigator.ino`, upload, wire servo to D9 and buzzer to D8.
4. `pip install pyserial` then `python3 backend/bridge.py COM3` (or `/dev/ttyUSB0`). If the
   server runs with HTTPS=1, start the bridge with `BRIDGE_URL=https://localhost:8000`.
   Tick "Also drive the Arduino device" on the page so it sends position to the server (works
   from the computer's test controls too). `python3 backend/bridge.py --dry-run` prints the
   lines it would send, no hardware needed.

## What works now
- Shortest route (Dijkstra) over a campus graph, with stairs called out and floor changes costed.
- Department schedule (BSIT / BSIS): the next class sets the destination automatically.
- Arrow angle relative to which way you face, distance, beep that speeds up as you get close,
  double low beep when the target is behind you, triple chirp on arrival.
- Same guidance for phone (arrow + WebAudio beep) and Arduino (servo + buzzer).

## What is fake or missing (next steps)
- **All coordinates and schedules in `campus.py` are placeholders.** Walk the campus, record
  lat/lng at each junction, door and stair, and fill in `NODES`, `LINKS` and `SCHEDULE`.
- Standalone device without a phone needs its own **GPS module (e.g. NEO-6M) and a compass
  (e.g. QMC5883L/BNO055)**. In this prototype the position comes through the phone/laptop.
- GPS is weak indoors and cannot tell floors apart. Floor is fixed to 1 in the phone page; real
  use needs a floor picker, or Wi-Fi/BLE beacons near the stairs.
- Servo only shows -90..+90 degrees. For a full 360 degree arrow use a small OLED
  (SSD1306) or a stepper motor.
- Schedules are hard-coded; move them to a database or JSON file loaded by the server.
