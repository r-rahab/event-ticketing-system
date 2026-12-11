from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from urllib.parse import urlencode
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from .models import OrganizerProfile, Event, Booking, Ticket, MpesaPayment, ContactMessage
from .mpesa import MpesaError, initiate_stk_push, normalize_kenyan_phone, query_stk_push


def _parse_price(raw_value):
    try:
        value = Decimal((raw_value or '0').strip() or '0')
    except InvalidOperation:
        return None
    if not value.is_finite() or value < 0:
        return None
    return value


def _is_valid_email(email):
    try:
        validate_email(email)
        return True
    except ValidationError:
        return False


def home(request):
    host_error = None
    created_event = None
    host_form = {
        'title': '',
        'category': 'Community',
        'venue': '',
        'date': '',
        'capacity': '100',
        'ticket_price': '0',
        'description': '',
    }

    if request.method == 'POST' and request.POST.get('form_type') == 'host_event':
        if not request.user.is_authenticated:
            return redirect('/login/?next=/#host-event')

        title = request.POST.get('title', '').strip()
        category = request.POST.get('category', 'Community').strip()
        venue = request.POST.get('venue', '').strip()
        date_str = request.POST.get('date', '').strip()
        capacity_str = request.POST.get('capacity', '100').strip()
        price_str = request.POST.get('ticket_price', '0').strip()
        description = request.POST.get('description', '').strip()

        host_form = {
            'title': title,
            'category': category,
            'venue': venue,
            'date': date_str,
            'capacity': capacity_str,
            'ticket_price': price_str,
            'description': description,
        }

        try:
            capacity = int(capacity_str)
        except ValueError:
            capacity = 0

        ticket_price = _parse_price(price_str)

        parsed_date = None
        if date_str:
            try:
                naive_dt = datetime.fromisoformat(date_str)
                parsed_date = timezone.make_aware(naive_dt) if timezone.is_naive(naive_dt) else naive_dt
            except ValueError:
                parsed_date = None

        valid_categories = {choice[0] for choice in Event.CATEGORY_CHOICES}
        if category not in valid_categories:
            category = 'Community'

        if not title or not venue or not description or not parsed_date:
            host_error = "Please fill in the event title, category, venue, date/time, and description."
        elif parsed_date < timezone.now():
            host_error = "Event date and time must be in the future."
        elif capacity < 1:
            host_error = "Capacity must be at least 1 attendee."
        elif ticket_price is None:
            host_error = "Please enter a valid non-negative ticket price."
        else:
            created_event = Event.objects.create(
                organizer=request.user,
                title=title,
                category=category,
                description=description,
                venue=venue,
                date=parsed_date,
                capacity=capacity,
                ticket_price=ticket_price,
                is_published=True,
            )
            return redirect(f"/?hosted={created_event.id}#host-event")

    events = Event.objects.filter(date__gte=timezone.now()).select_related('organizer')

    q = request.GET.get('q', '').strip()
    venue = request.GET.get('venue', '').strip()
    category = request.GET.get('category', '').strip()
    sort = request.GET.get('sort', '').strip()
    ticket_email = request.GET.get('ticket_email', '').strip()
    ticket_ref = request.GET.get('ticket_ref', '').strip().upper()
    hosted_id = request.GET.get('hosted', '').strip()

    if hosted_id.isdigit():
        created_event = Event.objects.filter(id=int(hosted_id)).first()

    if category:
        events = events.filter(category__iexact=category)

    if q:
        events = events.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(category__icontains=q)
        )

    if venue:
        events = events.filter(venue__icontains=venue)

    if sort == 'low-price':
        events = events.order_by('ticket_price', 'date')
    elif sort == 'high-price':
        events = events.order_by('-ticket_price', 'date')
    else:
        events = events.order_by('date')

    user_bookings = []
    if ticket_email or ticket_ref:
        qs = Booking.objects.filter(status__in=['confirmed', 'reserved']).select_related('event').order_by('-created_at')
        if ticket_email:
            qs = qs.filter(attendee_email__iexact=ticket_email)
        if ticket_ref:
            qs = qs.filter(reference__iexact=ticket_ref)
        user_bookings = list(qs)

    context = {
        'events': events,
        'categories': Event.CATEGORY_CHOICES,
        'q': q,
        'venue': venue,
        'category': category,
        'sort': sort,
        'ticket_email': ticket_email,
        'ticket_ref': ticket_ref,
        'user_bookings': user_bookings,
        'host_error': host_error,
        'host_form': host_form,
        'created_event': created_event,
    }
    return render(request, 'home.html', context)


