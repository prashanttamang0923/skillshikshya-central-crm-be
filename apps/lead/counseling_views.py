"""Online counseling page: TidyCal bookings and booking types.

Anyone who can see leads can see this page. The bookings come from the one
TidyCal account set on Settings › TidyCal.
"""
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.global_config.permissions import reads
from apps.global_config.tidycal import TidyCalError, account, tidycal_config
from apps.lead import counseling

NOT_SET_UP = 'TidyCal is not set up. An admin adds the API token on Settings › TidyCal.'


def _tidycal_error(exc):
    return Response({'detail': exc.message}, status=status.HTTP_502_BAD_GATEWAY)


@api_view(['GET'])
@permission_classes([reads('lead.view_lead')])
def counseling_summary(request):
    """Whether TidyCal is set up, the account, and counts of upcoming bookings."""
    cfg = tidycal_config()
    if not cfg.ready:
        return Response({'ready': False, 'account': None, 'counts': None})
    try:
        return Response({
            'ready': True,
            'account': account(cfg),
            'counts': counseling.summary(cfg, request),
        })
    except TidyCalError as exc:
        return _tidycal_error(exc)


@api_view(['GET'])
@permission_classes([reads('lead.view_lead')])
def counseling_bookings(request):
    """?view=upcoming|past|cancelled&page=N. Up to 100 bookings a page."""
    cfg = tidycal_config()
    if not cfg.ready:
        return Response({'detail': NOT_SET_UP}, status=status.HTTP_400_BAD_REQUEST)
    view = request.query_params.get('view', 'upcoming')
    if view not in counseling.VIEWS:
        return Response(
            {'view': ['Use upcoming, past or cancelled.']}, status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        page = max(1, min(int(request.query_params.get('page', 1)), 1000))
    except ValueError:
        page = 1
    try:
        return Response(counseling.bookings_page(cfg, request, view, page))
    except TidyCalError as exc:
        return _tidycal_error(exc)


@api_view(['GET'])
@permission_classes([reads('lead.view_lead')])
def counseling_booking_types(request):
    """The account's booking types: the links people book through."""
    cfg = tidycal_config()
    if not cfg.ready:
        return Response({'detail': NOT_SET_UP}, status=status.HTTP_400_BAD_REQUEST)
    try:
        types = counseling.booking_types(cfg)
    except TidyCalError as exc:
        return _tidycal_error(exc)
    rows = [counseling.booking_type_row(t) for t in types.values()]
    rows.sort(key=lambda r: (r['disabled'], r['title'].lower()))
    return Response({'results': rows})
