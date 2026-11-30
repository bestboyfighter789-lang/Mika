from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import views as core_views

admin.site.site_header = 'Mika administration'
admin.site.site_title = 'Mika admin'
admin.site.index_title = 'Team task tracker'

urlpatterns = [
    path('admin/', admin.site.urls),

    # Auth. Only login and logout are exposed: password reset would need a
    # second email flow and another set of templates, so it is out of scope.
    path('accounts/login/', core_views.MikaLoginView.as_view(), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),

    path('signup/', core_views.signup, name='signup'),
    path('verify/', core_views.verify_code, name='verify_otp'),
    path('verify/resend/', core_views.resend_code, name='resend_code'),

    path('', core_views.home, name='home'),
    path('projects/', include('core.urls')),
    path('projects/', include('tasks.urls')),
    path('_styleguide/', core_views.styleguide, name='styleguide'),
]
