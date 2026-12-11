from decimal import Decimal
import uuid
from django.contrib.auth.models import User
from django.db import models
from django.db.models import Sum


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
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date']

    def __str__(self):
        return self.title

    @property
    def tickets_booked(self):
        total = self.bookings.aggregate(total=Sum('quantity'))['total']
        return total or 0

    @property
    def tickets_remaining(self):
        return max(self.capacity - self.tickets_booked, 0)


class Booking(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='bookings')
    reference = models.CharField(max_length=20, unique=True, editable=False)
    attendee_name = models.CharField(max_length=150)
    attendee_email = models.EmailField()
    quantity = models.PositiveIntegerField(default=1)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        if not self.reference:
            self.reference = f"TKT-{uuid.uuid4().hex[:6].upper()}"
        self.total_amount = self.event.ticket_price * self.quantity
        super().save(*args, **kwargs)
        if is_new:
            for i in range(1, self.quantity + 1):
                Ticket.objects.create(
                    booking=self,
                    ticket_number=f"{self.reference}-{i:02d}",
                )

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



class Ticket(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name='tickets')
    ticket_number = models.CharField(max_length=25, unique=True)
    is_checked_in = models.BooleanField(default=False)
    checked_in_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['ticket_number']

    def __str__(self):
        return f"{self.ticket_number} ({'Checked In' if self.is_checked_in else 'Valid'})"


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