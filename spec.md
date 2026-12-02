# Faculty Workload Management System
## Product and Technical Specification

This document describes the existing application's features and provides a build
blueprint for recreating the project from an empty repository.

## 1. Product summary

Build a web application for a college department to maintain faculty accounts,
assign weekly teaching workload, manage weekly timetables and department duties,
and review workload summaries. The application has two roles: Head of Department
(HOD) and Faculty.

The application is a Flask server-rendered website backed by MySQL. A visitor
opens the public application URL and signs in to the application; a Vercel account
is only needed to manage the deployment.

## 2. Goals and scope

### Goals

- Let an HOD manage only the faculty and records belonging to that HOD.
- Let faculty view their own profile, assignments, timetable, and duties.
- Calculate weekly workload totals from the hours entered for teaching
  assignments.
- Provide workload summary reports for HODs.
- Support HOD password recovery by sending a short-lived code to the registered
  email address.
- Keep database credentials and email credentials in deployment environment
  variables, not in source control.

### Not included in the current scope

- Student accounts or student records.
- Separate class/subject administration; classes and subjects are entered as
  part of workload and timetable records.
- Payroll, attendance, leave management, or automatic workload optimization.
- Automatically deriving workload hours from timetable periods.
- Sending reset codes on screen. Reset codes are delivered by email.

## 3. User roles and access

### HOD

- Registers with an email address and password.
- Signs in using the registered email address.
- Creates and manages faculty records owned by that HOD.
- Assigns and deletes workload records, timetable entries, and department duties
  for those faculty members.
- Views department workload reports and dashboard summaries.
- Can request an email code to reset the HOD password.

### Faculty

- Signs in using a faculty username and password created by an HOD.
- Views their own faculty profile, teaching workload, weekly hours, timetable,
  classes/subjects, and department duties.
- Cannot create or delete department records or view another faculty member's
  information.

### Public visitor

- Can open the login, HOD registration, and HOD password-reset pages.
- Must authenticate in the application to use protected pages.

## 4. Functional requirements

### 4.1 Login and account registration

- The login page has a role selector for HOD Login and Faculty Login.
- HOD login uses the registered email address. Faculty login uses the assigned
  username.
- Passwords are stored as password hashes and checked during sign-in.
- Only accounts with an approved status may sign in.
- HOD registration collects email, password, and password confirmation.
- Registration validates email shape, limits email length to 254 characters,
  requires a password of at least 8 characters, and requires matching passwords.
- A duplicate HOD email must be rejected with a user-facing message.
- A successful login creates a session and redirects to the role-appropriate
  dashboard.
- Logout clears the application session.

### 4.2 HOD dashboard

Display:

- Number of faculty owned by the signed-in HOD.
- Number of workload assignments.
- Total assigned weekly hours.
- Quick workload overview with assignment count and total weekly hours.
- Quick links to workload, timetable, classes/subjects, and department duties.
- College name and logo settings for the browser.

The college name and logo are currently stored in browser `localStorage`; they
are not shared between users or devices.

### 4.3 Faculty management

- Provide separate expandable sections for **Add New Faculty** and
  **Faculty List**.
- Add faculty with full name, department, email, designation, and username.
- Create a Faculty login account associated with that faculty record.
- List only faculty owned by the signed-in HOD.
- Allow the HOD to delete a faculty member after confirmation.
- Deleting a faculty member deletes that faculty login and associated workload,
  timetable, and duty records.

Current implementation assigns the same default password (`faculty123`) to
new Faculty accounts. A rebuild should replace this with a unique, secure
invitation or temporary-password flow and require a password change at first
login. Do not retain a shared default password in a production system.

### 4.4 Workload assignment

- Provide an **Assign New Workload** form and a way to select a faculty member
  to view their assignments.
- Each workload record includes faculty, subject, class/section, semester, and
  hours per week.
- Required fields must be provided.
- Hours must be a whole number from 1 through 40.
- HODs can delete an assignment belonging to their own faculty.
- Faculty can see only their own assignments.
- Weekly workload total is the sum of the `hours` values for the faculty
  member's workload records.

Workload is manually entered; it is not calculated from timetable duration.
There is no current maximum-total-hours rule.

### 4.5 Timetable

- HODs can add a timetable entry for faculty they own.
- Entry fields: faculty, subject, class/section, semester, day, period, start
  time, end time, and optional room/lab.
- The available days are Monday through Saturday.
- HODs can view a selected faculty member's timetable and delete its entries.
- Faculty can view only their own timetable and cannot add or delete entries.
- Timetables are displayed in day and period order.

The current implementation requires the main fields but does not check for
overlapping periods, validate that the end time is after the start time, or
ensure timetable hours match workload hours. These checks should be considered
for a new implementation.

