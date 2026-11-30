from django.contrib import admin

from .models import Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'project',
        'discipline',
        'status',
        'date',
        'start_time',
        'end_time',
    )
    list_filter = ('status', 'discipline', 'project', 'date')
    search_fields = ('title', 'description')
    date_hierarchy = 'date'
    autocomplete_fields = ('project',)
    filter_horizontal = ('assignees',)
    list_select_related = ('project', 'discipline')
