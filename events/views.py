from datetime import datetime
from decimal import Decimal, InvalidOperation
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Q
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from .models import OrganizerProfile, Event, Booking, Ticket, ContactMessage


def home(request):
    host_error = None
    created_event = None

    if request.method == 'POST' and request.POST.get('form_type') == 'host_event':
        if not request.user.is_authenticated:
            return redirect('/login/?next=/#host-event')

        title = request.POST.get('title', '').strip()
        category = request.POST.get('category', 'Community').strip()
        venue = request.POST.get('venue', '').strip()
        date_str = request.POST.get('date', '').strip()
        description = request.POST.get('description', '').strip()

        try:
            capacity = int(request.POST.get('capacity', '0'))
        except ValueError:
            capacity = 0

        try:
            ticket_price = Decimal(request.POST.get('ticket_price', '0').strip() or '0')
        except InvalidOperation:
            ticket_price = Decimal('-1')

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
        elif capacity < 1:
            host_error = "Capacity must be at least 1 attendee."
        elif ticket_price < 0:
            host_error = "Ticket price cannot be negative."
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
            )
            return redirect(f"/?hosted={created_event.id}#host-event")

    events = Event.objects.all()

    q = request.GET.get('q', '').strip()
    venue = request.GET.get('venue', '').strip()
    category = request.GET.get('category', '').strip()
    sort = request.GET.get('sort', '').strip()
    ticket_email = request.GET.get('ticket_email', '').strip()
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
    if ticket_email:
        user_bookings = (
            Booking.objects.filter(attendee_email__iexact=ticket_email)
            .select_related('event')
            .order_by('-created_at')
        )

    context = {
        'events': events,
        'categories': Event.CATEGORY_CHOICES,
        'q': q,
        'venue': venue,
        'category': category,
        'sort': sort,
        'ticket_email': ticket_email,
        'user_bookings': user_bookings,
        'host_error': host_error,
        'created_event': created_event,
    }
    return render(request, 'home.html', context)


def event_detail(request, event_id):
    event = get_object_or_404(Event, id=event_id)
    error = None
    booking = None

    if request.method == 'POST':
        attendee_name = request.POST.get('attendee_name', '').strip()
        attendee_email = request.POST.get('attendee_email', '').strip()
        action = request.POST.get('action', 'reserve').strip()
        mode = 'buy' if action == 'buy' else 'reserve'

        try:
            quantity = int(request.POST.get('quantity', '1'))
        except ValueError:
            quantity = 0

        if not attendee_name or not attendee_email:
            error = "Please enter both your name and email address."
        elif quantity < 1:
            error = "Please select at least 1 ticket."
        elif quantity > event.tickets_remaining:
            error = f"Only {event.tickets_remaining} ticket(s) remaining for this event."
        else:
            booking = Booking.objects.create(
                event=event,
                attendee_name=attendee_name,
                attendee_email=attendee_email,
                quantity=quantity,
            )
            return redirect(f"/ticket/{booking.reference}/?mode={mode}")

    booked_ref = request.GET.get('booked', '').strip()
    mode = request.GET.get('mode', 'reserve').strip()
    if booked_ref:
        booking = Booking.objects.filter(event=event, reference=booked_ref).first()

    return render(request, 'event_detail.html', {
        'event': event,
        'error': error,
        'booking': booking,
        'mode': mode,
    })


def ticket_view(request, reference):
    booking = get_object_or_404(Booking.objects.select_related('event'), reference=reference)
    mode = request.GET.get('mode', 'confirmed').strip()

    tickets = list(booking.tickets.all())
    if not tickets:
        for i in range(1, booking.quantity + 1):
            tickets.append(
                Ticket.objects.create(
                    booking=booking,
                    ticket_number=f"{booking.reference}-{i:02d}",
                )
            )

    return render(request, 'ticket.html', {
        'booking': booking,
        'event': booking.event,
        'tickets': tickets,
        'mode': mode,
    })


