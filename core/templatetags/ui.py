from django import template

register = template.Library()

PALETTE = ['sun', 'rose', 'sky', 'mint', 'lilac', 'sand', 'coral']


@register.filter
def initials(user):
    """'Ahmed Karim' -> 'AK', 'sara' -> 'S'."""
    if not user:
        return '?'
    name = user.get_full_name().strip() if hasattr(user, 'get_full_name') else ''
    source = name or getattr(user, 'username', str(user))
    parts = [p for p in source.replace('_', ' ').replace('.', ' ').split() if p]
    if not parts:
        return '?'
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


@register.filter
def avatar_tone(user):
    """Deterministic avatar colour from the user id, so it never changes."""
    if not user:
        return PALETTE[0]
    raw = getattr(user, 'pk', None) or sum(ord(c) for c in str(user))
    return PALETTE[raw % len(PALETTE)]


@register.filter
def overflow(values, limit):
    """How many items are hidden behind a '+N' chip."""
    try:
        length = len(values)
    except TypeError:
        return 0
    return max(0, length - int(limit))


@register.filter
def percent_of(value, total):
    try:
        total = float(total)
        if not total:
            return 0
        return round(float(value) / total * 100)
    except (TypeError, ValueError):
        return 0