### 4.6 Department duties

- HODs can assign a duty to faculty they own.
- Each duty includes a required duty name and optional details.
- HODs can select a faculty member to list and delete that member's duties.
- Faculty can view only their own duties.

### 4.7 Reports

- Reports are available to HODs only.
- Show faculty name, department, designation, number of workload assignments,
  total weekly hours, and a workload level.
- Workload level rules in the current application:
  - More than 20 hours: **High**
  - Exactly 0 hours: **None**
  - 1 through 20 hours: **Assigned**
- Provide a print action using the browser's print function.
- Sort faculty by weekly hours, highest first, then by name.

### 4.8 Password recovery

- Password recovery is for HOD accounts only.
- The HOD enters the registered email address and requests a six-digit code.
- The code is emailed through SMTP; it is never shown on the public page.
- Reset codes are stored as hashes, expire after 10 minutes, and allow at most
  five verification attempts.
- A new code is throttled for one minute after a code has been created.
- A successful reset replaces the password hash and invalidates the code.
- Responses should not disclose whether an email address belongs to an account.
- If SMTP is not configured, show a clear setup message rather than pretending
  that an email was sent.

SMTP configuration:

- `SMTP_HOST`
- `SMTP_PORT` (optional; defaults to `587`)
- `SMTP_USERNAME`
- `SMTP_PASSWORD`
- `SMTP_FROM`

For Gmail, use a Google App Password, not the normal Google account password.
SMTP is optional for the rest of the application but required for email reset.

### 4.9 Database error handling

- Log database exceptions on the server for administrators.
- Show users a generic service-unavailable message; never expose database
  passwords, SQL, or raw exception details in the page.
- Return an appropriate temporary-service error response when MySQL is
  unavailable.

## 5. Main pages and navigation

### Public pages

- Login
- HOD registration
- Forgot/reset HOD password

### Signed-in navigation

- Home
- Timetable
- Logout

Additional HOD-only navigation:

- Faculty Management
- Assign Workload
- Department Duties
- Reports

Faculty Management contains **Add New Faculty** and **Faculty List** options.
Workload Assignment contains **Assign New Workload** and faculty-specific
assignment viewing. Department Duties contains **Assign Duty** and
faculty-specific duty viewing.

## 6. Data model

Use MySQL with these logical tables:

### `users`

- `id`: primary key
- `username`: unique login name; required
- `email`: nullable, unique email
- `password_hash`: required hashed password
- `role`: `HOD` or `Faculty`
- `faculty_id`: nullable link to a faculty profile
- `status`: `pending`, `approved`, or `rejected`; defaults to `approved`

HODs sign in by email. Faculty sign in by username.

### `faculty`

- `id`: primary key
- `name`: required
- `department`: required
- `email`: required
- `designation`: required
- `owner_hod_id`: nullable link to the HOD who owns the record

### `workload`

- `id`: primary key
- `faculty_id`: required faculty link
- `subject`: required
- `class_name`: required
- `semester`: required
- `hours`: required integer hours per week

### `timetable`

- `id`: primary key
- `faculty_id`: required faculty link
- `subject`, `class_name`, `semester`: required
- `day`, `period`, `start_time`, `end_time`: required
- `room`: optional

### `duties`

- `id`: primary key
- `faculty_id`: required faculty link
- `duty`: required duty name
- `details`: optional description

### `password_reset_codes`

- `user_id`: primary key and user link
- `code_hash`: hashed code
- `expires_at`: expiry timestamp
- `created_at`: creation timestamp
- `attempts`: number of attempted code verifications

Use foreign keys. Deleting a faculty profile cascades to its workload,
timetable, and duty records. Deleting a user referenced by a faculty ownership
link sets the owner link to null.

## 7. Technical architecture

- Backend: Python 3.12 and Flask.
- Database: MySQL using `mysql-connector-python`.
- Views: Jinja templates in `templates/`.
- Static assets: CSS and JavaScript in `public/`.
- Sessions: Flask signed-cookie sessions using `SECRET_KEY`.
- Password hashing: Werkzeug password hashing utilities.
- Email: Python SMTP client with STARTTLS for password recovery.
- Hosting: Vercel Python function for the Flask application; a separate
  network-accessible MySQL provider for persistent data.
- Source control and CI: GitHub; GitHub Actions installs dependencies, compiles
  Python files, and runs unit tests.

Suggested project structure:

```text
project-root/
|-- app.py
|-- database.py
|-- requirements.txt
|-- .python-version
|-- README.md
|-- spec.md
|-- database/
|   `-- schema.sql
|-- templates/
|-- public/
|   |-- css/
|   `-- js/
|-- tests/
`-- .github/
    `-- workflows/
```

## 8. Configuration and deployment

