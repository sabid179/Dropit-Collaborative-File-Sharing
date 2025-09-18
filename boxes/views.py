from django.views.generic import TemplateView
from django.db import connection
from django.shortcuts import redirect
from django.http import HttpResponse, HttpResponseRedirect
from django.utils import timezone
from django.urls import reverse
import urllib.parse
import zipfile
import io
import hashlib

def hash_password(password):
    """Hash password using SHA-256"""
    return hashlib.sha256(password.encode('utf-8')).hexdigest()

class BoxView(TemplateView):
    template_name = 'boxes/box.html'
    
    def get(self, request, *args, **kwargs):
        pk = kwargs.get('pk')
        user_id = getattr(request, 'current_user_id', 1)
        
        if not pk:
            return redirect('no-access')
        
        with connection.cursor() as cursor:
            # Check if box exists and user has access (either owner or has_access)
            cursor.execute("""
                           select b.*,
                            (select count(*) from files where belong_to_box = b.box_id) as file_count
                           from box b
                           where b.box_id = %s
                           and (b.created_by = %s 
                                or exists (select 1 from has_access ha where ha.box_id = b.box_id and ha.user_id = %s))
                           """, [pk, user_id, user_id])
            row = cursor.fetchone()
            
            if not row:
                return redirect('no-access')
        
        return super().get(request, *args, **kwargs)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        pk = kwargs.get('pk')
        user_id = getattr(self.request, 'current_user_id', 1)
        
        with connection.cursor() as cursor:
            cursor.execute("""
                           select b.box_id, b.box_name, b.description, b.box_privacy, 
                                  b.creation_date, b.last_modification_date, b.created_by,
                                  (select count(*) from files where belong_to_box = b.box_id) as file_count
                           from box b
                           where b.box_id = %s
                           and (b.created_by = %s 
                                or exists (select 1 from has_access ha where ha.box_id = b.box_id and ha.user_id = %s))
                           """, [pk, user_id, user_id])
            row = cursor.fetchone()
            
            if row:
                context['box'] = {
                    'box_id': row[0],
                    'box_name': row[1],
                    'description': row[2],
                    'box_privacy': row[3],
                    'creation_date': row[4],
                    'last_modification_date': row[5],
                    'created_by': row[6],
                    'file_count': row[7]
                }
            
            cursor.execute("""
                        select coalesce(sum(f.file_size), 0) as total_storage
                        from files f
                        where f.belong_to_box = %s;
                        """, [pk])
            total_storage = cursor.fetchone()[0]
            context['total_storage'] = round(total_storage / 1024, 2)  # Convert KB to MB
            
            # Get files for this box
            cursor.execute("""
                        SELECT file_id, file_name, file_type, file_size, uploaded_by
                        FROM files 
                        WHERE belong_to_box = %s
                        ORDER BY file_id DESC
                        """, [pk])
            files_data = cursor.fetchall()
            
            files = []
            for file_row in files_data:
                file_dict = {
                    'file_id': file_row[0],
                    'file_name': file_row[1],
                    'file_type': file_row[2],
                    'file_size': file_row[3],  # in KB
                    'uploaded_by': file_row[4]
                }
                files.append(file_dict)
            
            context['files'] = files
            context['current_user_id'] = user_id
        
        return context
    

