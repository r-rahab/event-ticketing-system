from django.contrib import admin
from .models import Event, Booking


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'venue', 'date', 'ticket_price', 'capacity', 'tickets_booked', 'tickets_remaining')
    list_filter = ('category', 'date')
    search_fields = ('title', 'venue', 'description')
    ordering = ('date',)


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ('reference', 'event', 'attendee_name', 'attendee_email', 'quantity', 'total_amount', 'created_at')
    list_filter = ('event', 'created_at')
    search_fields = ('reference', 'attendee_name', 'attendee_email', 'event__title')
    readonly_fields = ('reference', 'total_amount', 'created_at')