def contact(request):
    sent = False
    error = None

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        subject = request.POST.get('subject', '').strip()
        message = request.POST.get('message', '').strip()

        if not name or not email or not subject or not message:
            error = "Please fill in all fields."
        else:
            ContactMessage.objects.create(
                name=name,
                email=email,
                subject=subject,
                message=message,
            )
            sent = True

    return render(request, 'contact.html', {
        'sent': sent,
        'error': error,
    })


@login_required(login_url='login')
def my_events(request):
    if request.user.is_staff:
        events = Event.objects.all().order_by('-created_at')
    else:
        events = Event.objects.filter(organizer=request.user).order_by('-created_at')

    profile = OrganizerProfile.objects.filter(user=request.user).first()
    return render(request, 'my_events.html', {
        'events': events,
        'profile': profile,
    })


@login_required(login_url='login')
def edit_event(request, event_id):
    if request.user.is_staff:
        event = get_object_or_404(Event, id=event_id)
    else:
        event = get_object_or_404(Event, id=event_id, organizer=request.user)

    error = None

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        category = request.POST.get('category', event.category).strip()
        venue = request.POST.get('venue', '').strip()
        date_str = request.POST.get('date', '').strip()
        description = request.POST.get('description', '').strip()

        try:
            capacity = int(request.POST.get('capacity', str(event.capacity)))
        except ValueError:
            capacity = 0

        try:
            ticket_price = Decimal(request.POST.get('ticket_price', str(event.ticket_price)).strip() or '0')
        except InvalidOperation:
            ticket_price = Decimal('-1')

        parsed_date = None
        if date_str:
            try:
                naive_dt = datetime.fromisoformat(date_str)
                parsed_date = timezone.make_aware(naive_dt) if timezone.is_naive(naive_dt) else naive_dt
            except ValueError:
                parsed_date = None

        if not title or not venue or not description or not parsed_date:
            error = "Please fill in all required fields."
        elif capacity < 1:
            error = "Capacity must be at least 1."
        elif ticket_price < 0:
            error = "Ticket price cannot be negative."
        else:
            event.title = title
            event.category = category
            event.venue = venue
            event.date = parsed_date
            event.capacity = capacity
            event.ticket_price = ticket_price
            event.description = description
            event.save()
            return redirect('my_events')

    local_date = timezone.localtime(event.date).strftime('%Y-%m-%dT%H:%M')
    return render(request, 'edit_event.html', {
        'event': event,
        'categories': Event.CATEGORY_CHOICES,
        'local_date': local_date,
        'error': error,
    })


@login_required(login_url='login')
def delete_event(request, event_id):
    if request.user.is_staff:
        event = get_object_or_404(Event, id=event_id)
    else:
        event = get_object_or_404(Event, id=event_id, organizer=request.user)

    if request.method == 'POST':
        event.delete()
    return redirect('my_events')


@login_required(login_url='login')
def event_attendees(request, event_id):
    if request.user.is_staff:
        event = get_object_or_404(Event, id=event_id)
    else:
        event = get_object_or_404(Event, id=event_id, organizer=request.user)

    if request.method == 'POST':
        ticket_id = request.POST.get('ticket_id')
        ticket = get_object_or_404(Ticket, id=ticket_id, booking__event=event)
        ticket.is_checked_in = not ticket.is_checked_in
        ticket.checked_in_at = timezone.now() if ticket.is_checked_in else None
        ticket.save()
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
    next_url = request.GET.get('next', '/my-events/')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        next_url = request.POST.get('next', '/my-events/') or '/my-events/'

        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect(next_url)
        else:
            error = "Invalid username or password. Please try again."

    return render(request, 'login.html', {
        'error': error,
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
        elif User.objects.filter(username=username).exists():
            error = "That username is already taken."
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
            return redirect('my_events')

    return render(request, 'signup.html', {
        'error': error,
        'username': username,
        'email': email,
        'organization_name': organization_name,
        'phone': phone,
    })


def organizer_logout(request):
    if request.method == 'POST':
        logout(request)
    return redirect('/')
