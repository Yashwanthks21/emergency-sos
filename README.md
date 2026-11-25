# Emergency SOS Alert System

A small web application where a user can send an SOS alert with one button press. The alert is sent to the user's emergency contacts and a control room, and responders can acknowledge and resolve it.

Built for **CSC203B Software Development Fundamentals** (Ramaiah University of Applied Sciences).

## Features
- Register and log in (passwords stored as hashes), with two roles: **user** and **responder**
- Add and delete emergency contacts (phone number validation)
- Trigger an SOS alert with an emergency type (Medical, Fire, Accident, Safety) and a location
- Notifications to every contact and the control room (simulated and saved to the database; retried up to 3 times)
- Responder dashboard to acknowledge and resolve alerts
- Alert history with status tracking and cancellation of false alarms
- Input validation, duplicate-press protection (10 seconds) and role-based access

## Tech stack
Python 3, Flask, SQLite, Werkzeug (password hashing)

## How to run
```bash
pip install -r requirements.txt
python app.py
```
Then open http://127.0.0.1:5000 and register a **user** and a **responder** account.

## How to run the tests
```bash
python test_sos.py
```
This runs 16 automated test cases and prints Pass or Fail for each (all pass).

## Project structure
```
app.py              Main application (routes, validation, database)
test_sos.py         16 automated test cases
requirements.txt    Python dependencies
docs/               Report (Word and PDF)
docs/diagrams/      Use case, sequence, state machine, activity, class diagrams
docs/screenshots/   Screenshots of the running application
```

## Alert status flow
`Sent` -> `Acknowledged` -> `Resolved`, or `Sent` -> `Cancelled` (by the user).

## Limitations
- SMS and email are simulated, not sent through a real gateway
- Location is typed in, not read from GPS
- The secret key is hard-coded and there is no CSRF protection
- SQLite suits small loads only

These are listed as future work in the report.
