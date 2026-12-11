from django.contrib import admin
from django.urls import path
from events import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    path('event/<int:event_id>/', views.event_detail, name='event_detail'),
    path('payment/<str:reference>/', views.payment_status, name='payment_status'),
    path('payment/<str:reference>/check/', views.check_payment_status, name='check_payment_status'),
    path('mpesa/callback/', views.mpesa_callback, name='mpesa_callback'),
    path('ticket/<str:reference>/', views.ticket_view, name='ticket_view'),
    path('contact/', views.contact, name='contact'),
    path('my-events/', views.my_events, name='my_events'),
    path('my-events/<int:event_id>/edit/', views.edit_event, name='edit_event'),
    path('my-events/<int:event_id>/delete/', views.delete_event, name='delete_event'),
    path('my-events/<int:event_id>/attendees/', views.event_attendees, name='event_attendees'),
    path('login/', views.organizer_login, name='login'),
    path('signup/', views.organizer_signup, name='signup'),
    path('logout/', views.organizer_logout, name='logout'),
]
