"""TidyCal API: the bookings behind the Online counseling page.

tidycal_config() returns the token saved on Settings › TidyCal, else the
server's TIDYCAL_API_TOKEN. Requests go to https://tidycal.com/api with the
token as a Bearer header. With a team picked there, the Online counseling page
shows only that team's bookings. TidyCal allows 60 requests a minute per account, so
answers are cached for a short time, keyed by the token, so a new token never
sees the old account's data.
"""
import hashlib
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.cache import cache

from apps.global_config.models import TidyCalSettings

BASE_URL = 'https://tidycal.com/api'
TIMEOUT = (5, 20)  # seconds to connect, seconds to answer


@dataclass(frozen=True)
class TidyCalConfig:
    api_token: str = ''
    source: str = 'none'  # 'saved' (Settings page), 'server' (.env) or 'none'
    team_id: int | None = None
    team_name: str = ''

    @property
    def ready(self):
        return bool(self.api_token)

    @property
    def token_hint(self):
        """The token's last 4 characters, to tell tokens apart without showing one."""
        return self.api_token[-4:] if len(self.api_token) >= 16 else ''

    @property
    def cache_prefix(self):
        return hashlib.sha256(self.api_token.encode()).hexdigest()[:16]


def tidycal_config():
    saved = TidyCalSettings.load()
    if saved is not None:
        return TidyCalConfig(
            api_token=saved.api_token, source='saved',
            team_id=saved.team_id, team_name=saved.team_name,
        )
    token = getattr(settings, 'TIDYCAL_API_TOKEN', '')
    return TidyCalConfig(api_token=token, source='server' if token else 'none')


class TidyCalError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.message = message
        self.status = status


STATUS_MESSAGES = {
    401: 'TidyCal refused the API token. Check it on Settings › TidyCal.',
    403: "This TidyCal token isn't allowed to do that.",
    404: "TidyCal couldn't find that.",
    429: 'TidyCal is busy. Try again in a minute.',
}


def _error_for(response):
    message = STATUS_MESSAGES.get(response.status_code)
    if message:
        return message
    try:
        detail = response.json().get('message')
    except (ValueError, AttributeError):
        detail = None
    if detail:
        return f'TidyCal answered: {detail}'
    return f'TidyCal answered with error {response.status_code}.'


def tidycal_get(cfg, path, params=None):
    """GET a TidyCal API path. Raises TidyCalError with a message for the user."""
    try:
        response = requests.get(
            f'{BASE_URL}{path}',
            params=params or None,
            headers={'Authorization': f'Bearer {cfg.api_token}', 'Accept': 'application/json'},
            timeout=TIMEOUT,
        )
    except requests.Timeout:
        raise TidyCalError('TidyCal took too long to answer.') from None
    except requests.RequestException:
        raise TidyCalError("Couldn't reach TidyCal.") from None
    if response.status_code >= 400:
        raise TidyCalError(_error_for(response), response.status_code)
    try:
        return response.json()
    except ValueError:
        raise TidyCalError("TidyCal's answer couldn't be read.") from None


def cached_get(cfg, path, params=None, *, seconds=60):
    query = urlencode(sorted((params or {}).items()))
    key = f'tidycal:{cfg.cache_prefix}:{path}?{query}'
    data = cache.get(key)
    if data is None:
        data = tidycal_get(cfg, path, params)
        cache.set(key, data, seconds)
    return data


def has_next_page(data):
    """List answers carry next_page_url at the top, or links.next."""
    if data.get('next_page_url'):
        return True
    links = data.get('links')
    return bool(isinstance(links, dict) and links.get('next'))


def account_of(me):
    """The parts of GET /me the CRM shows."""
    vanity = me.get('vanity_path') or ''
    return {
        'name': me.get('name') or '',
        'email': me.get('email') or '',
        'booking_page': f'https://tidycal.com/{vanity}' if vanity else '',
        'picture': me.get('profile_picture_url') or '',
    }


def account(cfg):
    """The TidyCal account behind the token. Cached for 5 minutes."""
    return account_of(cached_get(cfg, '/me', seconds=300))


MAX_TEAM_LIST_PAGES = 5


def teams(cfg):
    """The account's TidyCal teams as [{'id', 'name'}]. Cached for 5 minutes."""
    found = []
    for page in range(1, MAX_TEAM_LIST_PAGES + 1):
        data = cached_get(cfg, '/teams', {'page': page}, seconds=300)
        found += [
            {'id': t.get('id'), 'name': t.get('name') or ''}
            for t in data.get('data') or [] if t.get('id')
        ]
        if not has_next_page(data):
            break
    return sorted(found, key=lambda t: t['name'].lower())


def run_tidycal_test(cfg):
    """Ask TidyCal who the token belongs to. Returns {'ok', 'ms', 'error', 'account'}."""
    started = time.monotonic()
    try:
        me = tidycal_get(cfg, '/me')
    except TidyCalError as exc:
        return {'ok': False, 'ms': _ms(started), 'error': exc.message, 'account': None}
    return {'ok': True, 'ms': _ms(started), 'error': None, 'account': account_of(me)}


def _ms(started):
    return round((time.monotonic() - started) * 1000)