def event_detail(request, event_id):
    event = get_object_or_404(Event.objects.select_related('organizer'), id=event_id)
    error = None
    form_data = {
        'attendee_name': '',
        'attendee_email': '',
        'phone_number': '',
        'quantity': '1',
    }

    if request.method == 'POST':
        attendee_name = request.POST.get('attendee_name', '').strip()
        attendee_email = request.POST.get('attendee_email', '').strip()
        phone_raw = request.POST.get('phone_number', '').strip()
        quantity_str = request.POST.get('quantity', '1').strip()
        action = request.POST.get('action', 'reserve').strip()

        form_data = {
            'attendee_name': attendee_name,
            'attendee_email': attendee_email,
            'phone_number': phone_raw,
            'quantity': quantity_str,
        }

        try:
            quantity = int(quantity_str)
        except ValueError:
            quantity = 0

        is_mpesa_buy = (action == 'buy' and event.ticket_price > 0)
        normalized_phone = normalize_kenyan_phone(phone_raw) if phone_raw else None

        if event.is_past:
            error = "Booking is closed because this event has already passed."
        elif not attendee_name or not attendee_email:
            error = "Please enter both your name and email address."
        elif not _is_valid_email(attendee_email):
            error = "Please enter a valid email address."
        elif quantity < 1:
            error = "Please select at least 1 ticket."
        elif is_mpesa_buy and not normalized_phone:
            error = "Please enter a valid Kenyan M-Pesa phone number (e.g. 07XXXXXXXX or 01XXXXXXXX)."
        else:
            with transaction.atomic():
                locked_event = Event.objects.select_for_update().get(id=event.id)
                if quantity > locked_event.tickets_remaining:
                    error = f"Only {locked_event.tickets_remaining} ticket(s) remaining for this event."
                else:
                    if is_mpesa_buy:
                        booking = Booking.objects.create(
                            event=locked_event,
                            attendee_name=attendee_name,
                            attendee_email=attendee_email,
                            phone_number=normalized_phone,
                            quantity=quantity,
                            status='pending',
                        )
                    else:
                        booking_status = 'confirmed' if locked_event.ticket_price == 0 else 'reserved'
                        booking = Booking.objects.create(
                            event=locked_event,
                            attendee_name=attendee_name,
                            attendee_email=attendee_email,
                            phone_number=normalized_phone or '',
                            quantity=quantity,
                            status=booking_status,
                        )
                        return redirect('ticket_view', reference=booking.reference)

            if is_mpesa_buy and not error:
                try:
                    stk_resp = initiate_stk_push(
                        phone_number=normalized_phone,
                        amount=booking.total_amount,
                        account_reference=booking.reference,
                        transaction_desc='GatePass Tkt',
                    )
                    MpesaPayment.objects.create(
                        booking=booking,
                        phone_number=normalized_phone,
                        amount=booking.total_amount,
                        merchant_request_id=stk_resp.get('MerchantRequestID', ''),
                        checkout_request_id=stk_resp.get('CheckoutRequestID', ''),
                        result_desc=stk_resp.get('CustomerMessage', 'STK Push sent to phone.'),
                        status='pending',
                    )
                    return redirect('payment_status', reference=booking.reference)
                except MpesaError as exc:
                    booking.status = 'failed'
                    booking.save()
                    error = str(exc)

    return render(request, 'event_detail.html', {
        'event': event,
        'error': error,
        'form_data': form_data,
    })


