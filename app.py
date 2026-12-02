import os
import re
import secrets
import smtplib
import ssl
from email.message import EmailMessage

from flask import Flask, abort, render_template, request, redirect, url_for, session, flash
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from database import DBError as MySQLError, get_db, init_db

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "public"),
    static_url_path="",
)
secret_key = os.environ.get("SECRET_KEY")
app.secret_key = secret_key or "rymec-faculty-workload-secret-key-2026"
app.config["SESSION_COOKIE_SECURE"] = bool(
    os.environ.get("VERCEL") or os.environ.get("PORT")
)

_db_initialized = False


@app.before_request
def ensure_db_initialized():
    global _db_initialized
    if _db_initialized or request.endpoint == "static":
        return
    try:
        init_db()
        _db_initialized = True
    except Exception:
        app.logger.exception("Database initialization check failed.")


@app.errorhandler(MySQLError)
def handle_database_error(error):
    app.logger.exception("A database operation failed.")
    return render_template("database_error.html"), 503


def smtp_is_configured():
    return all(os.environ.get(name) for name in (
        "SMTP_HOST",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "SMTP_FROM",
    ))


def send_password_reset_code(recipient, code):
    required_settings = ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM")
    missing_settings = [name for name in required_settings if not os.environ.get(name)]
    if missing_settings:
        raise RuntimeError(
            "Email delivery is not configured. Set " + ", ".join(missing_settings) + "."
        )

    try:
        port = int(os.environ.get("SMTP_PORT", "587"))
    except ValueError as exc:
        raise RuntimeError("SMTP_PORT must be a valid port number.") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("SMTP_PORT must be between 1 and 65535.")

    message = EmailMessage()
    message["Subject"] = "HOD password reset code"
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = recipient
    message.set_content(
        "Your HOD password reset code is: " + code +
        "\n\nThis code expires in 10 minutes. If you did not request this, ignore this email."
    )

    with smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=15) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)


def valid_email(email):
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email))


def login_required(role=None):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            if role and session.get("role") != role:
                flash("You do not have permission to access that page.", "error")
                return redirect(url_for("dashboard"))
            return func(*args, **kwargs)
        return wrapper
    return decorator


def faculty_belongs_to_hod(cursor, faculty_id):
    cursor.execute(
        "SELECT id FROM faculty WHERE id=%s AND owner_hod_id=%s",
        (faculty_id, session.get("user_id")),
    )
    return cursor.fetchone() is not None


@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "")
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        if role == "HOD":
            identifier = identifier.lower()
            cursor.execute(
                """SELECT * FROM users
                WHERE role=%s AND (email=%s OR (email IS NULL AND username=%s))""",
                (role, identifier, identifier)
            )
        else:
            cursor.execute("SELECT * FROM users WHERE username=%s AND role=%s", (identifier, role))
        user = cursor.fetchone()
        cursor.close()
        conn.close()
        if user and user["status"] == "approved" and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["username"] = user["email"] or user["username"]
            session["role"] = user["role"]
            session["faculty_id"] = user["faculty_id"]
            return redirect(url_for("dashboard"))
        flash("Invalid login or password. Please try again.", "error")
    return render_template("login.html")


