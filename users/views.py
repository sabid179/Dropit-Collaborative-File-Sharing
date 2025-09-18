from django.shortcuts import render, redirect
from django.views.generic import TemplateView
from django.http import HttpResponseRedirect
from django.urls import reverse
import urllib.parse
from django.db import connection
import hashlib

def hash_password(password):
    """Hash password using SHA-256"""
    return hashlib.sha256(password.encode('utf-8')).hexdigest()

class ChangePasswordView(TemplateView):
    template_name = 'users/change-password.html'
    
    def post(self, request, *args, **kwargs):
        user_id = getattr(request, 'current_user_id', None)
        if not user_id:
            return HttpResponseRedirect(reverse('sign-in'))
        
        current_password = request.POST.get('currentPassword', '').strip()
        new_password = request.POST.get('newPassword', '').strip()
        confirm_password = request.POST.get('confirmPassword', '').strip()
        
    # Validate input
        if not current_password or not new_password or not confirm_password:
            context = {'error': 'All fields are required.'}
            return self.render_to_response(context)
        
        if new_password != confirm_password:
            context = {'error': 'New passwords do not match.'}
            return self.render_to_response(context)
        
    # Check current password and update
        with connection.cursor() as cursor:
            cursor.execute("SELECT password_hash FROM users WHERE user_id = %s", [user_id])
            user_row = cursor.fetchone()
            
            if not user_row:
                return HttpResponseRedirect(reverse('sign-in'))
            
            # Verify current password
            if hash_password(current_password) != user_row[0]:
                context = {'error': 'Current password is incorrect.'}
                return self.render_to_response(context)
            
            # Update password
            cursor.execute("UPDATE users SET password_hash = %s WHERE user_id = %s", [hash_password(new_password), user_id])
        
    # Redirect to profile with success
        return HttpResponseRedirect(reverse('profile'))


class CreateNewAccountView(TemplateView):
    template_name = 'users/create-new-account.html'
    
    def post(self, request, *args, **kwargs):
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip().lower()
        password = request.POST.get('password', '').strip()
        confirm_password = request.POST.get('confirm-password', '').strip()
        
        if not username or not email or not password or not confirm_password:
            context = {'error': 'All fields are required.'}
            return self.render_to_response(context)
        
        if password != confirm_password:
            context = {'error': 'Passwords do not match.'}
            return self.render_to_response(context)
        
        with connection.cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE username = %s", [username])
            existing_username = cursor.fetchone()
            
            if existing_username:
                context = {'error': 'username is not available'}
                return self.render_to_response(context)
            
            cursor.execute("SELECT user_id FROM users WHERE email = %s", [email])
            existing_email = cursor.fetchone()
            
            if existing_email:
                context = {'error': 'email already registered'}
                return self.render_to_response(context)
            
            # Create new user
            cursor.execute("""
                INSERT INTO users (username, email, password_hash, join_date) 
                VALUES (%s, %s, %s, NOW())
            """, [username, email, hash_password(password)])
            
            cursor.execute("SELECT LAST_INSERT_ID()")
            user_id = cursor.fetchone()[0]
            
            cursor.execute("DELETE FROM logged_account")
            cursor.execute("INSERT INTO logged_account (user_id) VALUES (%s)", [user_id])
        
        return HttpResponseRedirect(reverse('dashboard'))


