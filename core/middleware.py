from django.shortcuts import redirect
from django.db import connection

class LoginRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        current_path = request.path
        
        # Skip middleware for static files and admin to prevent loops
        if (current_path.startswith('/static/') or 
            current_path.startswith('/media/') or 
            current_path.startswith('/favicon.ico') or
            current_path.startswith('/admin/')):
            return self.get_response(request)
        
        # Authentication pages (only for non-logged-in users)
        auth_pages = [
            '/users/sign-in/',
            '/users/create-new-account/',
            '/users/account-deleted/',
        ]
        
        # Pages accessible to both logged-in and non-logged-in users
        mixed_access_pages = [
        ]
        
        # Always accessible pages (regardless of login status)
        always_public = [
            '/core/about/',
            '/core/no-access/',
        ]
        
        is_auth_page = any(current_path.startswith(path) for path in auth_pages)
        is_mixed_access = any(current_path.startswith(path) for path in mixed_access_pages)
        is_always_public = any(current_path.startswith(path) for path in always_public)
        
        # Check if any user is logged in via logged_account table (single user system)
        is_logged_in = False
        
        try:
            with connection.cursor() as cursor:
                # Check if any user exists in logged_account table
                cursor.execute("SELECT user_id FROM logged_account LIMIT 1")
                logged_user = cursor.fetchone()
                
                if logged_user:
                    # Verify user still exists
                    user_id = logged_user[0]
                    cursor.execute("SELECT user_id FROM users WHERE user_id = %s", [user_id])
                    if cursor.fetchone():
                        is_logged_in = True
                        # Store current user_id in request for other views to use
                        request.current_user_id = user_id
        except:
            # Database error, treat as not logged in
            is_logged_in = False
        
        # If logged-in user tries to access auth pages, redirect to dashboard
        if is_logged_in and is_auth_page:
            return redirect('/')
        
        # If not logged in and trying to access protected pages, redirect to sign-in
        if not is_logged_in and not is_auth_page and not is_mixed_access and not is_always_public:
            return redirect('/users/sign-in/')
        
        response = self.get_response(request)
        return response