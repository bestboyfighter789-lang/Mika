"""Turn a day's tasks into positioned blocks for the week grid.

Everything is a percentage of the grid height/width so the template stays
dumb: it only writes inline ``top/height/left/width`` values.

The grid defaults to 08:00–18:00, but the board can pass wider bounds so
out-of-hours tasks are rendered instead of silently clipped or hidden.

No JavaScript anywhere in this file, or in the grid it feeds.
"""

from dataclasses import dataclass

GRID_START_MINUTES = 8 * 60
GRID_END_MINUTES = 18 * 60
MIN_BLOCK_MINUTES = 25


@dataclass
class Block:
    task: object
    top: float
    height: float
    left: float
    width: float
    columns: int


def _minutes(value):
    return value.hour * 60 + value.minute


def board_bounds(tasks):
    """Return start/end minutes covering the default grid and every task."""
    start = GRID_START_MINUTES
    end = GRID_END_MINUTES
    for task in tasks:
        start = min(start, _minutes(task.start_time))
        end = max(end, _minutes(task.end_time))
    return start, end


def layout_day(tasks, start_minutes=GRID_START_MINUTES, end_minutes=GRID_END_MINUTES):
    """Return blocks laid out side by side when tasks overlap in time."""
    grid_minutes = end_minutes - start_minutes
    if grid_minutes <= 0:
        return []

    items = []
    for task in tasks:
        start = max(start_minutes, _minutes(task.start_time))
        end = min(end_minutes, _minutes(task.end_time))
        if end <= start_minutes or start >= end_minutes:
            continue
        if end - start < MIN_BLOCK_MINUTES:
            end = min(start + MIN_BLOCK_MINUTES, end_minutes)
        items.append({'task': task, 'start': start, 'end': end})

    items.sort(key=lambda item: (item['start'], -item['end']))

    for cluster in _clusters(items):
        _assign_columns(cluster)

    blocks = []
    for item in items:
        width = 100 / item['columns']
        blocks.append(
            Block(
                task=item['task'],
                top=round((item['start'] - start_minutes) / grid_minutes * 100, 4),
                height=round(
                    (item['end'] - item['start']) / grid_minutes * 100, 4
                ),
                left=round(item['col'] * width, 4),
                width=round(width, 4),
                columns=item['columns'],
            )
        )
    return blocks


def _clusters(items):
    """Group items whose time ranges touch or overlap."""
    clusters = []
    current = []
    current_end = None
    for item in items:
        if current and item['start'] >= current_end:
            clusters.append(current)
            current = []
            current_end = None
        current.append(item)
        current_end = item['end'] if current_end is None else max(current_end, item['end'])
    if current:
        clusters.append(current)
    return clusters


def _assign_columns(cluster):
    """Greedy packing: first column that is free at this start time."""
    column_ends = []
    for item in cluster:
        for index, column_end in enumerate(column_ends):
            if item['start'] >= column_end:
                column_ends[index] = item['end']
                item['col'] = index
                break
        else:
            item['col'] = len(column_ends)
            column_ends.append(item['end'])
    for item in cluster:
        item['columns'] = len(column_ends)


def hour_marks(start_minutes=GRID_START_MINUTES, end_minutes=GRID_END_MINUTES):
    """Labels for the time gutter, covering the visible grid."""
    grid_minutes = end_minutes - start_minutes
    if grid_minutes <= 0:
        return []

    first_hour = (start_minutes + 59) // 60
    last_hour = end_minutes // 60
    marks = []
    for hour in range(first_hour, last_hour + 1):
        marks.append(
            {
                'label': f'{hour:02d}:00',
                'top': (hour * 60 - start_minutes) / grid_minutes * 100,
            }
        )
    return marks
