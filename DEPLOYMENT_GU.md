# Deployment guide — Family Hisab V4

## 1. Deploy backend on Render
Create a Python Web Service with root directory `backend`.
- Build: `pip install -r requirements.txt`
- Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Attach persistent PostgreSQL and set `DATABASE_URL`.

Required environment variables:
- `APP_SECRET`: long random value
- `FRONTEND_ORIGIN`: Netlify origin, e.g. `https://your-site.netlify.app`
- `CREATOR_ADMIN_PHONE`: Karan's Family Hisab login phone number
- `CREATOR_ADMIN_PIN`: separate secret admin PIN (never put it in frontend)
- `CRON_SECRET`: long random value for trusted cron calls

Optional:
- `OPENAI_API_KEY`, `OPENAI_MODEL`
- `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`

The Render service in `render.yaml` is named `family-hisab-v3-api`; the frontend default API URL matches `https://family-hisab-v3-api.onrender.com`. If Render assigns a different hostname, set `window.FAMILY_HISAB_API` in `frontend/index.html` before `app.js`.

## 2. Deploy frontend on Netlify
Publish directory: `frontend`. The frontend must be served over HTTPS. Deploy `index.html`, `app.js`, `features.js`, `style.css`, `manifest.webmanifest`, `sw.js`, `icon.svg`, `icon-192.png`, and `icon-512.png` together.

## 3. Install on Chrome
Open the Netlify HTTPS URL in Chrome. Use the install icon in the address bar or Chrome menu → Install Family Hisab / Add to Home Screen. The first microphone use requires explicit permission.

## 4. Udhari push notifications
Subscribe the device in Tools & Reports → 8 PM reminders. Configure a daily Render Cron Job to POST `/push/udhari-send` with `Authorization: Bearer <CRON_SECRET>`. Keep the month-end `/push/monthly-send` job separately if desired.

## 5. Before production
Take a PostgreSQL backup, test with a separate family, verify creator PIN and admin PIN, and confirm the exact Netlify origin in CORS.