@app.route("/hod-register", methods=["GET", "POST"])
def hod_register():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not valid_email(email) or len(email) > 254:
            flash("Enter a valid Gmail address.", "error")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
        elif password != confirm_password:
            flash("Passwords do not match.", "error")
        else:
            conn = get_db()
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """INSERT INTO users (username, email, password_hash, role)
                    VALUES (%s, %s, %s, %s)""",
                    (
                        "hod_" + secrets.token_hex(16),
                        email,
                        generate_password_hash(password),
                        "HOD",
                    )
                )
                conn.commit()
            except Exception:
                conn.rollback()
                flash("Registration failed. That email may already be registered.", "error")
            else:
                flash("HOD registration successful. Please login.", "success")
                cursor.close()
                conn.close()
                return redirect(url_for("login"))
            cursor.close()
            conn.close()

    return render_template("hod_register.html")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    step = "send"
    email = ""

    if request.method == "POST":
        step = request.form.get("step", "send")
        email = request.form.get("email", "").strip().lower()

        if step == "send":
            if not valid_email(email) or len(email) > 254:
                flash("Enter a valid email address.", "error")
                return render_template("forgot_password.html", step="send", email=email)
            if not smtp_is_configured():
                flash(
                    "Password reset email is not configured. Add SMTP_HOST, "
                    "SMTP_USERNAME, SMTP_PASSWORD, and SMTP_FROM to the Production "
                    "environment, then redeploy. SMTP_PORT is optional and defaults to 587.",
                    "error"
                )
                return render_template("forgot_password.html", step="send", email=email)

            conn = get_db()
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute(
                    "SELECT id FROM users WHERE email=%s AND role='HOD'",
                    (email,)
                )
                user = cursor.fetchone()
                if user:
                    cursor.execute(
                        """SELECT created_at >= DATE_SUB(NOW(), INTERVAL 1 MINUTE) AS recently_sent
                        FROM password_reset_codes WHERE user_id=%s""",
                        (user["id"],)
                    )
                    recent_code = cursor.fetchone()
                    if recent_code and recent_code["recently_sent"]:
                        flash(
                            "If an HOD account uses that email, a reset code has been sent.",
                            "success"
                        )
                    else:
                        code = f"{secrets.randbelow(1_000_000):06d}"
                        code_hash = generate_password_hash(code)
                        cursor.execute(
                            """INSERT INTO password_reset_codes
                            (user_id, code_hash, expires_at, created_at, attempts)
                            VALUES (%s, %s, DATE_ADD(NOW(), INTERVAL 10 MINUTE), NOW(), 0)
                            ON DUPLICATE KEY UPDATE
                                code_hash=VALUES(code_hash),
                                expires_at=VALUES(expires_at),
                                created_at=VALUES(created_at),
                                attempts=0""",
                            (user["id"], code_hash)
                        )
                        conn.commit()
                        try:
                            send_password_reset_code(email, code)
                        except (RuntimeError, smtplib.SMTPException, OSError) as exc:
                            cursor.execute(
                                """DELETE FROM password_reset_codes
                                WHERE user_id=%s AND code_hash=%s""",
                                (user["id"], code_hash)
                            )
                            conn.commit()
                            raise RuntimeError(
                                "The reset email could not be sent. Check the SMTP settings and try again."
                            ) from exc
                        flash(
                            "If an HOD account uses that email, a reset code has been sent.",
                            "success"
                        )
                else:
                    flash(
                        "If an HOD account uses that email, a reset code has been sent.",
                        "success"
                    )
            except (RuntimeError, smtplib.SMTPException, OSError) as exc:
                conn.rollback()
                flash(str(exc), "error")
            finally:
                cursor.close()
                conn.close()

            return render_template("forgot_password.html", step="reset", email=email)

        if step == "reset":
            code = request.form.get("code", "").strip()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            if not valid_email(email) or not re.fullmatch(r"\d{6}", code):
                flash("Enter the email address and six-digit code from the message.", "error")
                return render_template("forgot_password.html", step="reset", email=email)
            if len(password) < 8:
                flash("Password must contain at least 8 characters.", "error")
                return render_template("forgot_password.html", step="reset", email=email)
            if password != confirm_password:
                flash("Passwords do not match.", "error")
                return render_template("forgot_password.html", step="reset", email=email)

            conn = get_db()
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute(
                    "SELECT id FROM users WHERE email=%s AND role='HOD'",
                    (email,)
                )
                user = cursor.fetchone()
                if not user:
                    flash("The code is invalid or expired. Request a new one.", "error")
                    return render_template("forgot_password.html", step="send", email="")

                cursor.execute(
                    """SELECT code_hash, attempts, expires_at > NOW() AS is_valid
                    FROM password_reset_codes WHERE user_id=%s FOR UPDATE""",
                    (user["id"],)
                )
                reset = cursor.fetchone()
                if (not reset or not reset["code_hash"] or not reset["is_valid"]
                        or reset["attempts"] >= 5):
                    conn.rollback()
                    flash("The code is invalid or expired. Request a new one.", "error")
                    return render_template("forgot_password.html", step="send", email="")

                if not check_password_hash(reset["code_hash"], code):
                    attempts = reset["attempts"] + 1
                    cursor.execute(
                        """UPDATE password_reset_codes
                        SET attempts=%s, code_hash=IF(%s >= 5, NULL, code_hash)
                        WHERE user_id=%s""",
                        (attempts, attempts, user["id"])
                    )
                    conn.commit()
                    flash("The code is invalid or expired. Request a new one.", "error")
                    return render_template("forgot_password.html", step="reset", email=email)

                cursor.execute(
                    "UPDATE users SET password_hash=%s WHERE id=%s AND role='HOD'",
                    (generate_password_hash(password), user["id"])
                )
                cursor.execute(
                    "UPDATE password_reset_codes SET code_hash=NULL, attempts=5 WHERE user_id=%s",
                    (user["id"],)
                )
                conn.commit()
                flash("Password changed. You can now log in.", "success")
                return redirect(url_for("login"))
            finally:
                cursor.close()
                conn.close()

    return render_template("forgot_password.html", step=step, email=email)


