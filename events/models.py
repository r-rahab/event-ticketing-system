from decimal import Decimal
import uuid
from django.contrib.auth.models import User
from django.db import models, transaction
from django.db.models import Sum
from django.utils import timezone


class OrganizerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='organizer_profile')
    organization_name = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.organization_name or self.user.username


class Event(models.Model):
    CATEGORY_CHOICES = [
        ('Music', 'Concerts & Music'),
        ('Tech', 'Tech & Innovation'),
        ('Business', 'Business & Networking'),
        ('Sports', 'Sports & Fitness'),
        ('Arts', 'Arts & Culture'),
        ('Community', 'Community & Charity'),
    ]

    organizer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='organized_events',
    )
    title = models.CharField(max_length=200)
    category = models.CharField(
        max_length=30,
        choices=CATEGORY_CHOICES,
        default='Community',
    )
    description = models.TextField()
    venue = models.CharField(max_length=255)
    date = models.DateTimeField()
    capacity = models.PositiveIntegerField(default=100)
    ticket_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date']

    def __str__(self):
        return self.title

    @property
    def is_past(self):
        return self.date < timezone.now()

    @property
    def organizer_display(self):
        if not self.organizer:
            return ''
        profile = getattr(self.organizer, 'organizer_profile', None)
        if profile and profile.organization_name:
            return profile.organization_name
        return self.organizer.username

    @property
    def tickets_booked(self):
        total = self.bookings.filter(status__in=['confirmed', 'reserved']).aggregate(total=Sum('quantity'))['total']
        return total or 0

    @property
    def tickets_remaining(self):
        return max(self.capacity - self.tickets_booked, 0)


class Booking(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending Payment'),
        ('confirmed', 'Confirmed'),
        ('reserved', 'Reserved'),
        ('cancelled', 'Cancelled'),
        ('failed', 'Payment Failed'),
    ]

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='bookings')
    reference = models.CharField(max_length=20, unique=True, editable=False)
    attendee_name = models.CharField(max_length=150)
    attendee_email = models.EmailField()
    phone_number = models.CharField(max_length=20, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='confirmed')
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def ensure_tickets(self):
        if not self.tickets.exists():
            for _ in range(self.quantity):
                while True:
                    code = f"GP-{uuid.uuid4().hex[:8].upper()}"
                    if not Ticket.objects.filter(ticket_number=code).exists():
                        break
                Ticket.objects.create(
                    booking=self,
                    ticket_number=code,
                )

    def save(self, *args, **kwargs):
        if not self.reference:
            while True:
                ref = f"TKT-{uuid.uuid4().hex[:8].upper()}"
                if not Booking.objects.filter(reference=ref).exists():
                    self.reference = ref
                    break
        self.total_amount = self.event.ticket_price * self.quantity
        with transaction.atomic():
            super().save(*args, **kwargs)
            if self.status in ('confirmed', 'reserved'):
                self.ensure_tickets()

    def __str__(self):
        return f"{self.reference} - {self.attendee_name} ({self.event.title})"


class Ticket(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name='tickets')
    ticket_number = models.CharField(max_length=25, unique=True)
    is_checked_in = models.BooleanField(default=False)
    checked_in_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['ticket_number']

    def __str__(self):
        return f"{self.ticket_number} ({'Checked In' if self.is_checked_in else 'Valid'})"


class MpesaPayment(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('success', 'Paid'),
        ('cancelled', 'Cancelled'),
        ('failed', 'Failed'),
    ]

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name='mpesa_payments')
    phone_number = models.CharField(max_length=15)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    merchant_request_id = models.CharField(max_length=100, blank=True)
    checkout_request_id = models.CharField(max_length=100, unique=True)
    mpesa_receipt_number = models.CharField(max_length=50, blank=True)
    result_code = models.IntegerField(null=True, blank=True)
    result_desc = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.booking.reference} - {self.phone_number} ({self.status})"


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=200)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.subject} - {self.name}"
