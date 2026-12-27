# AI-Based Smart Surplus Food Redistribution System

A Flask and SQLite application that connects food donors, NGOs, volunteers, and administrators to redistribute surplus food.

## Features

- Role-based donor, NGO, volunteer, and admin accounts.
- Donation submission, food-priority prediction, and smart NGO matching.
- NGO donation claims and self-pickup, plus volunteer assignment and delivery.
- Secure, one-time QR pickup credentials bound to an assigned delivery. Credentials expire after 10 minutes, and reopening an active donor QR returns the same payload. QR verification only advances a delivery to `PICKED_UP`; transit and completion remain separate workflow steps. Camera scanning is not implemented; volunteers can enter the full payload manually.
- Donor reward points awarded once after successful delivery.
- Role-scoped notifications and admin pages for users, NGOs, donations, deliveries, and analytics.
- Map display and multi-stop route planning for deliveries to a shared NGO. Changing the selected deliveries recalculates the OSRM route; stop ordering uses a heuristic and is not guaranteed to be shortest. Route plans are temporary and not saved as delivery batches.
- Donors search for a pickup address and confirm its map pin; NGO users search for and select their organization address. Both flows fill latitude and longitude automatically rather than asking users to type coordinates.

## Requirements

- Windows with Python and the Python launcher (`py`) installed.
- Dependencies listed in `backend\requirements.txt`. Versions are not pinned, so installs are not lockfile-reproducible.
- Network access for external map tiles and the public OSRM demo routing service. OSRM has no availability guarantee and is not intended for sustained production traffic.

## Setup

Run these commands from the project root in PowerShell:

```powershell
py -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### Start the backend

In one PowerShell window:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe app.py
```

The API listens at `http://127.0.0.1:5000`; its health endpoint is `http://127.0.0.1:5000/api/health`.

### Serve the frontend

In a second PowerShell window, from the project root:

```powershell
Set-Location frontend
..\backend\.venv\Scripts\python.exe -m http.server 8000 --bind 127.0.0.1
```

Open `http://127.0.0.1:8000` in a browser. Keep the backend and frontend terminals running while using the app.

## Database and deployment safety

The normal `python app.py` startup initializes the configured SQLite database additively and seeds default demo users. The configured database is `backend\instance\surplus_food.db`; preserve it and back it up before running the application. Do not run `backend\seed.py` against a database containing real data: it creates demo accounts in the configured database.

The local demo accounts use fixed, publicly documented-in-source passwords, and the application has development fallback secret keys. **Do not expose this default setup to a network or use it for production.** The Render Blueprint generates deployment secrets and disables demo-user seeding. Public admin registration is disabled by default. To create the first production admin without direct database access, temporarily configure a strong `ADMIN_BOOTSTRAP_KEY` secret in the hosting environment; the registration API accepts it only while no admin exists. Remove the setting after creating the account. The trusted `backend/create_admin.py` script is another option when run from an environment connected to the deployment database. Login access tokens last two hours. “Remember Me” controls whether the browser stores the token persistently; without it, session storage is generally cleared when its tab or window closes.

Existing databases receive additive compatibility columns during initialized startup; the application does not drop existing tables. The QR migration adds nullable delivery columns for the token hash, expiry, and use timestamp.

## Deploy to Render

The root `render.yaml` Blueprint creates one Flask web service serving both the frontend and API, plus a PostgreSQL database. The frontend uses same-origin `/api` requests in deployment; local development continues to use the frontend server on port 8000 and Flask on port 5000.

1. Push the project to a GitHub repository. The root `.gitignore` excludes virtual environments, local databases, and `.env` files; do not upload your local SQLite database or real secrets.
2. In Render, choose **New → Blueprint**, connect the repository, and apply the `render.yaml` Blueprint. Review the resources before confirming.
3. Wait for the `foodhub` service to deploy. Open its `onrender.com` URL; `/api/health` should return a healthy response. The database starts empty, so local accounts and donations are not copied.
4. Register donor, NGO, and volunteer accounts through the site. To create the first admin through the site, generate a random secret (for example, with `python -c "import secrets; print(secrets.token_urlsafe(32))"`), add it as the `ADMIN_BOOTSTRAP_KEY` environment variable in the Render web service, and redeploy. Select **Administrator** on the registration form and enter the same key. After the admin account is created, remove `ADMIN_BOOTSTRAP_KEY` from the Render service environment and redeploy; the backend also refuses further bootstrap registration once an admin exists. Never commit or share the key. If the Render service has Shell access, `python backend/create_admin.py` is an alternative.

   For direct database provisioning from a trusted Windows machine, Render's free web services do not provide Shell access, and local endpoint-protection policy might block PostgreSQL drivers. If the machine permits the driver, run:

   ```powershell
   $secureUrl = Read-Host "Render External Database URL" -AsSecureString
   $urlPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureUrl)
   Push-Location backend
   try {
       $env:DATABASE_URL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($urlPointer)
       .\.venv\Scripts\python.exe create_admin.py
   }
   finally {
       Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
       [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($urlPointer)
       Pop-Location
   }
   ```

   Get the **External Database URL** from the PostgreSQL database's **Connect** page in Render and paste it into the secure prompt; do not commit or share it. This assumes the project's dependencies are installed in `backend\.venv` as described above. The script prompts for the admin name, email, and password, and writes the account to the deployed database. For a paid web service with Shell access, you can instead run `python backend/create_admin.py` in the service Shell, where Render provides the database environment variables.

The Blueprint uses Render's free web-service and Postgres plans for a demo. Free web services can sleep when idle, and free Postgres databases expire after 30 days; use a paid persistent database/service if the deployment must retain data or stay responsive for a staff demonstration. Render plan availability and limits can change.

## Tests

From the backend directory:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q --disable-warnings
```

The test fixtures enforce in-memory SQLite databases; they do not use the project database file. The latest validated full suite completed with **121 passed** and **480 warnings**. The warnings are primarily SQLAlchemy deprecation notices. Tests cover authentication and role access, Admin APIs, notifications, donation priority, delivery/reward behavior, secure QR pickup, profile coordinates, database safety, and multi-stop routing.

## Workflow notes and limitations

- Delivery states progress through `PENDING` → `ASSIGNED` → `PICKED_UP` → `IN_TRANSIT` → `DELIVERED`.
- NGO users are notified when new donations are available, and active volunteers are notified when an NGO schedules a volunteer pickup. Refresh notifications to see updates created while a dashboard is open.
- Donor QR payloads are issued for assigned deliveries, are bound to that donation and delivery, and can be used once by the assigned volunteer. Only a token hash is stored.
- Reward points are awarded through the existing completion workflow, once per successful delivery. Missing serving counts earn no points.
- Map display depends on external tile services. Route planning uses the public OSRM demo service only when requested. Neither external service is guaranteed.
- Address lookup uses Photon by Komoot. The entered address/city/postal-code query is sent to that external service; users must choose and verify the returned location. If donor address lookup fails, retry or select the pickup point on its map. NGO users should retry the search if it fails. Coordinate values are stored with the donation/profile and used for routing.
- Volunteers can use the dashboard’s “Use my location” action to fill their profile coordinates through the browser’s location service; the browser asks for permission, and the coordinates are saved when the profile is submitted.
- Volunteer route optimization handles one to ten active deliveries assigned to the same volunteer and going to the same NGO; the NGO is the final stop. NGO self-pickup route planning handles scheduled self-pickups as a separate route that starts and ends at the NGO. Both require saved pickup and NGO coordinates.
- QR camera scanning is not provided. Manual entry of the donor-provided payload is the supported fallback.