class ConfirmDeletionView(TemplateView):
    template_name = 'boxes/confirm-deletion.html'
    
    def get(self, request, *args, **kwargs):
        box_id = request.GET.get('box_id')
        user_id = getattr(request, 'current_user_id', 1)
        
        if not box_id:
            return redirect('no-access')
        
        # Check if user is the box owner (only owner can delete boxes)
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT box_id FROM box 
                WHERE box_id = %s AND created_by = %s
            """, [box_id, user_id])
            
            if not cursor.fetchone():
                return redirect('no-access')
        
        return super().get(request, *args, **kwargs)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        box_id = self.request.GET.get('box_id')
        user_id = getattr(self.request, 'current_user_id', 1)
        
        if box_id:
            with connection.cursor() as cursor:
                # Get box details with file count
                cursor.execute("""
                    SELECT b.box_id, b.box_name, b.description, b.box_privacy, 
                           b.creation_date, b.last_modification_date,
                           (SELECT COUNT(*) FROM files WHERE belong_to_box = b.box_id) as file_count
                    FROM box b
                    WHERE b.box_id = %s AND b.created_by = %s
                """, [box_id, user_id])
                
                row = cursor.fetchone()
                if row:
                    context['box'] = {
                        'box_id': row[0],
                        'box_name': row[1],
                        'description': row[2],
                        'box_privacy': row[3],
                        'creation_date': row[4],
                        'last_modification_date': row[5],
                        'file_count': row[6]
                    }
                    
                    # Get total storage size
                    cursor.execute("""
                        SELECT COALESCE(SUM(file_size), 0) as total_storage
                        FROM files 
                        WHERE belong_to_box = %s
                    """, [box_id])
                    total_storage = cursor.fetchone()[0]
                    context['box']['total_storage'] = round(total_storage / 1024, 2)  # Convert KB to MB
                    
                    # Get list of files that will be deleted
                    cursor.execute("""
                        SELECT file_name, file_size, file_type
                        FROM files 
                        WHERE belong_to_box = %s
                        ORDER BY file_name
                    """, [box_id])
                    files = cursor.fetchall()
                    context['files_to_delete'] = [
                        {
                            'file_name': f[0],
                            'file_size': f[1],
                            'file_type': f[2]
                        } for f in files
                    ]
        
        return context
    
    def post(self, request, *args, **kwargs):
        box_id = request.POST.get('box_id')
        user_id = getattr(request, 'current_user_id', 1)
        account_password = request.POST.get('accountPassword', '').strip()
        confirmation_text = request.POST.get('confirmationText', '').strip()
        
        if not box_id:
            return redirect('no-access')
        
        # Validate password and confirmation text
        if not account_password or not confirmation_text:
            # Return to form with error - password or DELETE text missing
            # Set the box_id in request.GET so get_context_data can access it
            self.request.GET = self.request.GET.copy()
            self.request.GET['box_id'] = box_id
            context = self.get_context_data(**kwargs)
            context['error'] = 'Password and confirmation text are required.'
            return self.render_to_response(context)
        
        # Validate confirmation text (must be exactly "DELETE")
        if confirmation_text != 'DELETE':
            # Set the box_id in request.GET so get_context_data can access it
            self.request.GET = self.request.GET.copy()
            self.request.GET['box_id'] = box_id
            context = self.get_context_data(**kwargs)
            context['error'] = 'You must type "DELETE" exactly to confirm.'
            return self.render_to_response(context)
        
        # Validate password against database
        with connection.cursor() as cursor:
            cursor.execute("SELECT password_hash FROM users WHERE user_id = %s", [user_id])
            user_row = cursor.fetchone()
            if not user_row:
                return redirect('no-access')
            
            # Compare password (hash input and match with stored hash)
            if hash_password(account_password) != user_row[0]:
                # Set the box_id in request.GET so get_context_data can access it
                self.request.GET = self.request.GET.copy()
                self.request.GET['box_id'] = box_id
                context = self.get_context_data(**kwargs)
                context['error'] = 'Invalid password. Please try again.'
                return self.render_to_response(context)
        
        deleted_box_info = None
        
        with connection.cursor() as cursor:
            # Get comprehensive box information before deleting
            cursor.execute("""
                SELECT b.box_name, b.description, b.box_privacy, 
                       b.creation_date, b.last_modification_date,
                       (SELECT COUNT(*) FROM files WHERE belong_to_box = b.box_id) as file_count,
                       (SELECT COALESCE(SUM(file_size), 0) FROM files WHERE belong_to_box = b.box_id) as total_size,
                       (SELECT COUNT(*) FROM has_access WHERE box_id = b.box_id) as users_with_access
                FROM box b
                WHERE b.box_id = %s AND b.created_by = %s
            """, [box_id, user_id])
            
            result = cursor.fetchone()
            
            if not result:
                # Box not found or user doesn't have permission to delete it
                # Set the box_id in request.GET so get_context_data can access it
                self.request.GET = self.request.GET.copy()
                self.request.GET['box_id'] = box_id
                context = self.get_context_data(**kwargs)
                context['error'] = 'Box not found or you don\'t have permission to delete it.'
                return self.render_to_response(context)
            
            # Store deletion information for the done page
            deleted_box_info = {
                'box_name': result[0],
                'description': result[1],
                'box_privacy': result[2],
                'creation_date': result[3],
                'last_modification_date': result[4],
                'file_count': result[5],
                'total_size': round(result[6] / 1024, 2) if result[6] else 0,  # Convert KB to MB
                'users_affected': result[7],
                'deleted_at': timezone.now()
            }
            
            cursor.execute("DELETE FROM files WHERE belong_to_box = %s", [box_id])            
            cursor.execute("DELETE FROM has_access WHERE box_id = %s", [box_id])
            cursor.execute("DELETE FROM box WHERE box_id = %s", [box_id])
        
        # Redirect to deletion done page with parameters
        params = {
            'box_name': deleted_box_info["box_name"],
            'file_count': deleted_box_info["file_count"], 
            'total_size': deleted_box_info["total_size"],
            'users_affected': deleted_box_info["users_affected"]
        }
        
        query_string = urllib.parse.urlencode(params)
        deletion_url = '/boxes/deletion-done/?' + query_string
        return HttpResponseRedirect(deletion_url)
    

class CreateBoxView(TemplateView):
    template_name = 'boxes/create-box.html'
    
    def post(self, request, *args, **kwargs):
        user_id = getattr(request, 'current_user_id', 1)
        
        # Get form data
        box_name = request.POST.get('box_name', '').strip()
        box_description = request.POST.get('box_description', '').strip()
        box_privacy = request.POST.get('box_privacy', 'private')
        
        # Validate input
        if not box_name:
            # You might want to add error handling here
            return self.get(request, *args, **kwargs)
        
        # Ensure privacy is valid
        if box_privacy not in ['private', 'shared']:
            box_privacy = 'private'
        
        # Create box in database
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO box (box_name, description, box_privacy, created_by, creation_date, last_modification_date)
                VALUES (%s, %s, %s, %s, NOW(), NOW())
            """, [box_name, box_description, box_privacy, user_id])
            
            # Get the ID of the newly created box
            cursor.execute("SELECT LAST_INSERT_ID()")
            box_id = cursor.fetchone()[0]
        
        # Redirect to the newly created box
        return redirect('box', pk=box_id)
    

