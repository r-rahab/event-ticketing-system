from django.contrib import admin
from .models import OrganizerProfile, Event, Booking, Ticket, ContactMessage


@admin.register(OrganizerProfile)
class OrganizerProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'organization_name', 'phone', 'created_at')
    search_fields = ('user__username', 'organization_name', 'phone')


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'organizer', 'category', 'venue', 'date', 'ticket_price', 'capacity', 'tickets_booked', 'tickets_remaining', 'is_published')
    list_filter = ('category', 'is_published', 'date', 'organizer')
    search_fields = ('title', 'venue', 'description')
    ordering = ('date',)


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ('reference', 'event', 'attendee_name', 'attendee_email', 'quantity', 'status', 'total_amount', 'created_at')
    list_filter = ('status', 'event', 'created_at')
    search_fields = ('reference', 'attendee_name', 'attendee_email', 'event__title')
    readonly_fields = ('reference', 'total_amount', 'created_at')


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ('ticket_number', 'booking', 'is_checked_in', 'checked_in_at')
    list_filter = ('is_checked_in', 'booking__event')
    search_fields = ('ticket_number', 'booking__attendee_name', 'booking__attendee_email')


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ('subject', 'name', 'email', 'created_at')
    search_fields = ('name', 'email', 'subject', 'message')
    readonly_fields = ('created_at',)