@app.route("/dashboard")
@login_required()
def dashboard():
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    if session["role"] == "HOD":
        hod_id = session["user_id"]
        cursor.execute(
            "SELECT COUNT(*) AS count FROM faculty WHERE owner_hod_id=%s",
            (hod_id,),
        )
        faculty_count = cursor.fetchone()["count"]
        cursor.execute("""
            SELECT COUNT(*) AS count FROM workload w
            JOIN faculty f ON f.id=w.faculty_id
            WHERE f.owner_hod_id=%s
        """, (hod_id,))
        workload_count = cursor.fetchone()["count"]
        cursor.execute("""
            SELECT COALESCE(SUM(w.hours),0) AS total FROM workload w
            JOIN faculty f ON f.id=w.faculty_id
            WHERE f.owner_hod_id=%s
        """, (hod_id,))
        total_hours = cursor.fetchone()["total"]
        cursor.execute("""
            SELECT f.*, COALESCE(SUM(w.hours),0) AS total_hours
            FROM faculty f LEFT JOIN workload w ON f.id=w.faculty_id
            WHERE f.owner_hod_id=%s
            GROUP BY f.id ORDER BY f.name
        """, (hod_id,))
        faculty = cursor.fetchall()
        cursor.close()
        conn.close()
        return render_template("hod_dashboard.html", faculty_count=faculty_count,
                               workload_count=workload_count, total_hours=total_hours, faculty=faculty)
    faculty_id = session.get("faculty_id")
    cursor.execute("SELECT * FROM faculty WHERE id=%s", (faculty_id,))
    faculty = cursor.fetchone()
    cursor.execute("SELECT * FROM workload WHERE faculty_id=%s ORDER BY subject", (faculty_id,))
    workload = cursor.fetchall()
    cursor.execute("SELECT * FROM duties WHERE faculty_id=%s ORDER BY duty", (faculty_id,))
    duties = cursor.fetchall()
    cursor.execute("SELECT * FROM timetable WHERE faculty_id=%s ORDER BY FIELD(day,'Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'), period", (faculty_id,))
    timetable_rows = cursor.fetchall()
    total_hours = sum(row["hours"] for row in workload)
    cursor.close()
    conn.close()
    return render_template("faculty_dashboard.html", faculty=faculty, workload=workload,
                           duties=duties, timetable=timetable_rows, total_hours=total_hours)

@app.route("/faculty", methods=["GET", "POST"])
@login_required("HOD")
def faculty():
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        department = request.form.get("department", "").strip()
        phone = request.form.get("phone", "").strip()
        designation = request.form.get("designation", "").strip()
        username = request.form.get("username", "").strip()
        password = "faculty123"
        if all([name, department, phone, designation, username]):
            try:
                cursor.execute(
                    """INSERT INTO faculty
                    (name,department,phone,designation,owner_hod_id)
                    VALUES(%s,%s,%s,%s,%s)""",
                    (name, department, phone, designation, session.get("user_id")),
                )
                faculty_id = cursor.lastrowid
                cursor.execute("INSERT INTO users(username,password_hash,role,faculty_id) VALUES(%s,%s,%s,%s)",
                               (username, generate_password_hash(password), "Faculty", faculty_id))
                conn.commit()
                flash("Faculty member and login account added successfully.", "success")
            except Exception as exc:
                conn.rollback()
                flash("Could not add faculty. Check that the username is unique.", "error")
        else:
            flash("Please fill in every field.", "error")
        cursor.close()
        conn.close()
        return redirect(url_for("faculty"))
    cursor.execute("""
        SELECT f.*, u.username FROM faculty f
        LEFT JOIN users u ON u.faculty_id=f.id
        WHERE f.owner_hod_id=%s ORDER BY f.name
    """, (session.get("user_id"),))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template("faculty.html", faculty=rows)


