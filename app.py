from datetime import date, datetime, timedelta
from functools import wraps
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db, init_db

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key-before-deployment"
init_db()

def require_role(role=None):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                flash("Please log in first.", "warning")
                return redirect(url_for("login"))
            if role and session.get("role") != role:
                flash("You do not have permission to open that page.", "error")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return wrapped
    return decorator

def dashboard_endpoint():
    return {"patient":"patient_dashboard","doctor":"doctor_dashboard","admin":"admin_dashboard"}.get(session.get("role"),"index")

def slots_between(start, end):
    current = datetime.strptime(start, "%H:%M")
    finish = datetime.strptime(end, "%H:%M")
    result = []
    while current + timedelta(minutes=30) <= finish:
        result.append(current.strftime("%H:%M"))
        current += timedelta(minutes=30)
    return result

def notify_waiting_patients(db, doctor_id, appointment_date, appointment_time):
    """Create in-app notifications for patients waiting for a slot that became free."""
    waiting = db.execute("""SELECT id, patient_id FROM slot_alert_requests
        WHERE doctor_id=? AND appointment_date=? AND appointment_time=? AND status='Waiting'""",
        (doctor_id, appointment_date, appointment_time)).fetchall()
    for item in waiting:
        db.execute("""INSERT INTO notifications
            (patient_id,doctor_id,appointment_date,appointment_time,message)
            VALUES(?,?,?,?,?)""",
            (item["patient_id"], doctor_id, appointment_date, appointment_time,
             f"A previously booked appointment slot is now available on {appointment_date} at {appointment_time}. Please check availability and book it if it is still free."))
        db.execute("UPDATE slot_alert_requests SET status='Notified' WHERE id=?", (item["id"],))

@app.route("/")
def index():
    db=get_db()
    count=db.execute("SELECT COUNT(*) n FROM doctors").fetchone()["n"]
    db.close()
    return render_template("index.html", doctor_count=count)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method=="POST":
        name=request.form.get("name","").strip()
        email=request.form.get("email","").strip().lower()
        password=request.form.get("password","")
        confirm=request.form.get("confirm_password","")
        if not name or not email or not password:
            flash("Please complete every field.","error")
        elif len(password)<8:
            flash("Password must be at least 8 characters.","error")
        elif password!=confirm:
            flash("Passwords do not match.","error")
        else:
            db=get_db()
            try:
                db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'patient')",
                           (name,email,generate_password_hash(password)))
                db.commit()
                flash("Account created. Please log in.","success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That email is already registered.","error")
            finally:
                db.close()
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower()
        password=request.form.get("password","")
        db=get_db()
        user=db.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
        db.close()
        if user and check_password_hash(user["password_hash"],password):
            session.clear()
            session.update(user_id=user["id"],user_name=user["name"],role=user["role"])
            flash("Welcome, "+user["name"]+"!","success")
            return redirect(url_for(dashboard_endpoint()))
        flash("Invalid email or password.","error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.","success")
    return redirect(url_for("index"))

@app.route("/dashboard")
@require_role()
def dashboard():
    return redirect(url_for(dashboard_endpoint()))

@app.route("/patient/dashboard")
@require_role("patient")
def patient_dashboard():
    db=get_db()
    appointments=db.execute("""SELECT a.*,u.name doctor_name,d.specialization
        FROM appointments a JOIN doctors d ON d.id=a.doctor_id
        JOIN users u ON u.id=d.user_id WHERE a.patient_id=?
        ORDER BY a.appointment_date DESC,a.appointment_time DESC""",(session["user_id"],)).fetchall()
    notifications=db.execute("""SELECT n.*,u.name doctor_name,d.specialization
        FROM notifications n JOIN doctors d ON d.id=n.doctor_id
        JOIN users u ON u.id=d.user_id WHERE n.patient_id=?
        ORDER BY n.created_at DESC,n.id DESC LIMIT 20""",(session["user_id"],)).fetchall()
    db.close()
    return render_template("patient/dashboard.html",appointments=appointments,notifications=notifications)

@app.route("/patient/doctors")
@require_role("patient")
def doctors():
    search=request.args.get("search","").strip()
    db=get_db()
    rows=db.execute("""SELECT d.*,u.name doctor_name FROM doctors d JOIN users u ON u.id=d.user_id
        WHERE u.name LIKE ? OR d.specialization LIKE ? ORDER BY u.name""",
        (f"%{search}%",f"%{search}%")).fetchall()
    db.close()
    return render_template("patient/doctors.html",doctors=rows,search=search)

