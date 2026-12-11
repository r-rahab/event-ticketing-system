# GatePass

A Django event organizer and ticketing web application with Safaricom M-Pesa Daraja STK Push integration.

## Features
- **Public Event Discovery**: Browse upcoming events, search by title or venue, sort by price, and filter by category.
- **M-Pesa STK Push Checkout**: Pay for paid events via Safaricom M-Pesa Daraja (prompts phone for PIN, automatically detects confirmation, cancellation, timeout, or failure) or reserve/claim free tickets without creating an account.
- **Printable E-Tickets**: Generates unique ticket numbers (`TKT-XXXXXX-01`) for every paid or reserved ticket.
- **Organizer Accounts & Dashboard**: Sign up / log in as an organizer, post events, edit or delete your events, view sales stats, and check attendees in at the gate.
- **Contact & Admin**: Contact form saved to the database plus full Django Admin support (`OrganizerProfile`, `Event`, `Booking`, `Ticket`, `MpesaPayment`, `ContactMessage`).

## Local Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

## M-Pesa Daraja Setup
1. Copy `.env.example` to `.env`.
2. Paste your `MPESA_CONSUMER_KEY` and `MPESA_CONSUMER_SECRET` from [Safaricom Daraja](https://developer.safaricom.co.ke/).
3. For Sandbox testing, keep `MPESA_ENV=sandbox`, `MPESA_SHORTCODE=174379`, and the default sandbox `MPESA_PASSKEY`.
4. GatePass uses Daraja's STK Push Query API to detect PIN confirmation or cancellation even on localhost, and also exposes `/mpesa/callback/` when hosted on HTTPS.