@app.route("/faculty/<int:faculty_id>/delete", methods=["POST"])
@login_required("HOD")
def delete_faculty(faculty_id):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id FROM faculty WHERE id=%s AND owner_hod_id=%s FOR UPDATE",
            (faculty_id, session.get("user_id")),
        )
        if cursor.fetchone() is None:
            conn.rollback()
            flash("Faculty record not found.", "error")
            return redirect(url_for("faculty"))

        cursor.execute("DELETE FROM users WHERE faculty_id=%s", (faculty_id,))
        cursor.execute("DELETE FROM faculty WHERE id=%s", (faculty_id,))
        if cursor.rowcount != 1:
            conn.rollback()
            flash("Faculty record was not deleted.", "error")
        else:
            conn.commit()
            flash("Faculty member and associated records deleted.", "success")
    except MySQLError:
        conn.rollback()
        app.logger.exception("Failed to delete faculty record %s", faculty_id)
        flash("Could not delete faculty. The database changes were rolled back.", "error")
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("faculty"))


@app.route("/workload", methods=["GET", "POST"])
@login_required("HOD")
def workload():
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    if request.method == "POST":
        faculty_id = request.form.get("faculty_id")
        subject = request.form.get("subject", "").strip()
        class_name = request.form.get("class_name", "").strip()
        semester = request.form.get("semester", "").strip()
        try:
            hours = int(request.form.get("hours", "0"))
            if hours <= 0 or hours > 40 or not all([faculty_id, subject, class_name, semester]):
                raise ValueError()
            if not faculty_belongs_to_hod(cursor, faculty_id):
                flash("Select a faculty member from your own account.", "error")
            else:
                cursor.execute("INSERT INTO workload(faculty_id,subject,class_name,semester,hours) VALUES(%s,%s,%s,%s,%s)",
                               (faculty_id, subject, class_name, semester, hours))
                conn.commit()
                flash("Workload assigned successfully.", "success")
        except ValueError:
            flash("Please enter valid workload details (hours between 1 and 40).", "error")
        except Exception:
            conn.rollback()
            flash("Unable to save workload. Please check the entered details.", "error")
        cursor.close()
        conn.close()
        return redirect(url_for("workload"))
    cursor.execute(
        "SELECT * FROM faculty WHERE owner_hod_id=%s ORDER BY name",
        (session.get("user_id"),),
    )
    faculty_rows = cursor.fetchall()
    selected_faculty = None
    selected_id = request.args.get("faculty_id")
    if selected_id is not None:
        try:
            selected_id = int(selected_id)
        except ValueError:
            cursor.close()
            conn.close()
            abort(404)
        selected_faculty = next((f for f in faculty_rows if f["id"] == selected_id), None)
        if selected_faculty is None:
            cursor.close()
            conn.close()
            abort(404)
        cursor.execute("""
            SELECT w.*, f.name AS faculty_name FROM workload w
            JOIN faculty f ON f.id=w.faculty_id WHERE w.faculty_id=%s ORDER BY w.subject
        """, (selected_id,))
        assignments = cursor.fetchall()
    else:
        assignments = []
    cursor.close()
    conn.close()
    return render_template("workload.html", faculty=faculty_rows, assignments=assignments, selected_faculty=selected_faculty)

@app.route("/workload/<int:assignment_id>/delete", methods=["POST"])
@login_required("HOD")
def delete_workload_assignment(assignment_id):
    faculty_id = request.form.get("faculty_id", type=int)
    if faculty_id is None:
        flash("Select a faculty member before deleting a workload assignment.", "error")
        return redirect(url_for("workload"))

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """SELECT w.id FROM workload w
            JOIN faculty f ON f.id=w.faculty_id
            WHERE w.id=%s AND w.faculty_id=%s AND f.owner_hod_id=%s
            FOR UPDATE""",
            (assignment_id, faculty_id, session.get("user_id")),
        )
        if cursor.fetchone() is None:
            conn.rollback()
            flash("Workload assignment not found.", "error")
        else:
            cursor.execute(
                """DELETE w FROM workload w
                JOIN faculty f ON f.id=w.faculty_id
                WHERE w.id=%s AND w.faculty_id=%s AND f.owner_hod_id=%s""",
                (assignment_id, faculty_id, session.get("user_id")),
            )
            if cursor.rowcount != 1:
                conn.rollback()
                flash("Workload assignment was not deleted.", "error")
            else:
                conn.commit()
                flash("Workload assignment deleted.", "success")
    except MySQLError:
        conn.rollback()
        app.logger.exception(
            "Failed to delete workload assignment %s for faculty %s",
            assignment_id,
            faculty_id,
        )
        flash("Could not delete the workload assignment. The database changes were rolled back.", "error")
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("workload", faculty_id=faculty_id))