### Required application settings

- `SECRET_KEY`: long, random, private Flask signing secret. Generate once and
  store it in the hosting provider's environment settings. Do not commit it.
- `MYSQLHOST`: reachable MySQL hostname. For a database hosted outside Vercel,
  use its public host/proxy host, not `localhost` or a private-only hostname.
- `MYSQLPORT`: MySQL port number.
- `MYSQLUSER`: database username.
- `MYSQLPASSWORD`: database password.
- `MYSQLDATABASE`: existing database/schema name.

Set variables in the same Vercel environment as the deployment being tested,
such as Production or Preview. Changing variables requires a new deployment.

### Database setup

- Create the hosted MySQL database before using the deployed application.
- Execute `database/schema.sql` against the selected database once when creating
  a fresh database.
- The SQL schema creates tables; it does not create the hosted database itself.
- Vercel does not connect to a MySQL server running only on a developer's
  computer.
- Never commit credentials, `.env` files, Google App Passwords, or database
  exports containing private information.

### Deployment workflow

1. Create a GitHub repository and push the project.
2. Create and configure a hosted MySQL database.
3. Configure the required environment variables in Vercel.
4. Run the schema against the hosted database.
5. Import the GitHub repository into Vercel and deploy from the repository root.
6. Confirm the deployment is public if public access is intended; disable Vercel
   Deployment Protection for Production if it blocks visitors.
7. Test registration, both roles, data ownership, CRUD operations, reports, and
   password recovery.
8. Inspect Vercel runtime logs if the application shows a database error.

## 9. Security and reliability requirements for a rebuild

- Enforce role checks on the server for every protected route; hiding a link in
  the UI is not authorization.
- Scope every HOD read, create, and delete operation to that HOD's own faculty.
- Scope every Faculty read to the signed-in faculty ID.
- Use parameterized SQL queries.
- Hash all user passwords and reset codes; never store them in plain text.
- Use a unique initial faculty credential or invitation flow; never use a shared
  default password in production.
- Use HTTPS and secure session cookies in production.
- Keep all secrets in environment settings and never print them to logs.
- Use POST for data-changing actions and protect forms against CSRF.
- Validate form data server-side, including IDs, numeric ranges, and time values.
- Avoid revealing account existence during password recovery.
- Log operational errors without displaying sensitive details to users.
- Back up the hosted database and define a recovery procedure before production
  use.

## 10. Acceptance checklist

- [ ] Public login, registration, and password-reset pages load without a
  Vercel account.
- [ ] Unauthenticated users are redirected from protected pages to login.
- [ ] HOD and Faculty roles land on the correct dashboard.
- [ ] HODs can only view and manage their own faculty and records.
- [ ] Faculty can only see their own profile, workload, timetable, and duties.
- [ ] Workload hours reject values outside 1-40 and totals sum correctly.
- [ ] Timetable and duty create/list/delete flows work for authorized HODs.
- [ ] Reports show correct counts, weekly totals, levels, sorting, and print view.
- [ ] Reset codes are emailed, expire, limit attempts, and cannot be reused.
- [ ] Missing SMTP configuration is clearly reported on the reset page.
- [ ] Database outages show a safe service error and leave useful server logs.
- [ ] Secrets are absent from Git history and public error pages.
- [ ] Unit tests and GitHub Actions pass.

## 11. Build order from an empty project

1. Create the repository and Python 3.12 virtual environment.
2. Add Flask and MySQL dependencies and configure environment variables.
3. Create the MySQL schema and verify database connectivity locally.
4. Implement session login, HOD registration, role checks, and logout.
5. Implement HOD-owned faculty management and faculty login.
6. Implement workload assignment and weekly-hour aggregation.
7. Implement timetable management and faculty read-only views.
8. Implement department duties and faculty read-only views.
9. Implement HOD dashboards and printable reports.
10. Implement SMTP-based HOD password reset and its expiry/attempt rules.
11. Add database error handling, security protections, and focused tests.
12. Deploy the database and application, configure environment variables, and
    verify every acceptance item using the deployed public URL.

## 12. Current project status and known gaps

This specification was prepared from the current Flask/MySQL project. Its
existing feature set includes HOD and Faculty login, faculty management,
workload assignment and totals, timetable, department duties, reports, and
SMTP-based HOD password recovery.

At the time this specification was written, a hosted MySQL database had not yet
been created in the user's setup. The Vercel application therefore cannot
operate fully until a reachable database is created, its environment variables
are configured, and the schema is applied.

The current implementation does not provide edit forms for faculty, workload,
timetable, or duties; it supports create/list/delete flows. College branding is
stored in each browser rather than centrally. Faculty accounts currently use a
shared default password, which should be replaced as described above before
production use.
