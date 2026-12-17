# MEDIMEET — Smart Doctor Appointment System

## Run on Windows (VS Code)
1. Extract the ZIP and open the `MEDIMEET` folder in VS Code.
2. Open **Terminal → New Terminal**.
3. Run these commands one by one:

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

If `python` is not recognised, try `py` instead of `python`.

4. Open http://127.0.0.1:5000 in your browser.

## Admin demo account
Email: `admin@medimeet.com`
Password: `Admin@123`

Log in as admin and add a doctor. Then register a patient account. Log in with the doctor account to create a schedule, then log in as a patient to book a slot.

## Included
- Patient registration/login, doctor search, doctor profiles
- Doctor schedule management and automatic 30-minute slots
- Appointment booking, cancellation and status management
- Admin management of doctors, patients and appointments
- Password hashing and SQLite database created automatically
- Database-level prevention of duplicate active doctor/time slots

This is a student demonstration project, not a production medical system. Change the Flask secret key and demo admin password before any real deployment.


## Preferred-slot notifications (added)
- On the patient booking page, a patient can click **Notify me** under a booked slot.
- The request is saved in the `slot_alert_requests` table.
- When that appointment is cancelled by the patient or doctor, MEDIMEET creates an in-app notification for patients waiting for that exact doctor/date/time.
- Notifications appear on the patient's dashboard and can be marked as read.
- This is an in-app notification, not an email/SMS or instant push alert. The patient sees it when they open or refresh the dashboard.
- The patient must still book the slot manually, and availability is checked again during booking.

### How to apply
1. Keep a backup copy of your current MEDIMEET folder.
2. Extract this updated ZIP to a separate folder first.
3. Copy the updated `app.py`, `database.py`, `templates/patient/book_appointment.html`, `templates/patient/dashboard.html`, and `static/css/style.css` into your existing project, replacing those files.
4. Keep your existing `medimeet.db`; when the app starts, `init_db()` creates the new notification tables automatically.
5. Run `Run_MEDIMEET.bat`, log in as a patient, open a doctor's booking page, choose a date, and click **Notify me** under a booked slot.
6. Cancel that appointment using the patient or doctor account, then log in as the patient who requested the alert and refresh the dashboard.

For an actual reschedule workflow, the current app uses cancellation followed by a new booking; cancellation triggers the slot alert.
