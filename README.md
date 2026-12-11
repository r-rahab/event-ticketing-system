# Event Organizer & Ticketing System

A Django web application for discovering local events, booking e-tickets without creating an account, and allowing event organizers to post events, manage listings, and check attendees in at the entrance.

## Features
- **Public Event Discovery**: Browse upcoming events, search by title or venue, sort by price, and filter by category.
- **Guest Ticket Booking**: Book or reserve tickets with name and email (no account needed) and receive a printable e-ticket with unique ticket numbers (`TKT-XXXXXX-01`).
- **My Tickets Lookup**: Retrieve and print booked tickets using your booking email (and optional booking reference).
- **Organizer Accounts & Dashboard**: Sign up / log in as an organizer, post events, edit or delete your events, view sales stats, and check attendees in at the gate.
- **Contact & Admin**: Contact form saved to the database plus full Django Admin support for all models (`OrganizerProfile`, `Event`, `Booking`, `Ticket`, `ContactMessage`).

## Local Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```
