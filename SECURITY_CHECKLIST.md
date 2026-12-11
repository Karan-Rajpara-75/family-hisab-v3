# Security checklist — Family Hisab V4

- [ ] Use HTTPS on Netlify and Render.
- [ ] Use a private persistent PostgreSQL database.
- [ ] Set a unique long `APP_SECRET`.
- [ ] Set exact `FRONTEND_ORIGIN`; avoid wildcard origins in production.
- [ ] Set `CREATOR_ADMIN_PHONE` and a separate strong `CREATOR_ADMIN_PIN` only in Render environment settings.
- [ ] Never commit API keys, admin PINs, VAPID private keys or database credentials.
- [ ] Back up PostgreSQL before deploying schema updates.
- [ ] Test family deletion with disposable test accounts first; deletion is permanent.
- [ ] Test normal kick/rejoin and permanent kick separately.
- [ ] Enable push notifications only on devices whose owner consented.
- [ ] Apply rate limiting/WAF and monitor authentication and creator-admin activity.
- [ ] This code has not received an independent security audit; do not treat it as bank-grade software.
