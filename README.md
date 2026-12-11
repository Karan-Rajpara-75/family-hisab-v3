# Family Hisab V4

Family Hisab V4 is a mobile-first family accounting PWA with a FastAPI backend and SQLAlchemy database.

## Included
- Existing Family Hisab features: PIN accounts, family creation/invites/approval, personal and family income/expense, editing/deleting own entries, dashboard charts, reports (PDF/XLSX/CSV), backups, audit history, receipt OCR, budgets, goals, loans, recurring entries, bill reminders and AI spending insights.
- Multi-page frontend navigation: Overview, Hisab, Udhari, Tools & Reports, Family & Settings.
- Josh voice assistant: wake-word mode after the user presses **Start voice** once to grant microphone permission; commands for navigation, date-specific/today's records, voice expense/income, language switching, Udhari, reports and common app actions. Voice transaction submission asks for a spoken yes/no.
- Smart Gujarati/English expense category detection.
- Udhari records with amount, person, start date, optional due date, completion and deletion. Browser notifications can remind while the app is open; server push reminders are also available using the daily cron endpoint below.
- Creator family rename, member nicknames, normal kick/rejoin and permanent kick.
- Creator PIN-protected family data deletion.
- Platform creator account maintenance endpoint, restricted server-side to the configured creator phone and admin PIN.
- PWA manifest, service worker, favicon and 192/512 app icons for Chrome installation.

## Local run

Backend:
```bash
cd backend
python -m pip install -r requirements.txt
uvicorn main:app --reload
```

Frontend: serve `frontend` over localhost using VS Code Live Server or another static server. Set the API URL before `app.js` loads if needed:
```html
<script>window.FAMILY_HISAB_API = "http://127.0.0.1:8000";</script>
```
The default deployed API URL in `app.js` is `https://family-hisab-v3-api.onrender.com`.

## Render backend

- Root directory: `backend`
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Use a persistent PostgreSQL database. Set `DATABASE_URL` to the PostgreSQL connection string.
- Set `APP_SECRET` to a long random secret.
- Set `FRONTEND_ORIGIN` to the exact Netlify HTTPS origin (for example `https://your-site.netlify.app`).
- For Karan's platform-creator controls, set `CREATOR_ADMIN_PHONE` to the creator's account phone number and `CREATOR_ADMIN_PIN` to a separate strong admin PIN. Never put this admin PIN in frontend code or commit it to GitHub.
- Optional AI insights: `OPENAI_API_KEY`, `OPENAI_MODEL` (default `gpt-4o-mini`).
- Optional push: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, `CRON_SECRET`.

The backend runs additive migrations for the new membership columns when it starts. Existing family data is preserved. Always take a database backup before upgrading a live deployment.

## Netlify frontend

- Publish directory: `frontend`
- Deploy the contents of `frontend`.
- If your Render service has a different hostname, add this before `app.js` in `index.html`:
  `window.FAMILY_HISAB_API = "https://YOUR-RENDER-SERVICE.onrender.com";`
- HTTPS is required for microphone access, notifications and PWA installation.

## Udhari push reminders

1. Enable browser notifications and subscribe the device from **Tools & Reports → 8 PM reminders**.
2. Configure the VAPID keys and `CRON_SECRET` on Render.
3. Create a daily Render Cron Job at (for example) 09:00 Asia/Kolkata to POST `/push/udhari-send` with header `Authorization: Bearer <CRON_SECRET>`.
4. Keep the existing month-end cron for `/push/monthly-send` if you want monthly reminders too.

Records with a due date are reminded from that date onward until marked Done. Records without a due date are reminded weekly from their recorded date.

## Josh voice limitations

Browser microphone permission must first be granted by pressing **Start voice**. Then the page listens for “Hello Josh” while it remains open in a supported browser (Chrome desktop is recommended). Browser and OS policies do not allow a normal website to secretly listen in the background after the page is closed. Josh currently executes the supported, allowlisted Family Hisab actions; it does not control the computer's operating system or arbitrary browser tabs. Speech recognition quality depends on browser microphone/language support.

## Data deletion and security

- Family deletion requires the current creator's PIN and removes family entries, extras, udhari, audit history, memberships and user accounts that are no longer attached to another family. It cannot be undone.
- Normal kick can be re-requested with the invite code; permanent kick blocks that account from rejoining that family.
- The platform creator endpoint is protected by `CREATOR_ADMIN_PHONE` and `CREATOR_ADMIN_PIN` on the backend.
- This is not an independently security-audited financial system. Use HTTPS, persistent private PostgreSQL, strong secrets, regular backups, rate limiting and access monitoring. Do not share PINs.