@app.route("/patient/doctor/<int:doctor_id>")
@require_role("patient")
def doctor_details(doctor_id):
    db=get_db()
    doctor=db.execute("""SELECT d.*,u.name doctor_name FROM doctors d JOIN users u ON u.id=d.user_id
        WHERE d.id=?""",(doctor_id,)).fetchone()
    schedules=db.execute("SELECT * FROM schedules WHERE doctor_id=? AND schedule_date>=? ORDER BY schedule_date",
                         (doctor_id,date.today().isoformat())).fetchall()
    db.close()
    if not doctor: abort(404)
    return render_template("patient/doctor_details.html",doctor=doctor,schedules=schedules)

@app.route("/patient/book/<int:doctor_id>",methods=["GET","POST"])
@require_role("patient")
def book_appointment(doctor_id):
    chosen=request.values.get("appointment_date","").strip()
    db=get_db()
    doctor=db.execute("SELECT d.*,u.name doctor_name FROM doctors d JOIN users u ON u.id=d.user_id WHERE d.id=?",
                      (doctor_id,)).fetchone()
    if not doctor:
        db.close()
        abort(404)
    schedule=None
    slot_data=[]
    if chosen:
        try:
            parsed=date.fromisoformat(chosen)
        except ValueError:
            parsed=None
        if not parsed or parsed<date.today():
            flash("Choose today or a future date.","error")
            chosen=""
        else:
            schedule=db.execute("SELECT * FROM schedules WHERE doctor_id=? AND schedule_date=?",
                                (doctor_id,chosen)).fetchone()
            if schedule:
                taken={r["appointment_time"] for r in db.execute(
                    "SELECT appointment_time FROM appointments WHERE doctor_id=? AND appointment_date=? AND status!='Cancelled'",
                    (doctor_id,chosen)).fetchall()}
                slot_data=[{"time":t,"booked":t in taken} for t in slots_between(schedule["start_time"],schedule["end_time"])]
    if request.method=="POST":
        selected=request.form.get("appointment_time","")
        if not chosen or not schedule:
            flash("No schedule exists for this date.","error")
        elif selected not in slots_between(schedule["start_time"],schedule["end_time"]):
            flash("Select a valid slot.","error")
        else:
            try:
                db.execute("INSERT INTO appointments(patient_id,doctor_id,appointment_date,appointment_time) VALUES(?,?,?,?)",
                           (session["user_id"],doctor_id,chosen,selected))
                db.commit()
                db.close()
                flash("Appointment booked successfully!","success")
                return redirect(url_for("patient_appointments"))
            except sqlite3.IntegrityError:
                db.rollback()
                flash("That slot was just booked. Please choose another.","error")
    db.close()
    return render_template("patient/book_appointment.html",doctor=doctor,selected_date=chosen,slots=slot_data,today=date.today().isoformat())

@app.route("/patient/notify/<int:doctor_id>", methods=["POST"])
@require_role("patient")
def request_slot_notification(doctor_id):
    chosen_date=request.form.get("appointment_date", "").strip()
    chosen_time=request.form.get("appointment_time", "").strip()
    db=get_db()
    schedule=db.execute("SELECT * FROM schedules WHERE doctor_id=? AND schedule_date=?",(doctor_id,chosen_date)).fetchone()
    doctor=db.execute("SELECT id FROM doctors WHERE id=?",(doctor_id,)).fetchone()
    valid_slot=False
    if schedule and doctor:
        valid_slot=chosen_time in slots_between(schedule["start_time"],schedule["end_time"])
    if not valid_slot:
        db.close()
        flash("That appointment slot is not valid.","error")
        return redirect(url_for("book_appointment",doctor_id=doctor_id,appointment_date=chosen_date))
    occupied=db.execute("""SELECT 1 FROM appointments WHERE doctor_id=? AND appointment_date=?
        AND appointment_time=? AND status!='Cancelled'""",(doctor_id,chosen_date,chosen_time)).fetchone()
    if not occupied:
        db.close()
        flash("This slot is already available. Please select it and book it directly.","warning")
        return redirect(url_for("book_appointment",doctor_id=doctor_id,appointment_date=chosen_date))
    try:
        db.execute("""INSERT INTO slot_alert_requests(patient_id,doctor_id,appointment_date,appointment_time)
            VALUES(?,?,?,?)""",(session["user_id"],doctor_id,chosen_date,chosen_time))
        db.commit()
        flash("You will see a notification on your dashboard if this slot becomes available.","success")
    except sqlite3.IntegrityError:
        flash("You have already requested an alert for this slot.","warning")
    finally:
        db.close()
    return redirect(url_for("book_appointment",doctor_id=doctor_id,appointment_date=chosen_date))

