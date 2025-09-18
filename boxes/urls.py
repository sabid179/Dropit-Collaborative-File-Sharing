from django.urls import path
from django.shortcuts import redirect
from . import views

urlpatterns = [
    path('box/<int:pk>/', views.BoxView.as_view(), name='box'),
    path('confirm-deletion/', views.ConfirmDeletionView.as_view(), name='confirm-deletion'),
    path('create-box/', views.CreateBoxView.as_view(), name='create-box'),
    path('deletion-done/', views.DeletionDoneView.as_view(), name='deletion-done'),
    path('edit-box/<int:pk>/', views.EditBoxView.as_view(), name='edit-box'),
    path('manage-access/<int:pk>/', views.ManageAccessView.as_view(), name='manage-access'),
    path('upload-file/<int:pk>/', views.UploadFileView.as_view(), name='upload-file'),
    path('download-box/<int:pk>/', views.DownloadBoxView.as_view(), name='download-box'),
    path('download-file/<int:file_id>/', views.DownloadFileView.as_view(), name='download-file'),
    path('delete-file/<int:file_id>/', views.DeleteFileView.as_view(), name='delete-file'),
]
