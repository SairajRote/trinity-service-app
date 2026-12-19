# Trinity Service App

A breakdown reporting and technician dispatch web app for a machine maintenance company in Pune, India. A customer reports a machine fault from their phone, and the nearest available technician is assigned automatically.

Built for **Trinity Engineering Solutions**, which services CNC, VMC, HMC, SPM, grinding, hobbing, shaping and shaving machines.

## Features

**Customer app**
- Company introduction, services and clients
- Report a breakdown with machine type, problem, urgency and GPS location
- Track a request with its code and mobile number

**Technician app**
- Login with mobile number and PIN
- Go available or off duty, with live location sharing
- Accept or decline jobs, navigate to the plant in Google Maps
- Update status: on the way, repair started, completed

**Dispatch desk**
- See every ticket and technician in one place
- Assign, reassign or cancel tickets manually
- Add technicians, reset PINs, deactivate and reactivate accounts

## How dispatch works

1. The customer submits a breakdown with their GPS location.
2. The server finds technicians who are available, have a recent location and no active job.
3. It picks the nearest one using the haversine distance formula and sends the job to them.
4. The technician accepts, or declines and the job goes to the next nearest. No reply within 5 minutes also moves it on.
5. If nobody is free, the ticket waits and is assigned as soon as someone becomes available.
6. Optional SMS or WhatsApp alerts go to the technician, the customer and the office.

## Tech stack

| Layer | Technology |
| --- | --- |
| Backend | Python, Flask |
| Database | SQLite |
| Frontend | HTML, CSS, JavaScript (installable on a phone's home screen) |
| Alerts | Twilio SMS / WhatsApp (optional) |
| Hosting | gunicorn behind HTTPS |

## Security

- PINs are stored hashed, not as plain text
- Login lockout after repeated wrong attempts
- Technician sessions stored in the database and cleared when an account is deactivated
- Admin access needs a secret key set on the server, with no default value
- Input length limits and basic security headers

## Project structure

```
trinity-service-app/
  backend/
    app.py            API, database and dispatch logic
    requirements.txt
    backup.py         daily database backup
  frontend/
    index.html        customer app
    tech.html         technician app
    admin.html        dispatch desk
    app.js
    style.css
```

## Running the code

Open a terminal in the `backend` folder.

**Windows (PowerShell)**

```
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
$env:ADMIN_KEY="choose-a-long-secret"
$env:SEED_DEMO="1"
python app.py
```

**Mac / Linux**

```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
export ADMIN_KEY="choose-a-long-secret"
export SEED_DEMO="1"
python3 app.py
```

`SEED_DEMO=1` adds three demo technicians for testing (mobile `9000000001`, PIN `1234`). Never set it on a live server.

Then open:

| Page | Address |
| --- | --- |
| Customer app | `http://localhost:3000` |
| Technician app | `http://localhost:3000/tech.html` |
| Dispatch desk | `http://localhost:3000/admin.html` |

## Environment variables

| Name | Purpose |
| --- | --- |
| `ADMIN_KEY` | Required. Password for the dispatch desk |
| `BASE_URL` | Public address of the app, used in alert messages |
| `DISPATCH_PHONE` | Office number alerted when no technician is free |
| `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_FROM` | Optional. Turn on SMS or WhatsApp alerts |
| `RESPONSE_TIMEOUT_MIN` | Minutes before an unanswered job moves on (default 5) |
| `LOCATION_MAX_AGE_MIN` | Technician location older than this is ignored (default 60) |
| `DB_FILE` | Optional. Path of the database file |

## Deployment

Phones only share GPS over HTTPS, so deploy behind HTTPS. Start the server with:

```
gunicorn -w 1 --threads 4 -b 0.0.0.0:$PORT app:app
```

Run `backend/backup.py` once a day to keep database backups. The app has a health check at `/api/health`.

## Possible next steps

- Customer login with job history
- Live map of technicians in the dispatch desk
- Reports on breakdowns per client and response times
- Push notifications or a native mobile app

## Author

Built by [Sairaj Rote](https://github.com/SairajRote).