class DeletionDoneView(TemplateView):
    template_name = 'boxes/deletion-done.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # Get deleted box info from URL parameters
        box_name = self.request.GET.get('box_name', '')
        file_count = self.request.GET.get('file_count', '0')
        total_size = self.request.GET.get('total_size', '0')
        users_affected = self.request.GET.get('users_affected', '0')
        
        if box_name:
            context['deleted_box'] = {
                'box_name': box_name,
                'file_count': int(file_count) if file_count.isdigit() else 0,
                'total_size': float(total_size) if total_size.replace('.', '').isdigit() else 0,
                'users_affected': int(users_affected) if users_affected.isdigit() else 0,
                'deleted_at': timezone.now()
            }
        
        return context
    

class EditBoxView(TemplateView):
    template_name = 'boxes/edit-box.html'
    
    def get(self, request, *args, **kwargs):
        box_id = kwargs.get('pk')
        user_id = getattr(request, 'current_user_id', 1)
        
        if not box_id:
            return redirect('no-access')
        
        # Check if user is the box owner (only owner can edit boxes)
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT box_id FROM box 
                WHERE box_id = %s AND created_by = %s
            """, [box_id, user_id])
            
            if not cursor.fetchone():
                return redirect('no-access')
        
        return super().get(request, *args, **kwargs)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        box_id = kwargs.get('pk')
        user_id = getattr(self.request, 'current_user_id', 1)
        
        if box_id:
            with connection.cursor() as cursor:
                # Get box information for editing
                cursor.execute("""
                    SELECT box_id, box_name, description, box_privacy,
                           creation_date, last_modification_date,
                           (SELECT COUNT(*) FROM files WHERE belong_to_box = box_id) as file_count
                    FROM box 
                    WHERE box_id = %s AND created_by = %s
                """, [box_id, user_id])
                
                row = cursor.fetchone()
                if row:
                    context['box'] = {
                        'box_id': row[0],
                        'box_name': row[1],
                        'description': row[2],
                        'box_privacy': row[3],
                        'creation_date': row[4],
                        'last_modification_date': row[5],
                        'file_count': row[6]
                    }
        
        return context
    
    def post(self, request, *args, **kwargs):
        box_id = kwargs.get('pk')
        user_id = getattr(request, 'current_user_id', 1)
        
        if not box_id:
            return redirect('no-access')
        
        # Get form data
        box_name = request.POST.get('box_name', '').strip()
        box_description = request.POST.get('box_description', '').strip()
        box_privacy = request.POST.get('box_privacy', 'private')
        
        # Validate input
        if not box_name:
            # You might want to add error handling here
            return self.get(request, *args, **kwargs)
        
        # Ensure privacy is valid
        if box_privacy not in ['private', 'shared']:
            box_privacy = 'private'
        
        # Update box in database
        with connection.cursor() as cursor:
            # Verify ownership again
            cursor.execute("""
                SELECT box_id FROM box 
                WHERE box_id = %s AND created_by = %s
            """, [box_id, user_id])
            
            if not cursor.fetchone():
                return redirect('no-access')
            
            # Update box details
            cursor.execute("""
                UPDATE box 
                SET box_name = %s, description = %s, box_privacy = %s, 
                    last_modification_date = NOW()
                WHERE box_id = %s AND created_by = %s
            """, [box_name, box_description, box_privacy, box_id, user_id])
        
        # Redirect back to the box page
        return redirect('box', pk=box_id)
    

class ManageAccessView(TemplateView):
    template_name = 'boxes/manage-access.html'
    
    def get(self, request, *args, **kwargs):
        box_id = kwargs.get('pk')
        user_id = getattr(request, 'current_user_id', 1)
        
        if box_id:
            with connection.cursor() as cursor:
                # Check if box exists and user is the owner (only owner can manage access)
                cursor.execute("""
                    SELECT box_id, box_name FROM box 
                    WHERE box_id = %s AND created_by = %s
                """, [box_id, user_id])
                row = cursor.fetchone()
                if not row:
                    return redirect('no-access')
        
        return super().get(request, *args, **kwargs)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        box_id = kwargs.get('pk')
        user_id = getattr(self.request, 'current_user_id', 1)
        
        if box_id:
            with connection.cursor() as cursor:
                # Get box information
                cursor.execute("SELECT box_id, box_name FROM box WHERE box_id = %s AND created_by = %s", [box_id, user_id])
                box_row = cursor.fetchone()
                if box_row:
                    context['box'] = {
                        'box_id': box_row[0],
                        'box_name': box_row[1]
                    }
                
                # Get users with access to this box
                cursor.execute("""
                    SELECT u.username
                    FROM has_access ha
                    JOIN users u ON ha.user_id = u.user_id
                    WHERE ha.box_id = %s
                    ORDER BY u.username
                """, [box_id])
                users_with_access = cursor.fetchall()
                context['users_with_access'] = users_with_access
                
                # Get box owner username
                cursor.execute("SELECT u.username FROM box b JOIN users u ON b.created_by = u.user_id WHERE b.box_id = %s", [box_id])
                owner_row = cursor.fetchone()
                context['box_owner'] = owner_row[0] if owner_row else 'Unknown'
        
        return context
    
    def post(self, request, *args, **kwargs):
        box_id = kwargs.get('pk')
        user_id = getattr(request, 'current_user_id', 1)
        action = request.POST.get('action')
        username = request.POST.get('username', '').strip()
        
        # Verify user is box owner
        with connection.cursor() as cursor:
            cursor.execute("SELECT box_id FROM box WHERE box_id = %s AND created_by = %s", [box_id, user_id])
            if not cursor.fetchone():
                return redirect('no-access')
            
            if action == 'add_access' and username:
                # Check if user exists
                cursor.execute("SELECT user_id FROM users WHERE username = %s", [username])
                target_user = cursor.fetchone()
                
                if not target_user:
                    # User doesn't exist - you might want to show an error message
                    return self.get(request, *args, **kwargs)
                
                target_user_id = target_user[0]
                
                # Check if user already has access
                cursor.execute("SELECT 1 FROM has_access WHERE box_id = %s AND user_id = %s", [box_id, target_user_id])
                if cursor.fetchone():
                    # User already has access - you might want to show an error message
                    return self.get(request, *args, **kwargs)
                
                # Check if user is the owner (can't give access to themselves)
                if target_user_id == user_id:
                    return self.get(request, *args, **kwargs)
                
                # Grant access
                cursor.execute("""
                    INSERT INTO has_access (box_id, user_id)
                    VALUES (%s, %s)
                """, [box_id, target_user_id])
                
                # Auto-change box privacy from private to shared when collaborator is added
                cursor.execute("""
                    UPDATE box SET box_privacy = 'shared', last_modification_date = NOW()
                    WHERE box_id = %s AND box_privacy = 'private'
                """, [box_id])
            
            elif action == 'remove_access' and username:
                # Get user ID
                cursor.execute("SELECT user_id FROM users WHERE username = %s", [username])
                target_user = cursor.fetchone()
                
                if target_user:
                    target_user_id = target_user[0]
                    # Remove access
                    cursor.execute("DELETE FROM has_access WHERE box_id = %s AND user_id = %s", [box_id, target_user_id])
                    
                    # Check if there are any remaining collaborators
                    cursor.execute("SELECT COUNT(*) FROM has_access WHERE box_id = %s", [box_id])
                    remaining_collaborators = cursor.fetchone()[0]
                    
                    # If no collaborators left, change back to private
                    if remaining_collaborators == 0:
                        cursor.execute("""
                            UPDATE box SET box_privacy = 'private', last_modification_date = NOW()
                            WHERE box_id = %s AND box_privacy = 'shared'
                        """, [box_id])
                    else:
                        # Just update modification time
                        cursor.execute("""
                            UPDATE box SET last_modification_date = NOW()
                            WHERE box_id = %s
                        """, [box_id])
        
        return redirect('manage-access', pk=box_id)
    

class UploadFileView(TemplateView):
    template_name = 'boxes/upload-file.html'
    
    def get(self, request, *args, **kwargs):
        box_id = kwargs.get('pk')
        user_id = getattr(request, 'current_user_id', 1)
        
        if box_id:
            with connection.cursor() as cursor:
                # Check if box exists and user has access
                cursor.execute("""
                    SELECT box_id, box_name FROM box 
                    WHERE box_id = %s 
                    AND (created_by = %s 
                         OR exists (select 1 from has_access ha where ha.box_id = box_id and ha.user_id = %s))
                """, [box_id, user_id, user_id])
                row = cursor.fetchone()
                if not row:
                    return redirect('no-access')
        
        return super().get(request, *args, **kwargs)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        box_id = kwargs.get('pk')  # URL parameter is 'pk'
        user_id = getattr(self.request, 'current_user_id', 1)
        context['box_id'] = box_id
        
        if box_id:
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT box_id, box_name FROM box 
                    WHERE box_id = %s 
                    AND (created_by = %s 
                         OR exists (select 1 from has_access ha where ha.box_id = box_id and ha.user_id = %s))
                """, [box_id, user_id, user_id])
                row = cursor.fetchone()
                if row:
                    context['box'] = {
                        'box_id': row[0],
                        'box_name': row[1]
                    }
        
        return context
    
    def post(self, request, *args, **kwargs):
        box_id = kwargs.get('pk')
        uploaded_file = request.FILES.get('file')
        
        if not uploaded_file:
            return self.get(request, *args, **kwargs)
        
        user_id = getattr(request, 'current_user_id', 1)
        
        file_content = uploaded_file.read()
        
        # Save file with content to database
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO files (file_data, file_name, file_type, belong_to_box, uploaded_by, file_size)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, [
                file_content,
                uploaded_file.name,
                uploaded_file.content_type,
                box_id,
                user_id,
                round(uploaded_file.size / 1024, 2)
            ])
            
            # Update box modification time when file is uploaded
            cursor.execute("""
                UPDATE box SET last_modification_date = NOW() 
                WHERE box_id = %s
            """, [box_id])
        
        # Redirect back to the box page
        from django.shortcuts import redirect
        from django.urls import reverse
        return redirect('box', pk=box_id)