class DeleteAccountView(TemplateView):
    template_name = 'users/delete-account.html'
    
    def post(self, request):
        user_id = getattr(request, 'current_user_id', None)
        if not user_id:
            return HttpResponseRedirect(reverse('sign-in'))
        
        password = request.POST.get('password', '')
        confirmation = request.POST.get('confirmation', '')
        understand = request.POST.get('understand', '')
        
        with connection.cursor() as cursor:
            cursor.execute("SELECT password_hash FROM users WHERE user_id = %s", [user_id])
            user_row = cursor.fetchone()
            if not user_row:
                return HttpResponseRedirect(reverse('sign-in'))
            stored_password = user_row[0]
            if stored_password != hash_password(password):
                context = {
                    'error': 'Incorrect password. Please try again.',
                    'password_error': True
                }
                return self.render_to_response(context)
        
        if confirmation != 'DELETE':
            context = {
                'error': 'Please type "DELETE" exactly as shown (case sensitive).',
                'confirmation_error': True
            }
            return self.render_to_response(context)
        
        if not understand:
            context = {
                'error': 'You must confirm that you understand this action cannot be undone.',
                'checkbox_error': True
            }
            return self.render_to_response(context)
        
        with connection.cursor() as cursor:
            cursor.execute("SELECT username FROM users WHERE user_id = %s", [user_id])
            username_row = cursor.fetchone()
            username = username_row[0] if username_row else 'Unknown User'
        
    # Begin comprehensive data deletion
        try:
            with connection.cursor() as cursor:
                # 1. Delete all files in user's boxes
                cursor.execute("""
                    DELETE files FROM files 
                    INNER JOIN box ON files.belong_to_box = box.box_id 
                    WHERE box.created_by = %s
                """, [user_id])
                
                # 2. Delete all access permissions for user's boxes
                cursor.execute("""
                    DELETE has_access FROM has_access 
                    INNER JOIN box ON has_access.box_id = box.box_id 
                    WHERE box.created_by = %s
                """, [user_id])
                
                # 3. Delete all access permissions where user is collaborator
                cursor.execute("DELETE FROM has_access WHERE user_id = %s", [user_id])
                
                # 4. Delete all boxes owned by user
                cursor.execute("DELETE FROM box WHERE created_by = %s", [user_id])
                
                # 5. Delete from logged account table
                cursor.execute("DELETE FROM logged_account WHERE user_id = %s", [user_id])
                
                # 6. Finally delete the user account
                cursor.execute("DELETE FROM users WHERE user_id = %s", [user_id])
            
            return HttpResponseRedirect(reverse('account-deleted') + f'?username={urllib.parse.quote(username)}')
            
        except Exception as e:
            context = {
                'error': 'An error occurred while deleting your account. Please try again or contact support.',
                'database_error': True
            }
            return self.render_to_response(context)


class AccountDeletedView(TemplateView):
    template_name = 'users/account-deleted.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        username = self.request.GET.get('username', 'Your account')
        context['deleted_username'] = username
        return context


class EditUsernameView(TemplateView):
    template_name = 'users/edit-username.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user_id = getattr(self.request, 'current_user_id', 1)
        
        with connection.cursor() as cursor:
            cursor.execute("SELECT username FROM users WHERE user_id = %s", [user_id])
            user_row = cursor.fetchone()
            if user_row:
                context['current_username'] = user_row[0]
            else:
                context['current_username'] = 'Unknown'
        
        return context
    
    def post(self, request, *args, **kwargs):
        user_id = getattr(request, 'current_user_id', 1)
        new_username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        
        if not new_username or not password:
            context = self.get_context_data(**kwargs)
            context['error'] = 'Both username and password are required.'
            return self.render_to_response(context)
        
        with connection.cursor() as cursor:
            cursor.execute("SELECT password_hash FROM users WHERE user_id = %s", [user_id])
            user_row = cursor.fetchone()
            if not user_row:
                context = self.get_context_data(**kwargs)
                context['error'] = 'User not found.'
                return self.render_to_response(context)
            
            if hash_password(password) != user_row[0]:
                context = self.get_context_data(**kwargs)
                context['error'] = 'Invalid password. Please try again.'
                return self.render_to_response(context)
            
            cursor.execute("SELECT user_id FROM users WHERE username = %s AND user_id != %s", [new_username, user_id])
            if cursor.fetchone():
                context = self.get_context_data(**kwargs)
                context['error'] = 'This username is already taken. Please choose a different one.'
                return self.render_to_response(context)
            
            cursor.execute("UPDATE users SET username = %s WHERE user_id = %s", [new_username, user_id])
        
        return redirect('profile')





