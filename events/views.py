from datetime import datetime
from decimal import Decimal, InvalidOperation
from django.db.models import Q
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from .models import Event, Booking


def home(request):
    host_error = None
    created_event = None

    if request.method == 'POST' and request.POST.get('form_type') == 'host_event':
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
            return redirect(f"/event/{event.id}/?booked={booking.reference}&mode={mode}")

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