@app.route("/patient/notifications/<int:notification_id>/read", methods=["POST"])
@require_role("patient")
def mark_notification_read(notification_id):
    db=get_db()
    db.execute("UPDATE notifications SET is_read=1 WHERE id=? AND patient_id=?",
               (notification_id,session["user_id"]))
    db.commit()
    db.close()
    return redirect(url_for("patient_dashboard"))

@app.route("/patient/appointments")
@require_role("patient")
def patient_appointments():
    db=get_db()
    rows=db.execute("""SELECT a.*,u.name doctor_name,d.specialization FROM appointments a
        JOIN doctors d ON d.id=a.doctor_id JOIN users u ON u.id=d.user_id
        WHERE a.patient_id=? ORDER BY a.appointment_date DESC,a.appointment_time DESC""",
        (session["user_id"],)).fetchall()
    db.close()
    return render_template("patient/appointments.html",appointments=rows)

@app.route("/patient/cancel/<int:appointment_id>",methods=["POST"])
@require_role("patient")
def cancel_appointment(appointment_id):
    db=get_db()
    row=db.execute("SELECT * FROM appointments WHERE id=? AND patient_id=?",
                   (appointment_id,session["user_id"])).fetchone()
    if not row:
        db.close()
        abort(404)
    if row["status"]!="Booked":
        flash("Only booked appointments can be cancelled.","error")
    else:
        db.execute("UPDATE appointments SET status='Cancelled' WHERE id=?",(appointment_id,))
        notify_waiting_patients(db,row["doctor_id"],row["appointment_date"],row["appointment_time"])
        db.commit()
        flash("Appointment cancelled.","success")
    db.close()
    return redirect(url_for("patient_appointments"))

@app.route("/doctor/dashboard")
@require_role("doctor")
def doctor_dashboard():
    db=get_db()
    doctor=db.execute("SELECT * FROM doctors WHERE user_id=?",(session["user_id"],)).fetchone()
    if not doctor:
        db.close()
        flash("Doctor profile not found. Contact the admin.","error")
        return redirect(url_for("logout"))
    rows=db.execute("""SELECT a.*,u.name patient_name FROM appointments a JOIN users u ON u.id=a.patient_id
        WHERE a.doctor_id=? ORDER BY a.appointment_date DESC,a.appointment_time DESC""",(doctor["id"],)).fetchall()
    db.close()
    return render_template("doctor/dashboard.html",doctor=doctor,appointments=rows)

@app.route("/doctor/schedule",methods=["GET","POST"])
@require_role("doctor")
def doctor_schedule():
    db=get_db()
    doctor=db.execute("SELECT * FROM doctors WHERE user_id=?",(session["user_id"],)).fetchone()
    if not doctor:
        db.close()
        abort(403)
    if request.method=="POST":
        day=request.form.get("schedule_date","")
        start=request.form.get("start_time","")
        end=request.form.get("end_time","")
        try:
            valid=date.fromisoformat(day)>=date.today() and datetime.strptime(start,"%H:%M")<datetime.strptime(end,"%H:%M")
        except ValueError:
            valid=False
        if not valid:
            flash("Enter a valid date and end time later than start time.","error")
        elif db.execute("SELECT id FROM appointments WHERE doctor_id=? AND appointment_date=? AND status!='Cancelled'",
                        (doctor["id"],day)).fetchone():
            flash("Cannot change a schedule while active appointments exist for that date.","error")
        else:
            db.execute("""INSERT INTO schedules(doctor_id,schedule_date,start_time,end_time) VALUES(?,?,?,?)
                ON CONFLICT(doctor_id,schedule_date) DO UPDATE SET start_time=excluded.start_time,end_time=excluded.end_time""",
                (doctor["id"],day,start,end))
            db.commit()
            db.close()
            flash("Schedule saved.","success")
            return redirect(url_for("doctor_schedule"))
    schedules=db.execute("SELECT * FROM schedules WHERE doctor_id=? ORDER BY schedule_date DESC",(doctor["id"],)).fetchall()
    db.close()
    return render_template("doctor/schedule.html",schedules=schedules,today=date.today().isoformat())