class ProfileView(TemplateView):
    template_name = 'users/profile.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user_id = getattr(self.request, 'current_user_id', 1)
        
        with connection.cursor() as cursor:
            # Get user basic information
            cursor.execute("""
                SELECT username, email, join_date
                FROM users 
                WHERE user_id = %s
            """, [user_id])
            user_row = cursor.fetchone()
            
            if user_row:
                username, email, join_date = user_row
                
                # Get user statistics
                cursor.execute("""
                    SELECT COUNT(*) FROM box WHERE created_by = %s
                """, [user_id])
                total_boxes = cursor.fetchone()[0]
                
                cursor.execute("""
                    SELECT COUNT(*) 
                    FROM files f
                    JOIN box b ON f.belong_to_box = b.box_id
                    WHERE b.created_by = %s
                """, [user_id])
                total_files = cursor.fetchone()[0]
                
                cursor.execute("""
                    SELECT COALESCE(SUM(f.file_size), 0) 
                    FROM files f
                    JOIN box b ON f.belong_to_box = b.box_id
                    WHERE b.created_by = %s
                """, [user_id])
                storage_used_kb = cursor.fetchone()[0]
                storage_used_mb = round(float(storage_used_kb) / 1024, 2) if storage_used_kb else 0.0
                
                storage_limit_mb = 50.0
                storage_available_mb = max(0.0, storage_limit_mb - storage_used_mb)
                
                if join_date:
                    member_since = f"Member since {join_date.strftime('%B %Y')}"
                else:
                    member_since = "Member since beginning"
                
                # Generate avatar initials from username
                avatar_initials = username[:2].upper() if len(username) >= 2 else username.upper()
                
                context.update({
                    'user': {
                        'username': username,
                        'email': email,
                        'member_since': member_since,
                        'avatar_initials': avatar_initials
                    },
                    'stats': {
                        'total_boxes': total_boxes,
                        'total_files': total_files,
                        'storage_used_mb': storage_used_mb,
                        'storage_available_mb': storage_available_mb
                    }
                })
            else:
                # Fallback data if user not found
                context.update({
                    'user': {
                        'username': 'Unknown',
                        'email': 'No email',
                        'member_since': 'Unknown',
                        'avatar_initials': 'UN'
                    },
                    'stats': {
                        'total_boxes': 0,
                        'total_files': 0,
                        'storage_used_mb': 0.0,
                        'storage_available_mb': 50.0
                    }
                })
        
        return context


class SignInView(TemplateView):
    template_name = 'users/sign-in.html'

    def post(self, request, *args, **kwargs):
        username = request.POST.get('username')
        password = request.POST.get('password')
        
        def hash_password(password):
            return hashlib.sha256(password.encode('utf-8')).hexdigest()

        hashed_password = hash_password(password)
        
        with connection.cursor() as cursor:
            # Check if user exists (hash the input password and compare)
            cursor.execute("SELECT user_id FROM users WHERE username=%s AND password_hash=%s", [username, hashed_password])
            row = cursor.fetchone()
            
            if row:
                user_id = row[0]
                
                cursor.execute("DELETE FROM logged_account")                
                cursor.execute("INSERT INTO logged_account (user_id) VALUES (%s)", [user_id])
                
                # No cookie needed, just redirect
                response = HttpResponseRedirect('/')
                return response
            else:
                return render(request, self.template_name, {'error': 'Invalid username or password'})


class LogoutView(TemplateView):
    def get(self, request, *args, **kwargs):
        with connection.cursor() as cursor:
            # Remove all users from logged_account table (logout all)
            cursor.execute("DELETE FROM logged_account")
        
        # Redirect to sign-in
        response = HttpResponseRedirect(reverse('sign-in'))
        return response
