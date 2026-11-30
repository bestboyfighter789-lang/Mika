from django.utils import timezone


def nav(request):
    """Greeting, project switcher data and the active project."""
    user = request.user
    projects = []
    if user.is_authenticated:
        projects = list(
            user.memberships.select_related('project').values_list(
                'project__id', 'project__name'
            )
        )
    return {
        'greeting': _greeting(),
        'nav_projects': projects,
        'today': timezone.localdate(),
    }


def _greeting():
    hour = timezone.localtime().hour
    if hour < 12:
        return 'Good morning'
    if hour < 18:
        return 'Good afternoon'
    return 'Good evening'
