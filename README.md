# The People vs. Mr. Kelada: teacher + student courtroom

A live classroom application for Grade 10 literature using Flask and a PostgreSQL database (SQLite is only for local demo). Includes multiple-choice quiz, evidence responses, role assignment, speaking preparation and written verdict. Student site: `/`. PIN-protected teacher dashboard: `/teacher`. Students join by scanning a real QR code, shown on the teacher screen. Dashboard updates every five seconds and exports teacher-only CSV.

## Deploy on Render
1. Upload the *folder contents* to a GitHub repository.
2. From Render select **New > Blueprint** and connect the repository. Review the services and costs before confirming. The provided `render.yaml` configures a web service and a Postgres instance, both free where available.
3. When prompted set `TEACHER_PIN` to your own secret PIN (use a long unpredictable passphrase). `SECRET_KEY` is generated automatically.
4. Wait for web service to be live, then open `https://<your-render-service>.onrender.com/teacher`.
5. Project the QR code, let students join, and watch the live dashboard.

**Note:** Real production use requires PostgreSQL because Render's filesystem may not persist SQLite records. Free database availability and expiration depend on Render's current plan. Keep `DATABASE_URL` configured and download CSV backups. Free instance sleeping may delay startup and dashboard updates. The teacher PIN is not a full school authentication system: use nicknames, avoid collecting IDs or other sensitive student information, and obtain school approval before using student data. For higher-stakes use add proper authentication and school-approved data retention/deletion controls.

## Run locally
```sh
pip install -r requirements.txt
export TEACHER_PIN='change-this-secret'
export SECRET_KEY='some-long-random-secret'
export SQLITE_PATH='./kelada.sqlite'
python app.py
```
Visit http://127.0.0.1:5000/teacher. Do not deploy with SQLite alone.
