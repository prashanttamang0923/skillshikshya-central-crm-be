"""Online counseling: TidyCal bookings, each with the CRM lead it belongs to.

Bookings are read from TidyCal (see apps/global_config/tidycal.py) and never
stored. A booking is matched to a lead the user can see by email, else by
phone number (the same matching as phone-match).

With a team picked on Settings › TidyCal, only that team's bookings show.
TidyCal's team list takes no date filter or sort order, so the whole list is
read (cached for a short time) and split into upcoming, past and cancelled
here.
"""
import re
from datetime import timedelta

from django.core.cache import cache
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.global_config.filters import LeadBranchFilterBackend
from apps.global_config.tidycal import cached_get, has_next_page, tidycal_get
from apps.lead.models import Lead
from apps.lead.phones import MIN_DIGITS, phone_key, phone_matches

VIEWS = ('upcoming', 'past', 'cancelled')
# A booking still going on counts as upcoming; no session is longer than this.
LONGEST_SESSION = timedelta(hours=8)
MAX_TYPE_PAGES = 10
SUMMARY_PAGES = 3
# A team's bookings: up to this many TidyCal pages of 100, cached this long.
MAX_TEAM_PAGES = 20
TEAM_CACHE_SECONDS = 90
TEAM_PAGE_SIZE = 50
TEAM_PAGE = re.compile(r'^(https://tidycal\.com/team/[^/]+)/')


def _text(value):
    """TidyCal answers are text, numbers or lists of text; contact fields may be null."""
    if value is None:
        return ''
    if isinstance(value, (list, tuple)):
        return ', '.join(t for t in (_text(v) for v in value) if t)
    return str(value).strip()


def _iso(moment):
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def booking_types(cfg):
    """Every booking type (the team's, with a team picked), by id. Cached for 5 minutes."""
    path = f'/teams/{cfg.team_id}/booking-types' if cfg.team_id else '/booking-types'
    types = {}
    for page in range(1, MAX_TYPE_PAGES + 1):
        data = cached_get(cfg, path, {'page': page}, seconds=300)
        for item in data.get('data') or []:
            types[item.get('id')] = item
        if not has_next_page(data):
            break
    return types


def booking_type_row(item):
    price = item.get('price')
    return {
        'id': item.get('id'),
        'title': item.get('title') or '',
        'duration_minutes': item.get('duration_minutes'),
        'price': float(price) if price not in (None, '') else None,
        'currency_code': item.get('currency_code') or '',
        'url': item.get('booking_page_url') or item.get('url') or '',
        'private': bool(item.get('private')),
        'disabled': bool(item.get('disabled_at')),
    }


def _fetch(cfg, view, page):
    """One TidyCal page of bookings for this view (100 per page).

    The time filters are whole minutes, so the cache serves a page and the
    pages after it from the same moment.
    """
    now = timezone.now().replace(second=0, microsecond=0)
    params = {'page': page, 'include_teams': 'true'}
    if view == 'upcoming':
        params.update(starts_at=_iso(now - LONGEST_SESSION), order_by='starts_at asc')
    elif view == 'past':
        params.update(ends_at=_iso(now), order_by='starts_at desc')
    else:
        params.update(cancelled='true', order_by='cancelled_at desc')
    return cached_get(cfg, '/bookings', params, seconds=60)


def _status(booking, now):
    if booking.get('cancelled_at'):
        return 'cancelled'
    starts, ends = booking['_starts'], booking['_ends']
    if starts and ends and starts <= now < ends:
        return 'live'
    if starts and starts > now:
        return 'upcoming'
    return 'done'


def _keep(view, booking, now):
    if view == 'cancelled':
        return bool(booking.get('cancelled_at'))
    if booking.get('cancelled_at'):
        return False
    if view == 'upcoming':
        return booking['_ends'] is None or booking['_ends'] > now
    return True


def team_page(cfg):
    """The team's TidyCal page, from its booking types' links (tidycal.com/team/<name>/...)."""
    for item in booking_types(cfg).values():
        found = TEAM_PAGE.match(item.get('booking_page_url') or item.get('url') or '')
        if found:
            return found.group(1)
    return ''


def _team_bookings(cfg):
    """Every booking of the picked team, read page by page and cached."""
    key = f'tidycal:{cfg.cache_prefix}:team:{cfg.team_id}:bookings'
    rows = cache.get(key)
    if rows is None:
        rows = []
        for page in range(1, MAX_TEAM_PAGES + 1):
            data = tidycal_get(cfg, f'/teams/{cfg.team_id}/bookings', {'page': page})
            rows += data.get('data') or []
            if not has_next_page(data):
                break
        cache.set(key, rows, TEAM_CACHE_SECONDS)
    return _parse([dict(row) for row in rows])


def _team_view(cfg, view, now):
    """The team's bookings for one view, in the same order as the TidyCal views."""
    def upcoming(b):
        if b['_ends']:
            return b['_ends'] > now
        return b['_starts'] is not None and b['_starts'] > now - LONGEST_SESSION

    bookings = _team_bookings(cfg)
    if view == 'cancelled':
        rows = [b for b in bookings if b.get('cancelled_at')]
        return sorted(rows, key=lambda b: b.get('cancelled_at') or '', reverse=True)
    rows = [b for b in bookings if not b.get('cancelled_at') and upcoming(b) == (view == 'upcoming')]
    return sorted(
        rows, key=lambda b: b['_starts'] or now, reverse=view == 'past',
    )