@app.route("/timetable", methods=["GET", "POST"])
@login_required()
def timetable():
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    if request.method == "POST":
        if session.get("role") != "HOD":
            flash("Only HOD can add timetable entries.", "error")
            cursor.close(); conn.close()
            return redirect(url_for("timetable"))
        values = [request.form.get(k, "").strip() for k in ("faculty_id", "subject", "class_name", "semester", "day", "period", "start_time", "end_time", "room")]
        if all(values[:8]):
            if not faculty_belongs_to_hod(cursor, values[0]):
                flash("Select a faculty member from your own account.", "error")
            else:
                try:
                    cursor.execute("INSERT INTO timetable(faculty_id,subject,class_name,semester,day,period,start_time,end_time,room) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)", values)
                    conn.commit()
                    flash("Timetable entry added successfully.", "success")
                except Exception:
                    conn.rollback()
                    flash("Could not add timetable entry. Check the details.", "error")
        else:
            flash("Please fill in all required timetable fields.", "error")
        cursor.close(); conn.close()
        return redirect(url_for("timetable"))
    if session.get("role") == "HOD":
        cursor.execute(
            "SELECT * FROM faculty WHERE owner_hod_id=%s ORDER BY name",
            (session.get("user_id"),),
        )
        faculty_rows = cursor.fetchall()
        selected_faculty = None
        selected_id = request.args.get("faculty_id")
        if selected_id is not None:
            try:
                selected_id = int(selected_id)
            except ValueError:
                cursor.close(); conn.close()
                abort(404)
            selected_faculty = next((f for f in faculty_rows if f["id"] == selected_id), None)
            if selected_faculty is None:
                cursor.close(); conn.close()
                abort(404)
            cursor.execute("""
                SELECT t.*, f.name AS faculty_name
                FROM timetable t JOIN faculty f ON f.id=t.faculty_id
                WHERE t.faculty_id=%s AND f.owner_hod_id=%s
                ORDER BY FIELD(t.day,'Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'), t.period
            """, (selected_id, session.get("user_id")))
            rows = cursor.fetchall()
        else:
            rows = []
    else:
        faculty_rows = []
        selected_faculty = None
        cursor.execute("SELECT t.*, f.name AS faculty_name FROM timetable t JOIN faculty f ON f.id=t.faculty_id WHERE t.faculty_id=%s ORDER BY FIELD(day,'Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'), period", (session.get("faculty_id"),))
        rows = cursor.fetchall()
    cursor.close(); conn.close()
    return render_template("timetable.html", faculty=faculty_rows, entries=rows, selected_faculty=selected_faculty, is_hod=session.get("role") == "HOD")

@app.route("/timetable/<int:entry_id>/delete", methods=["POST"])
@login_required("HOD")
def delete_timetable_entry(entry_id):
    faculty_id = request.form.get("faculty_id", type=int)
    if faculty_id is None:
        flash("Select a faculty member before deleting a timetable entry.", "error")
        return redirect(url_for("timetable"))

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """SELECT t.id FROM timetable t
            JOIN faculty f ON f.id=t.faculty_id
            WHERE t.id=%s AND t.faculty_id=%s AND f.owner_hod_id=%s
            FOR UPDATE""",
            (entry_id, faculty_id, session.get("user_id")),
        )
        if cursor.fetchone() is None:
            conn.rollback()
            flash("Timetable entry not found.", "error")
        else:
            cursor.execute(
                """DELETE t FROM timetable t
                JOIN faculty f ON f.id=t.faculty_id
                WHERE t.id=%s AND t.faculty_id=%s AND f.owner_hod_id=%s""",
                (entry_id, faculty_id, session.get("user_id")),
            )
            if cursor.rowcount != 1:
                conn.rollback()
                flash("Timetable entry was not deleted.", "error")
            else:
                conn.commit()
                flash("Timetable entry deleted.", "success")
    except MySQLError:
        conn.rollback()
        app.logger.exception("Failed to delete timetable entry %s for faculty %s", entry_id, faculty_id)
        flash("Could not delete the timetable entry. The database changes were rolled back.", "error")
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("timetable", faculty_id=faculty_id))

