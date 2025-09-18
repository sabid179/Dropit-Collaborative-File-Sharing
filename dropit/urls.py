from django.urls import path, include

urlpatterns = [
    path('', include('core.urls')),
    path('boxes/', include('boxes.urls')),
    path('users/', include('users.urls')),
]
