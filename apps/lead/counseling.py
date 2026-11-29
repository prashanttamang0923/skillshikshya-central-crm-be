"""Online counseling: TidyCal bookings, each with the CRM lead it belongs to.

Bookings are read from TidyCal (see apps/global_config/tidycal.py) and never
stored. A booking is matched to a lead the user can see by email, else by
phone number (the same matching as phone-match).
"""
from datetime import timedelta

from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.global_config.filters import LeadBranchFilterBackend
from apps.global_config.tidycal import cached_get, has_next_page
from apps.lead.models import Lead
from apps.lead.phones import MIN_DIGITS, phone_key, phone_matches

VIEWS = ('upcoming', 'past', 'cancelled')
# A booking still going on counts as upcoming; no session is longer than this.
LONGEST_SESSION = timedelta(hours=8)
MAX_TYPE_PAGES = 10
SUMMARY_PAGES = 3


def _iso(moment):
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def booking_types(cfg):
    """Every booking type, by id. Cached for 5 minutes."""
    types = {}
    for page in range(1, MAX_TYPE_PAGES + 1):
        data = cached_get(cfg, '/booking-types', {'page': page}, seconds=300)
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
        'url': item.get('url') or '',
        'private': bool(item.get('private')),
        'disabled': bool(item.get('disabled_at')),
    }


def _fetch(cfg, view, page):
    """One TidyCal page of bookings for this view (100 per page).

    The time filters are whole minutes, so the cache serves a page and the
    pages after it from the same moment.
    """
    now = timezone.now().replace(second=0, microsecond=0)
    params = {'page': page, 'include_teams': 1}
    if view == 'upcoming':
        params.update(starts_at=_iso(now - LONGEST_SESSION), order_by='starts_at asc')
    elif view == 'past':
        params.update(ends_at=_iso(now), order_by='starts_at desc')
    else:
        params.update(cancelled=1, order_by='cancelled_at desc')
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


def _lead_finder(request, bookings):
    """A function booking -> lead dict or None, for leads this user can see."""
    emails = {
        (b.get('contact') or {}).get('email', '').strip().lower()
        for b in bookings
    } - {''}
    phones = [(b.get('contact') or {}).get('phone_number') or '' for b in bookings]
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
        lead = by_email.get((contact.get('email') or '').strip().lower())
        if lead is None:
            key = phone_key(contact.get('phone_number') or '')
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
    kind = types.get(booking.get('booking_type_id')) or booking.get('booking_type')
    return {
        'id': booking.get('id'),
        'status': _status(booking, now),
        'starts_at': booking.get('starts_at'),
        'ends_at': booking.get('ends_at'),
        'duration_minutes': round((ends - starts).total_seconds() / 60) if starts and ends else None,
        'timezone': booking.get('timezone') or '',
        'booking_type': booking_type_row(kind) if kind else None,
        'name': (contact.get('name') or '').strip(),
        'email': (contact.get('email') or '').strip(),
        'phone': (contact.get('phone_number') or '').strip(),
        'meeting_url': booking.get('meeting_url') or '',
        'questions': [
            {'question': q.get('question') or '', 'answer': q.get('answer') or ''}
            for q in booking.get('questions') or []
            if (q.get('answer') or '').strip()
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
    data = _fetch(cfg, view, page)
    bookings = [b for b in _parse(list(data.get('data') or [])) if _keep(view, b, now)]
    types = booking_types(cfg) if bookings else {}
    find_lead = _lead_finder(request, bookings)
    return {
        'results': [_row(b, types, find_lead, now) for b in bookings],
        'page': page,
        'has_next': has_next_page(data),
    }


def summary(cfg, request):
    """Counts for the top of the page, from the upcoming bookings."""
    now = timezone.now()
    today = timezone.localdate()
    week_end = today + timedelta(days=7)
    upcoming = []
    more = False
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
    types = booking_types(cfg) if next_one else {}
    return {
        'today': sum(1 for b in upcoming if local_day(b) == today),
        'next_7_days': sum(1 for b in upcoming if local_day(b) and local_day(b) < week_end),
        'upcoming': len(upcoming),
        'upcoming_more': more,
        'no_lead': sum(1 for b in upcoming if find_lead(b) is None),
        'live': sum(1 for b in upcoming if _status(b, now) == 'live'),
        'next': _row(next_one, types, find_lead, now) if next_one else None,
    }
