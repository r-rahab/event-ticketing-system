import uuid
from django.db import models
from django.db.models import Sum


class Event(models.Model):
    CATEGORY_CHOICES = [
        ('Music', 'Concerts & Music'),
        ('Tech', 'Tech & Innovation'),
        ('Business', 'Business & Networking'),
        ('Sports', 'Sports & Fitness'),
        ('Arts', 'Arts & Culture'),
        ('Community', 'Community & Charity'),
    ]

    title = models.CharField(max_length=200)
    category = models.CharField(
        max_length=50,
        choices=CATEGORY_CHOICES,
        default='Community',
    )
    description = models.TextField()
    venue = models.CharField(max_length=200)
    date = models.DateTimeField()
    capacity = models.PositiveIntegerField()
    ticket_price = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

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
    reference = models.CharField(max_length=12, unique=True, editable=False)
    attendee_name = models.CharField(max_length=150)
    attendee_email = models.EmailField()
    quantity = models.PositiveIntegerField(default=1)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = f"EH-{uuid.uuid4().hex[:6].upper()}"
        self.total_amount = self.event.ticket_price * self.quantity
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} - {self.attendee_name} ({self.event.title})"

    is_published = models.BooleanField(default=False)