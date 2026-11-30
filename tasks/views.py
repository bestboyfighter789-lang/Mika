from collections import defaultdict
from datetime import date, timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from core.models import Discipline
from core.views import get_project

from .layout import board_bounds, hour_marks, layout_day
from .models import STATUS_CHOICES, STATUS_WEIGHTS, Task


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = (
            'title',
            'discipline',
            'description',
            'status',
            'date',
            'start_time',
            'end_time',
            'assignees',
        )
        widgets = {
            'title': forms.TextInput(
                attrs={'placeholder': 'e.g. Fix header layout on mobile', 'autofocus': True}
            ),
            'description': forms.Textarea(
                attrs={'rows': 3, 'placeholder': 'Optional details, links, acceptance criteria…'}
            ),
            'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'start_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'end_time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'assignees': forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['date'].input_formats = ['%Y-%m-%d']
        self.fields['start_time'].input_formats = ['%H:%M']
        self.fields['end_time'].input_formats = ['%H:%M']
        if project is not None:
            self.fields['assignees'].queryset = User.objects.filter(
                memberships__project=project
            ).order_by('username')


def week_bounds(value):
    """Monday of the requested week (falls back to this week)."""
    if value:
        try:
            anchor = date.fromisoformat(value)
        except ValueError:
            anchor = timezone.localdate()
    else:
        anchor = timezone.localdate()
    return anchor - timedelta(days=anchor.weekday())


@login_required
def board(request, project_id):
    project = get_project(request.user, project_id)
    request.session['last_project'] = project.pk

    start = week_bounds(request.GET.get('week'))
    days = [start + timedelta(days=offset) for offset in range(5)]

    tasks = list(
        project.tasks.select_related('discipline').prefetch_related('assignees')
    )
    by_date = defaultdict(list)
    for task in tasks:
        by_date[task.date].append(task)

    week_end = start + timedelta(days=4)
    week_tasks = [task for task in tasks if start <= task.date <= week_end]
    grid_start, grid_end = board_bounds(week_tasks)

    today = timezone.localdate()
    columns = []
    for day in days:
        columns.append(
            {
                'date': day,
                'weekday': day.strftime('%a'),
                'day_number': day.day,
                'is_today': day == today,
                'blocks': layout_day(by_date.get(day, []), grid_start, grid_end),
            }
        )

    return render(
        request,
        'tasks/board.html',
        {
            'project': project,
            'columns': columns,
            'hours': hour_marks(grid_start, grid_end),
            'week_start': start,
            'week_end': week_end,
            'prev_week': (start - timedelta(days=7)).isoformat(),
            'next_week': (start + timedelta(days=7)).isoformat(),
            'this_week': week_bounds(None).isoformat(),
            'is_current_week': start == week_bounds(None),
            'week_empty': not any(column['blocks'] for column in columns),
            'stats': project_stats(project, tasks),
        },
    )


TICK_COUNT = 15
TICK_TONES = ('green', 'yellow', 'blue', 'pink')


def project_stats(project, tasks):
    """Everything the right-hand panel needs, in one pass."""
    total = len(tasks)
    overall = round(sum(STATUS_WEIGHTS[t.status] for t in tasks) / total) if total else 0

    rows = []
    for discipline in sorted({t.discipline for t in tasks}, key=lambda d: (d.position, d.name)):
        group = [t for t in tasks if t.discipline_id == discipline.id]
        done = sum(STATUS_WEIGHTS[t.status] for t in group) / len(group)
        active = next((t for t in group if t.status != 'done'), None)
        rows.append(
            {
                'discipline': discipline,
                'progress': round(done),
                'active': active,
                'count': len(group),
            }
        )

    filled = round(overall / 100 * TICK_COUNT)
    step = 168 / (TICK_COUNT - 1)
    ticks = [
        {
            'angle': round(-84 + index * step, 2),
            'on': index < filled,
            'tone': TICK_TONES[index % len(TICK_TONES)],
        }
        for index in range(TICK_COUNT)
    ]

    return {
        'overall': overall,
        'rows': rows,
        'total': total,
        'done': sum(1 for t in tasks if t.status == 'done'),
        'memberships': project.memberships.select_related('user'),
        'ticks': ticks,
    }


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _default_date(request):
    week = request.GET.get('week')
    if week:
        return week_bounds(week)
    raw = request.GET.get('date')
    if raw:
        try:
            candidate = date.fromisoformat(raw)
            while candidate.weekday() >= 5:
                candidate += timedelta(days=1)
            return candidate
        except ValueError:
            pass
    today = timezone.localdate()
    while today.weekday() >= 5:
        today += timedelta(days=1)
    return today


def _id_set(values):
    """Turn submitted checkbox values into ints without trusting them."""
    if not values:
        return set()
    if isinstance(values, (str, int)):
        values = [values]
    ids = set()
    for value in values:
        try:
            ids.add(int(value))
        except (TypeError, ValueError):
            continue
    return ids


@login_required
def task_form(request, project_id, pk=None):
    project = get_project(request.user, project_id)
    task = None
    if pk is not None:
        task = get_object_or_404(project.tasks, pk=pk)

    initial = {}
    if task is None:
        initial = {
            'date': _default_date(request),
            'start_time': '09:00',
            'end_time': '10:00',
            'assignees': [request.user.pk],
        }

    form = TaskForm(
        request.POST or None,
        instance=task,
        project=project,
        initial=initial,
    )
    if request.method == 'POST' and form.is_valid():
        saved = form.save(commit=False)
        saved.project = project
        if task is None:
            saved.created_by = request.user
        saved.save()
        form.save_m2m()
        messages.success(request, 'Task saved.')
        week = week_bounds(saved.date.isoformat()).isoformat()
        return redirect(f'{reverse("board", args=[project.pk])}?week={week}')

    selected_ids = _id_set(form['assignees'].value())
    back_week = task.date if task is not None else _default_date(request)

    return render(
        request,
        'tasks/task_form.html',
        {
            'project': project,
            'form': form,
            'task': task,
            'members': project.memberships.select_related('user'),
            'disciplines': Discipline.objects.all(),
            'statuses': STATUS_CHOICES,
            'selected_discipline': _as_int(form['discipline'].value()),
            'selected_status': form['status'].value() or 'todo',
            'selected_ids': selected_ids,
            'back_week': back_week,
        },
    )


@login_required
def task_delete(request, project_id, pk):
    project = get_project(request.user, project_id)
    task = get_object_or_404(project.tasks, pk=pk)
    if request.method == 'POST':
        week = week_bounds(task.date.isoformat()).isoformat()
        task.delete()
        messages.success(request, 'Task deleted.')
        return redirect(f'{reverse("board", args=[project.pk])}?week={week}')
    return render(
        request, 'tasks/task_confirm_delete.html', {'project': project, 'task': task}
    )
