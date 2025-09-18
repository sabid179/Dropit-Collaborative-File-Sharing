from django.views.generic import TemplateView
from django.db import connection


class DashboardView(TemplateView):
    template_name = 'core/dashboard.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
    # Get current user from logged_account table
        user_id = getattr(self.request, 'current_user_id', 1)
        
        with connection.cursor() as cursor:
            # Get current username
            cursor.execute("SELECT username FROM users WHERE user_id = %s", [user_id])
            user_result = cursor.fetchone()
            context['current_username'] = user_result[0] if user_result else 'User'
            # Count my boxes
            cursor.execute("""
                           select count(*)
                           from box
                           where created_by = %s;
                           """, [user_id])
            my_boxes_count = cursor.fetchone()[0]
            
            # Count shared boxes
            cursor.execute("""
                           select count(*)
                           from has_access ha
                           join box b on b.box_id = ha.box_id
                           where b.created_by != %s and ha.user_id = %s;
                           """, [user_id, user_id])
            shared_boxes_count = cursor.fetchone()[0]
            # Get consumed storage data
            cursor.execute("""
                           select coalesce(sum(f.file_size), 0)
                           from box b
                           join files f on f.belong_to_box = b.box_id
                           where b.created_by = %s;
                           """, [user_id])
            storage_consumed = cursor.fetchone()[0]
            
            # Get all of my boxes
            cursor.execute("""
                            select b.box_id, b.box_name, b.description, b.creation_date, 
                                   b.box_privacy,
                                   (select count(*) from files where belong_to_box = b.box_id) as file_count,
                                   (select coalesce(sum(file_size), 0) from files where belong_to_box = b.box_id) as total_size
                            from box b
                            where b.created_by = %s
                            order by b.last_modification_date desc;
                            """, [user_id])
            my_boxes = cursor.fetchall()
            
            # Get shared boxes with details
            cursor.execute("""
                           select b.box_id, b.box_name, b.description, b.creation_date, 
                                b.box_privacy,
                                (select count(*) from files where belong_to_box = b.box_id) as file_count,
                                (select coalesce(sum(file_size), 0) from files where belong_to_box = b.box_id) as total_size,
                                u.username as created_by_name
                           from box b
                           join has_access ha on b.box_id = ha.box_id
                           join users u on b.created_by = u.user_id
                           where ha.user_id = %s and b.created_by != %s
                           order by b.last_modification_date desc;
                           """, [user_id, user_id])
            shared_boxes = cursor.fetchall()
        
        context['my_boxes_count'] = my_boxes_count
        context['shared_with_me'] = shared_boxes_count
        context['storage_consumed'] = round(storage_consumed / 1024, 2) if storage_consumed else 0.0
        context['storage_limit'] = 50.0
        context['my_boxes'] = my_boxes
        context['shared_boxes'] = shared_boxes
        
        return context
    
    
class AboutView(TemplateView):
    template_name = 'core/about.html'
    
    
class NoAccessView(TemplateView):
    template_name = 'core/no-access.html'