@app.route("/doctor/appointment/<int:appointment_id>/<action>",methods=["POST"])
@require_role("doctor")
def doctor_update_appointment(appointment_id,action):
    if action not in ("complete","cancel"): abort(400)
    doctor_db=get_db()
    doctor=doctor_db.execute("SELECT id FROM doctors WHERE user_id=?",(session["user_id"],)).fetchone()
    if not doctor:
        doctor_db.close()
        abort(403)
    appointment=doctor_db.execute("SELECT * FROM appointments WHERE id=? AND doctor_id=? AND status='Booked'",
                                  (appointment_id,doctor["id"])).fetchone()
    status="Completed" if action=="complete" else "Cancelled"
    cur=doctor_db.execute("UPDATE appointments SET status=? WHERE id=? AND doctor_id=? AND status='Booked'",
                          (status,appointment_id,doctor["id"]))
    if cur.rowcount and action=="cancel" and appointment:
        notify_waiting_patients(doctor_db,appointment["doctor_id"],appointment["appointment_date"],appointment["appointment_time"])
    doctor_db.commit()
    doctor_db.close()
    flash("Appointment updated." if cur.rowcount else "Appointment could not be updated.",
          "success" if cur.rowcount else "error")
    return redirect(url_for("doctor_dashboard"))

@app.route("/admin/dashboard")
@require_role("admin")
def admin_dashboard():
    db=get_db()
    stats={"patients":db.execute("SELECT COUNT(*) n FROM users WHERE role='patient'").fetchone()["n"],
           "doctors":db.execute("SELECT COUNT(*) n FROM doctors").fetchone()["n"],
           "appointments":db.execute("SELECT COUNT(*) n FROM appointments").fetchone()["n"]}
    rows=db.execute("""SELECT a.*,p.name patient_name,du.name doctor_name FROM appointments a
        JOIN users p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id
        JOIN users du ON du.id=d.user_id ORDER BY a.created_at DESC LIMIT 10""").fetchall()
    db.close()
    return render_template("admin/dashboard.html",stats=stats,appointments=rows)

@app.route("/admin/doctors")
@require_role("admin")
def admin_doctors():
    db=get_db()
    rows=db.execute("SELECT d.*,u.name doctor_name,u.email FROM doctors d JOIN users u ON u.id=d.user_id ORDER BY u.name").fetchall()
    db.close()
    return render_template("admin/doctors.html",doctors=rows)

@app.route("/admin/add-doctor",methods=["GET","POST"])
@require_role("admin")
def add_doctor():
    if request.method=="POST":
        name=request.form.get("name","").strip()
        email=request.form.get("email","").strip().lower()
        password=request.form.get("password","")
        specialization=request.form.get("specialization","").strip()
        qualification=request.form.get("qualification","").strip()
        try:
            experience=int(request.form.get("experience","0"))
            valid_exp=0<=experience<=70
        except ValueError:
            experience=0
            valid_exp=False
        if not all([name,email,password,specialization]) or len(password)<8 or not valid_exp:
            flash("Fill required fields. Password needs 8+ characters; experience must be 0–70.","error")
        else:
            db=get_db()
            try:
                cur=db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'doctor')",
                               (name,email,generate_password_hash(password)))
                db.execute("INSERT INTO doctors(user_id,specialization,qualification,experience) VALUES(?,?,?,?)",
                           (cur.lastrowid,specialization,qualification,experience))
                db.commit()
                flash("Doctor account created.","success")
                return redirect(url_for("admin_doctors"))
            except sqlite3.IntegrityError:
                db.rollback()
                flash("That email is already registered.","error")
            finally:
                db.close()
    return render_template("admin/add_doctor.html")

@app.route("/admin/patients")
@require_role("admin")
def admin_patients():
    db=get_db()
    rows=db.execute("SELECT id,name,email FROM users WHERE role='patient' ORDER BY name").fetchall()
    db.close()
    return render_template("admin/patients.html",patients=rows)

@app.route("/admin/appointments")
@require_role("admin")
def admin_appointments():
    db=get_db()
    rows=db.execute("""SELECT a.*,p.name patient_name,du.name doctor_name,d.specialization
        FROM appointments a JOIN users p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id
        JOIN users du ON du.id=d.user_id ORDER BY a.appointment_date DESC,a.appointment_time DESC""").fetchall()
    db.close()
    return render_template("admin/appointments.html",appointments=rows)

@app.route("/admin/delete-doctor/<int:doctor_id>",methods=["POST"])
@require_role("admin")
def delete_doctor(doctor_id):
    db=get_db()
    row=db.execute("SELECT user_id FROM doctors WHERE id=?",(doctor_id,)).fetchone()
    if not row:
        db.close()
        abort(404)
    db.execute("DELETE FROM users WHERE id=?",(row["user_id"],))
    db.commit()
    db.close()
    flash("Doctor and related records deleted.","success")
    return redirect(url_for("admin_doctors"))

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html",code=404,message="The page or record was not found."),404

@app.errorhandler(400)
def bad_request(_):
    return render_template("error.html",code=400,message="The request was invalid."),400

if __name__=="__main__":
    app.run(debug=True)
