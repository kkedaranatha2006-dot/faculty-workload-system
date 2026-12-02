# Faculty Workload Management System

A Flask application for managing faculty, weekly workload, department duties, and
timetables using MySQL.

## Project structure

```text
.
├── .github/workflows/ci.yml  # GitHub Actions syntax/dependency check
├── database/schema.sql       # MySQL tables for hosted database setup
├── public/
│   ├── css/style.css
│   └── js/script.js
├── templates/                # Flask/Jinja pages
├── app.py                    # Flask application and routes
├── database.py               # MySQL connection and local schema initialization
├── requirements.txt
└── .python-version           # Python version used by Vercel
```

## Run locally

Requirements: Python 3.10+ and a running MySQL server.

Set the connection settings in PowerShell (replace the values with your local
MySQL settings):

```powershell
$env:MYSQLHOST = "localhost"
$env:MYSQLPORT = "3306"
$env:MYSQLUSER = "root"
$env:MYSQLPASSWORD = "your-local-mysql-password"
```

Then install and start the application:

```powershell
py -m pip install -r requirements.txt
py app.py
```

The local app creates the `faculty_workload_db` database and its tables on startup
when `MYSQLDATABASE` is not set. Open <http://127.0.0.1:5000>.

## Push to GitHub

Create an empty GitHub repository, then run these commands from the project folder.
Replace the URL with your repository URL:

```powershell
git add -A
git status --short
git diff --cached --stat
git commit -m "Prepare app for Vercel deployment"
git branch -M main
git remote add origin https://github.com/YOUR-USER/YOUR-REPOSITORY.git
git push -u origin main
```

If `origin` is already configured, skip `git remote add origin`. Review the staged
files before committing. Never push `.env` files, passwords, database exports, or
other credentials.

## Deploy to Vercel

Vercel detects the Flask application from the `app` object in `app.py` and installs
the dependencies from `requirements.txt`. The Python version is set to 3.12 in
`.python-version`.

1. Create a hosted MySQL database that accepts connections from the deployed app.
   The database must be reachable over the network; `localhost` on Vercel is not
   your computer's MySQL server.
2. In Vercel, import the GitHub repository as a new project. Keep the project root
   set to the repository root and use the Flask/Python framework preset if asked.
3. Add these environment variables to the Vercel project for every environment
   you will use:
   - `SECRET_KEY`: a long, random secret value
   - `MYSQLHOST`: hosted MySQL hostname
   - `MYSQLPORT`: hosted MySQL port
   - `MYSQLUSER`: database username
   - `MYSQLPASSWORD`: database password
   - `MYSQLDATABASE`: existing database/schema name
4. Before using the deployed app, connect to the hosted database and execute
   `database/schema.sql` against the selected database. This creates the tables;
   the Vercel function does not run the local `init_db()` startup routine.
5. Deploy from Vercel and open the deployment URL. Vercel can automatically
   redeploy when new commits are pushed to the connected GitHub branch.

Vercel does not copy data from your local MySQL server. If you need existing
records online, export and import them into the hosted database separately.

## Password reset email (optional)

Gmail SMTP can be used without a paid email provider, subject to Google's sending
limits. Enable 2-Step Verification on the sending Google account and create an
App Password in its Google Account security settings. Use that App Password,
not the account's normal password.

Add these variables to the Vercel project for the Production environment:

- `SMTP_HOST` (Gmail: `smtp.gmail.com`)
- `SMTP_PORT` (optional; Gmail uses `587` by default)
- `SMTP_USERNAME`
- `SMTP_PASSWORD` (the Google App Password)
- `SMTP_FROM`

Use the sending Gmail address for both `SMTP_USERNAME` and `SMTP_FROM`. Never
commit SMTP credentials or share them in chat. Redeploy after adding or changing
these variables. Reset codes expire after 10 minutes.

## Public access

Visitors use the Production domain shown in the project's **Settings → Domains**;
they do not need a Vercel account to open the app. The app's own login is separate.
If visitors see a Vercel sign-in page instead, check **Settings → Deployment
Protection** and ensure Production is not protected by Vercel Authentication.

## Updating the deployment

After changing code, push the changes to the connected `main` branch. Vercel
builds and deploys that commit automatically. Check the latest entry under
**Deployments**, then open the Production domain to test it. If a function fails,
use the project's **Logs** page to inspect the runtime error.

## GitHub Actions

`.github/workflows/ci.yml` runs for pushes and pull requests. It installs the
Python dependencies and checks Python syntax. It does not deploy; Vercel handles
deployments from the connected GitHub repository.

## Features

- HOD and faculty accounts
- Faculty, workload, department-duty, and timetable management
- Weekly workload totals and reports
- HOD password reset by email code
