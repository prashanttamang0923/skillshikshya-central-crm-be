from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.crypto import constant_time_compare
from django.utils.encoding import force_bytes
from django.utils.http import base36_to_int, urlsafe_base64_encode
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

INVITE_DAYS = 7


class InviteTokenGenerator(PasswordResetTokenGenerator):
    """The link in an invite: works for INVITE_DAYS, until the invite is accepted
    or the email changes."""

    key_salt = 'apps.account.tokens.InviteTokenGenerator'

    def _make_hash_value(self, user, timestamp):
        return f'{user.pk}{user.password}{user.email}{user.email_verified}{timestamp}'

    def check_token(self, user, token):
        # PasswordResetTokenGenerator.check_token, with the invite's own lifetime.
        if not (user and token):
            return False
        try:
            ts = base36_to_int(token.split('-')[0])
        except ValueError:
            return False
        if not any(
            constant_time_compare(self._make_token_with_timestamp(user, ts, secret), token)
            for secret in [self.secret, *self.secret_fallbacks]
        ):
            return False
        return self._num_seconds(self._now()) - ts <= INVITE_DAYS * 24 * 60 * 60


invite_tokens = InviteTokenGenerator()


def invite_link(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return f'{settings.FRONTEND_URL}/accept-invite?uid={uid}&token={invite_tokens.make_token(user)}'


def set_auth_cookies(response, access=None, refresh=None):
    """Put the sign-in tokens in httpOnly cookies, Secure unless AUTH_COOKIE_SECURE is off."""
    for name, value in (('access_token', access), ('refresh_token', refresh)):
        if value:
            response.set_cookie(
                name, str(value),
                httponly=True, samesite='Lax', path='/', secure=settings.AUTH_COOKIE_SECURE,
            )


def sign_out_everywhere(user):
    """Blacklist every refresh token the user holds, so no device can stay signed in.

    Access tokens stop working too: they carry a digest of the password they
    were made with (SIMPLE_JWT CHECK_REVOKE_TOKEN).
    """
    for token in OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True):
        BlacklistedToken.objects.get_or_create(token=token)
