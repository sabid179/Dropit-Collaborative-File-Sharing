from django.urls import path
from . import views

urlpatterns = [
    path('account-deleted/', views.AccountDeletedView.as_view(), name='account-deleted'),
    path('change-password/', views.ChangePasswordView.as_view(), name='change-password'),
    path('create-new-account/', views.CreateNewAccountView.as_view(), name='create-new-account'),
    path('delete-account/', views.DeleteAccountView.as_view(), name='delete-account'),
    path('edit-username/', views.EditUsernameView.as_view(), name='edit-username'),
    path('profile/', views.ProfileView.as_view(), name='profile'),
    path('sign-in/', views.SignInView.as_view(), name='sign-in'),
    path('logout/', views.LogoutView.as_view(), name='logout'),
]