def payment_status(request, reference):
    booking = get_object_or_404(Booking.objects.select_related('event'), reference=reference)
    payment = booking.mpesa_payments.first()

    if booking.status == 'confirmed':
        return redirect('ticket_view', reference=booking.reference)

    return render(request, 'payment_status.html', {
        'booking': booking,
        'event': booking.event,
        'payment': payment,
    })


def check_payment_status(request, reference):
    booking = get_object_or_404(Booking.objects.select_related('event'), reference=reference)
    payment = booking.mpesa_payments.first()

    if booking.status == 'confirmed':
        return JsonResponse({
            'status': 'success',
            'message': 'Payment confirmed.',
            'redirect_url': reverse('ticket_view', args=[booking.reference]),
        })

    if not payment:
        return JsonResponse({
            'status': 'failed',
            'message': 'No M-Pesa payment record found for this booking.',
        })

    if payment.status in ('cancelled', 'failed'):
        return JsonResponse({
            'status': payment.status,
            'message': payment.result_desc or 'Payment did not complete.',
        })

    try:
        result = query_stk_push(payment.checkout_request_id)
    except MpesaError as exc:
        return JsonResponse({
            'status': 'pending',
            'message': f'Checking payment status... ({exc})',
        })

    state = result['state']
    if state == 'success':
        with transaction.atomic():
            payment.status = 'success'
            payment.result_code = result['result_code']
            payment.result_desc = result['result_desc']
            payment.save()
            booking.status = 'confirmed'
            booking.save()
            booking.ensure_tickets()
        return JsonResponse({
            'status': 'success',
            'message': 'Payment confirmed! Opening your ticket...',
            'redirect_url': f"{reverse('ticket_view', args=[booking.reference])}?paid=1",
        })

    if state in ('cancelled', 'failed'):
        with transaction.atomic():
            payment.status = state
            payment.result_code = result['result_code']
            payment.result_desc = result['result_desc']
            payment.save()
            booking.status = 'cancelled' if state == 'cancelled' else 'failed'
            booking.save()
        return JsonResponse({
            'status': state,
            'message': result['result_desc'],
        })

    return JsonResponse({
        'status': 'pending',
        'message': result['result_desc'] or 'Waiting for M-Pesa PIN on your phone...',
    })


@csrf_exempt
def mpesa_callback(request):
    if request.method != 'POST':
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Callback endpoint active'})

    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Invalid JSON'}, status=400)

    stk_callback = payload.get('Body', {}).get('stkCallback', {})
    checkout_id = stk_callback.get('CheckoutRequestID')
    result_code = stk_callback.get('ResultCode')
    result_desc = stk_callback.get('ResultDesc', '')

    if not checkout_id:
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Ignored'})

    payment = MpesaPayment.objects.select_related('booking').filter(checkout_request_id=checkout_id).first()
    if not payment:
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})

    receipt = ''
    items = stk_callback.get('CallbackMetadata', {}).get('Item', [])
    for item in items:
        if item.get('Name') == 'MpesaReceiptNumber':
            receipt = str(item.get('Value', ''))

    with transaction.atomic():
        payment.result_code = result_code
        payment.result_desc = result_desc
        if receipt:
            payment.mpesa_receipt_number = receipt

        if str(result_code) == '0':
            payment.status = 'success'
            payment.save()
            payment.booking.status = 'confirmed'
            payment.booking.save()
            payment.booking.ensure_tickets()
        elif str(result_code) == '1032':
            payment.status = 'cancelled'
            payment.save()
            payment.booking.status = 'cancelled'
            payment.booking.save()
        else:
            payment.status = 'failed'
            payment.save()
            payment.booking.status = 'failed'
            payment.booking.save()

    return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})


