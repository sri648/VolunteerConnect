# VolunteerConnect - Live Shift Planner (Django)
## Run (clean environment)
    python -m venv venv
    venv\Scripts\activate
    pip install -r requirements.txt
    copy .env.example .env
    python manage.py makemigrations roster
    python manage.py migrate
    python manage.py seed
    python manage.py runserver
    python manage.py test
Demo logins (password demo12345): asha, ben, chitra (volunteers), newbie (unapproved), olivia (organizer), zara (zone lead, Gate), admin.
## Two-browser demo
Open http://127.0.0.1:8000 as asha in one browser and as olivia in a private window. Sign up, change capacity, post an announcement. Both pages refresh within 3 seconds. Stop the server to see the Disconnected banner.
## Design notes
- Business rules are in roster/services.py. Views only map errors to HTTP codes (403, 409, 400).
- Database constraints: shift end must be after start; one confirmed signup per volunteer per shift.
- Concurrency: transaction.atomic plus select_for_update. SQLite serialises writes but does not row-lock; PostgreSQL gives true row locks.
- Live updates: polling every 3 seconds. The banner shows the last successful update and turns red when a poll fails.
- Capacity cut rule: latest confirmed signups move to waitlisted, history is kept, audit rows and an announcement are written.
- Permissions: Volunteer (own signups), Organizer (shifts, capacity, announcements, audit log), Zone Lead (approve volunteers in own zone), Admin (all).
- - AI assistance was used and is disclosed in the report.