@app.route("/duties", methods=["GET", "POST"])
@login_required("HOD")
def duties():
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    if request.method == "POST":
        faculty_id = request.form.get("faculty_id")
        duty = request.form.get("duty", "").strip()
        details = request.form.get("details", "").strip()
        if faculty_id and duty:
            if not faculty_belongs_to_hod(cursor, faculty_id):
                flash("Select a faculty member from your own account.", "error")
            else:
                cursor.execute("INSERT INTO duties(faculty_id,duty,details) VALUES(%s,%s,%s)",
                               (faculty_id, duty, details))
                conn.commit()
                flash("Department duty assigned.", "success")
        else:
            flash("Faculty and duty name are required.", "error")
        cursor.close()
        conn.close()
        return redirect(url_for("duties"))
    cursor.execute(
        "SELECT * FROM faculty WHERE owner_hod_id=%s ORDER BY name",
        (session.get("user_id"),),
    )
    faculty_rows = cursor.fetchall()
    selected_faculty = None
    selected_id = request.args.get("faculty_id")
    if selected_id is not None:
        try:
            selected_id = int(selected_id)
        except ValueError:
            cursor.close()
            conn.close()
            abort(404)
        selected_faculty = next((f for f in faculty_rows if f["id"] == selected_id), None)
        if selected_faculty is None:
            cursor.close()
            conn.close()
            abort(404)
        cursor.execute("""
            SELECT d.* FROM duties d
            JOIN faculty f ON f.id=d.faculty_id
            WHERE d.faculty_id=%s AND f.owner_hod_id=%s ORDER BY d.duty
        """, (selected_id, session.get("user_id")))
        duty_rows = cursor.fetchall()
    else:
        duty_rows = []
    cursor.close()
    conn.close()
    return render_template("duties.html", faculty=faculty_rows, duties=duty_rows, selected_faculty=selected_faculty)

@app.route("/duties/<int:duty_id>/delete", methods=["POST"])
@login_required("HOD")
def delete_duty(duty_id):
    faculty_id = request.form.get("faculty_id", type=int)
    if faculty_id is None:
        flash("Select a faculty member before deleting a duty.", "error")
        return redirect(url_for("duties"))

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """SELECT d.id FROM duties d
            JOIN faculty f ON f.id=d.faculty_id
            WHERE d.id=%s AND d.faculty_id=%s AND f.owner_hod_id=%s
            FOR UPDATE""",
            (duty_id, faculty_id, session.get("user_id")),
        )
        if cursor.fetchone() is None:
            conn.rollback()
            flash("Assigned duty not found.", "error")
        else:
            cursor.execute(
                """DELETE d FROM duties d
                JOIN faculty f ON f.id=d.faculty_id
                WHERE d.id=%s AND d.faculty_id=%s AND f.owner_hod_id=%s""",
                (duty_id, faculty_id, session.get("user_id")),
            )
            if cursor.rowcount != 1:
                conn.rollback()
                flash("Assigned duty was not deleted.", "error")
            else:
                conn.commit()
                flash("Assigned duty deleted.", "success")
    except MySQLError:
        conn.rollback()
        app.logger.exception("Failed to delete duty %s for faculty %s", duty_id, faculty_id)
        flash("Could not delete the assigned duty. The database changes were rolled back.", "error")
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("duties", faculty_id=faculty_id))

@app.route("/reports")
@login_required("HOD")
def reports():
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT f.name, f.department, f.designation,
               COALESCE(SUM(w.hours),0) AS total_hours,
               COUNT(w.id) AS subject_count
        FROM faculty f LEFT JOIN workload w ON f.id=w.faculty_id
        WHERE f.owner_hod_id=%s
        GROUP BY f.id ORDER BY total_hours DESC, f.name
    """, (session.get("user_id"),))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template("reports.html", rows=rows)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

if __name__ == "__main__":
    init_db()
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