class DownloadBoxView(TemplateView):
    def get(self, request, *args, **kwargs):
        box_id = kwargs.get('pk')
        user_id = getattr(request, 'current_user_id', 1)
        
        # Get box information and check access
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT box_name FROM box 
                WHERE box_id = %s 
                AND (created_by = %s 
                     OR exists (select 1 from has_access ha where ha.box_id = box_id and ha.user_id = %s))
            """, [box_id, user_id, user_id])
            box_row = cursor.fetchone()
            
            if not box_row:
                return redirect('no-access')
            
            box_name = box_row[0]
            
            # Get all files for this box
            cursor.execute("""
                SELECT file_name, file_data, file_type 
                FROM files 
                WHERE belong_to_box = %s
            """, [box_id])
            files = cursor.fetchall()
        
        if not files:
            return redirect('no-access')
        
        # Create ZIP file in memory
        zip_buffer = io.BytesIO()
        
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for file_name, file_data, file_type in files:
                # Add each file to the ZIP
                zip_file.writestr(file_name, file_data)
        
        zip_buffer.seek(0)
        
        # Prepare response
        response = HttpResponse(zip_buffer.getvalue(), content_type='application/zip')
        response['Content-Disposition'] = f'attachment; filename="{box_name}_files.zip"'
        
        return response


class DownloadFileView(TemplateView):
    def get(self, request, *args, **kwargs):
        file_id = kwargs.get('file_id')
        user_id = getattr(request, 'current_user_id', 1)
        
        if not file_id:
            return redirect('no-access')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT f.file_name, f.file_data, f.file_type, b.box_name
                FROM files f
                JOIN box b ON f.belong_to_box = b.box_id
                WHERE f.file_id = %s 
                AND (b.created_by = %s 
                     OR EXISTS (SELECT 1 FROM has_access ha WHERE ha.box_id = b.box_id AND ha.user_id = %s))
            """, [file_id, user_id, user_id])
            
            file_row = cursor.fetchone()
            
            if not file_row:
                return redirect('no-access')
        
        file_name, file_data, file_type, box_name = file_row
        
        response = HttpResponse(file_data, content_type=file_type)
        response['Content-Disposition'] = f'attachment; filename="{file_name}"'
        
        return response


class DeleteFileView(TemplateView):
    def get(self, request, *args, **kwargs):
        file_id = kwargs.get('file_id')
        user_id = getattr(request, 'current_user_id', 1)
        
        if not file_id:
            return redirect('no-access')
        
        with connection.cursor() as cursor:
            # Check if user can delete this file (must be file uploader OR box owner)
            cursor.execute("""
                SELECT f.belong_to_box, b.box_name
                FROM files f
                JOIN box b ON f.belong_to_box = b.box_id
                WHERE f.file_id = %s 
                AND (f.uploaded_by = %s OR b.created_by = %s)
            """, [file_id, user_id, user_id])
            
            result = cursor.fetchone()
            
            if not result:
                return redirect('no-access')
            
            box_id = result[0]
            
            # Delete the file
            cursor.execute("DELETE FROM files WHERE file_id = %s", [file_id])
            
            # Update box modification time when file is deleted
            cursor.execute("""
                UPDATE box SET last_modification_date = NOW() 
                WHERE box_id = %s
            """, [box_id])
        
        # Redirect back to the box page
        return redirect('box', pk=box_id)