def _types_if_needed(cfg, bookings):
    """TidyCal puts the booking type on each booking; look types up only if one lacks it."""
    if all(isinstance(b.get('booking_type'), dict) for b in bookings):
        return {}
    return booking_types(cfg)


def _lead_finder(request, bookings):
    """A function booking -> lead dict or None, for leads this user can see."""
    emails = {_text((b.get('contact') or {}).get('email')).lower() for b in bookings} - {''}
    phones = [_text((b.get('contact') or {}).get('phone_number')) for b in bookings]
    visible = LeadBranchFilterBackend().filter_queryset(
        request, Lead.objects.filter(is_deleted=False), view=None,
    )
    by_email, by_phone = {}, {}
    if emails:
        found = (
            visible.annotate(email_lower=Lower('email'))
            .filter(email_lower__in=emails)
            .select_related('branch')
            .order_by('created_at')
        )
        for lead in found:
            by_email[lead.email_lower] = lead
    if any(len(phone_key(p)) >= MIN_DIGITS for p in phones):
        found = visible.filter(
            pk__in=phone_matches(*phones).values('pk'),
        ).select_related('branch').order_by('created_at')
        for lead in found:
            for number in (lead.phone, lead.secondary_phone):
                if number:
                    by_phone[phone_key(number)] = lead

    def find(booking):
        contact = booking.get('contact') or {}
        lead = by_email.get(_text(contact.get('email')).lower())
        if lead is None:
            key = phone_key(_text(contact.get('phone_number')))
            lead = by_phone.get(key) if len(key) >= MIN_DIGITS else None
        if lead is None:
            return None
        return {
            'id': lead.pk,
            'reference_number': lead.reference_number,
            'name': lead.display_name,
            'branch_name': lead.branch.name if lead.branch_id else '',
        }

    return find


def _row(booking, types, find_lead, now):
    contact = booking.get('contact') or {}
    starts, ends = booking['_starts'], booking['_ends']
    embedded = booking.get('booking_type')
    kind = types.get(booking.get('booking_type_id')) or (embedded if isinstance(embedded, dict) else None)
    return {
        'id': booking.get('id'),
        'status': _status(booking, now),
        'starts_at': booking.get('starts_at'),
        'ends_at': booking.get('ends_at'),
        'duration_minutes': round((ends - starts).total_seconds() / 60) if starts and ends else None,
        'timezone': booking.get('timezone') or '',
        'booking_type': booking_type_row(kind) if kind else None,
        'name': _text(contact.get('name')),
        'email': _text(contact.get('email')),
        'phone': _text(contact.get('phone_number')),
        'meeting_url': booking.get('meeting_url') or '',
        'questions': [
            {'question': _text(q.get('question')), 'answer': _text(q.get('answer'))}
            for q in booking.get('questions') or []
            if _text(q.get('answer'))
        ],
        'hosts': [h.get('name') for h in booking.get('hosts') or [] if h.get('name')],
        'cancelled_at': booking.get('cancelled_at'),
        'created_at': booking.get('created_at'),
        'lead': find_lead(booking),
    }


def _parse(bookings):
    for booking in bookings:
        booking['_starts'] = parse_datetime(booking.get('starts_at') or '')
        booking['_ends'] = parse_datetime(booking.get('ends_at') or '')
    return bookings


def bookings_page(cfg, request, view, page):
    """{'results', 'page', 'has_next'} for the Online counseling list."""
    now = timezone.now()
    if cfg.team_id:
        rows = _team_view(cfg, view, now)
        start = (page - 1) * TEAM_PAGE_SIZE
        bookings = rows[start:start + TEAM_PAGE_SIZE]
        has_next = len(rows) > start + TEAM_PAGE_SIZE
    else:
        data = _fetch(cfg, view, page)
        bookings = [b for b in _parse(list(data.get('data') or [])) if _keep(view, b, now)]
        has_next = has_next_page(data)
    types = _types_if_needed(cfg, bookings)
    find_lead = _lead_finder(request, bookings)
    return {
        'results': [_row(b, types, find_lead, now) for b in bookings],
        'page': page,
        'has_next': has_next,
    }


def summary(cfg, request):
    """Counts for the top of the page, from the upcoming bookings."""
    now = timezone.now()
    today = timezone.localdate()
    week_end = today + timedelta(days=7)
    upcoming = []
    more = False
    if cfg.team_id:
        upcoming = _team_view(cfg, 'upcoming', now)
    else:
        for page in range(1, SUMMARY_PAGES + 1):
            data = _fetch(cfg, 'upcoming', page)
            upcoming += [b for b in _parse(list(data.get('data') or [])) if _keep('upcoming', b, now)]
            more = has_next_page(data)
            if not more:
                break
    find_lead = _lead_finder(request, upcoming)

    def local_day(booking):
        return timezone.localtime(booking['_starts']).date() if booking['_starts'] else None

    next_one = next((b for b in upcoming if b['_starts'] and b['_starts'] > now), None)
    types = _types_if_needed(cfg, [next_one]) if next_one else {}
    return {
        'today': sum(1 for b in upcoming if local_day(b) == today),
        'next_7_days': sum(1 for b in upcoming if local_day(b) and local_day(b) < week_end),
        'upcoming': len(upcoming),
        'upcoming_more': more,
        'no_lead': sum(1 for b in upcoming if find_lead(b) is None),
        'live': sum(1 for b in upcoming if _status(b, now) == 'live'),
        'next': _row(next_one, types, find_lead, now) if next_one else None,
    }