def ticket_view(request, reference):
    booking = get_object_or_404(Booking.objects.select_related('event'), reference=reference)

    if booking.status in ('pending', 'cancelled', 'failed'):
        return redirect('payment_status', reference=booking.reference)

    booking.ensure_tickets()
    tickets = list(booking.tickets.all())
    paid_payment = booking.mpesa_payments.filter(status='success').first()

    return render(request, 'ticket.html', {
        'booking': booking,
        'event': booking.event,
        'tickets': tickets,
        'paid_payment': paid_payment,
    })


def contact(request):
    sent = request.GET.get('sent') == '1'
    error = None
    form_data = {
        'name': '',
        'email': '',
        'subject': '',
        'message': '',
    }

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        subject = request.POST.get('subject', '').strip()
        message_body = request.POST.get('message', '').strip()

        form_data = {
            'name': name,
            'email': email,
            'subject': subject,
            'message': message_body,
        }

        if not name or not email or not subject or not message_body:
            error = "Please fill in all fields."
        elif not _is_valid_email(email):
            error = "Please enter a valid email address."
        else:
            ContactMessage.objects.create(
                name=name,
                email=email,
                subject=subject,
                message=message_body,
            )
            return redirect('/contact/?sent=1')

    return render(request, 'contact.html', {
        'sent': sent,
        'error': error,
        'form_data': form_data,
    })


@login_required(login_url='login')
def my_events(request):
    if request.user.is_staff:
        events = list(Event.objects.select_related('organizer').order_by('-created_at'))
    else:
        events = list(Event.objects.filter(organizer=request.user).select_related('organizer').order_by('-created_at'))

    total_events = len(events)
    total_booked = sum(e.tickets_booked for e in events)
    total_revenue = sum(e.tickets_booked * e.ticket_price for e in events)

    profile = OrganizerProfile.objects.filter(user=request.user).first()
    return render(request, 'my_events.html', {
        'events': events,
        'profile': profile,
        'total_events': total_events,
        'total_booked': total_booked,
        'total_revenue': total_revenue,
    })


@login_required(login_url='login')
def edit_event(request, event_id):
    if request.user.is_staff:
        event = get_object_or_404(Event, id=event_id)
    else:
        event = get_object_or_404(Event, id=event_id, organizer=request.user)

    error = None
    local_date = timezone.localtime(event.date).strftime('%Y-%m-%dT%H:%M')
    form_data = {
        'title': event.title,
        'category': event.category,
        'venue': event.venue,
        'date': local_date,
        'capacity': str(event.capacity),
        'ticket_price': str(event.ticket_price),
        'description': event.description,
    }

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        category = request.POST.get('category', event.category).strip()
        venue = request.POST.get('venue', '').strip()
        date_str = request.POST.get('date', '').strip()
        capacity_str = request.POST.get('capacity', str(event.capacity)).strip()
        price_str = request.POST.get('ticket_price', str(event.ticket_price)).strip()
        description = request.POST.get('description', '').strip()

        form_data = {
            'title': title,
            'category': category,
            'venue': venue,
            'date': date_str,
            'capacity': capacity_str,
            'ticket_price': price_str,
            'description': description,
        }

        try:
            capacity = int(capacity_str)
        except ValueError:
            capacity = 0

        ticket_price = _parse_price(price_str)

        parsed_date = None
        if date_str:
            try:
                naive_dt = datetime.fromisoformat(date_str)
                parsed_date = timezone.make_aware(naive_dt) if timezone.is_naive(naive_dt) else naive_dt
            except ValueError:
                parsed_date = None

        valid_categories = {choice[0] for choice in Event.CATEGORY_CHOICES}
        if category not in valid_categories:
            category = event.category

        if not title or not venue or not description or not parsed_date:
            error = "Please fill in all required fields."
        elif capacity < 1:
            error = "Capacity must be at least 1."
        elif capacity < event.tickets_booked:
            error = f"Capacity cannot be lower than the {event.tickets_booked} ticket(s) already booked."
        elif ticket_price is None:
            error = "Please enter a valid non-negative ticket price."
        else:
            event.title = title
            event.category = category
            event.venue = venue
            event.date = parsed_date
            event.capacity = capacity
            event.ticket_price = ticket_price
            event.description = description
            event.save()
            messages.success(request, f'Updated "{event.title}".')
            return redirect('my_events')

    return render(request, 'edit_event.html', {
        'event': event,
        'categories': Event.CATEGORY_CHOICES,
        'form_data': form_data,
        'error': error,
    })


@login_required(login_url='login')
@require_POST
def delete_event(request, event_id):
    if request.user.is_staff:
        event = get_object_or_404(Event, id=event_id)
    else:
        event = get_object_or_404(Event, id=event_id, organizer=request.user)

    title = event.title
    event.delete()
    messages.success(request, f'Deleted "{title}".')
    return redirect('my_events')


@login_required(login_url='login')
def event_attendees(request, event_id):
    if request.user.is_staff:
        event = get_object_or_404(Event, id=event_id)
    else:
        event = get_object_or_404(Event, id=event_id, organizer=request.user)

    if request.method == 'POST':
        ticket_id = request.POST.get('ticket_id', '').strip()
        search_q = request.POST.get('q', '').strip()
        if ticket_id.isdigit():
            ticket = get_object_or_404(Ticket, id=int(ticket_id), booking__event=event)
            ticket.is_checked_in = not ticket.is_checked_in
            ticket.checked_in_at = timezone.now() if ticket.is_checked_in else None
            ticket.save()
        if search_q:
            return redirect(f"/my-events/{event.id}/attendees/?{urlencode({'q': search_q})}")
        return redirect('event_attendees', event_id=event.id)

    search = request.GET.get('q', '').strip()
    tickets = Ticket.objects.filter(booking__event=event).select_related('booking')
    if search:
        tickets = tickets.filter(
            Q(ticket_number__icontains=search)
            | Q(booking__attendee_name__icontains=search)
            | Q(booking__attendee_email__icontains=search)
        )

    checked_in_count = Ticket.objects.filter(booking__event=event, is_checked_in=True).count()
    total_tickets = Ticket.objects.filter(booking__event=event).count()

    return render(request, 'event_attendees.html', {
        'event': event,
        'tickets': tickets,
        'search': search,
        'checked_in_count': checked_in_count,
        'total_tickets': total_tickets,
    })


def organizer_login(request):
    if request.user.is_authenticated:
        return redirect('my_events')

    error = None
    username = ''
    next_url = request.GET.get('next', '/my-events/')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        next_url = request.POST.get('next', '/my-events/') or '/my-events/'

        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                next_url = '/my-events/'
            messages.success(request, f'Welcome back, {user.username}.')
            return redirect(next_url)
        else:
            error = "Invalid username or password. Please try again."

    return render(request, 'login.html', {
        'error': error,
        'username': username,
        'next': next_url,
    })


def organizer_signup(request):
    if request.user.is_authenticated:
        return redirect('my_events')

    error = None
    username = ''
    email = ''
    organization_name = ''
    phone = ''

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        organization_name = request.POST.get('organization_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if not username or not email or not password:
            error = "Please fill in all required fields."
        elif not _is_valid_email(email):
            error = "Please enter a valid email address."
        elif User.objects.filter(username__iexact=username).exists():
            error = "That username is already taken."
        elif User.objects.filter(email__iexact=email).exists():
            error = "An account with that email already exists."
        elif len(password) < 6:
            error = "Password must be at least 6 characters long."
        elif password != confirm_password:
            error = "Passwords do not match."
        else:
            user = User.objects.create_user(username=username, email=email, password=password)
            OrganizerProfile.objects.create(
                user=user,
                organization_name=organization_name,
                phone=phone,
            )
            login(request, user)
            messages.success(request, f'Account created. Welcome, {user.username}.')
            return redirect('my_events')

    return render(request, 'signup.html', {
        'error': error,
        'username': username,
        'email': email,
        'organization_name': organization_name,
        'phone': phone,
    })


@require_POST
def organizer_logout(request):
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect('/')
