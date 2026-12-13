"""Address suggestions as people type where something is, like a coach's location or a team event's place, from
Google Maps (Places API, the new one) when GOOGLE_MAPS_API_KEY is set. Calls go through here, so the key stays on the
server. Typing and picking one share a session token from the website: Google then bills the typing and the address
picked as one lookup. Suggestions favor places near where someone already is: the map point of their latest location
picked this way."""

import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .directions import available
from .models import CoachLocation

logger = logging.getLogger(__name__)

AUTOCOMPLETE_URL = 'https://places.googleapis.com/v1/places:autocomplete'
DETAILS_URL = 'https://places.googleapis.com/v1/places/'
# Google's session tokens: URL-safe, at most 36 characters, like a UUID.
SESSION = re.compile(r'[A-Za-z0-9_-]{1,36}')
PLACE_ID = re.compile(r'[A-Za-z0-9_-]{1,300}')
# How far around someone's latest location suggestions are favored, in meters: the most Google takes.
NEARBY = 50000


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def google(request):
    """Google's answer to a request, as JSON. Raises OSError when it fails."""
    request.add_header('X-Goog-Api-Key', settings.GOOGLE_MAPS_API_KEY)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        raise OSError(f'Google Maps refused the request: {e.read().decode(errors="replace")}') from e


def session_of(request):
    session = request.query_params.get('session', '')
    return session if SESSION.fullmatch(session) else ''


def near(user, organization_id=None):
    """The map point suggestions favor: an organization's latest location with one, when one of its admins is adding
    a location for it; otherwise the person's own, then the latest at an organization they work for. None when none of
    them has one."""
    mapped = CoachLocation.objects.filter(latitude__isnull=False, longitude__isnull=False, archived=False)
    mapped = mapped.order_by('-created_at', '-id')
    found = None
    if organization_id and organization_id.isdigit():
        found = mapped.filter(
            organization_id=organization_id, organization__staff__user=user, organization__staff__role='admin'
        ).first()
    found = found or mapped.filter(coach=user).first() or mapped.filter(organization__staff__user=user).first()
    return (found.latitude, found.longitude) if found else None


@api_view(['GET'])
def autocomplete(request):
    """?input=<what they've typed>&session=<token>&region=<like US>&organization=<id>: {available, suggestions}, up to
    five places or addresses that match, each {placeId, text, main, secondary}: text is the whole thing, main its name
    or street address, and secondary the rest, or null. Places near the person's locations come first (see near), or
    with none of those, places in region, their country from their browser. organization is the one they're adding a
    location for, if any. available is false when the server has no Google Maps key, and then there are none. Fewer
    than 3 letters gets none."""
    text = request.query_params.get('input', '').strip()[:200]
    if not available() or len(text) < 3:
        return Response({'available': available(), 'suggestions': []})
    body = {'input': text, 'languageCode': 'en'}
    if session := session_of(request):
        body['sessionToken'] = session
    if point := near(request.user, request.query_params.get('organization')):
        body['locationBias'] = {'circle': {'center': {'latitude': point[0], 'longitude': point[1]}, 'radius': NEARBY}}
    elif re.fullmatch(r'[A-Za-z]{2}', region := request.query_params.get('region', '')):
        body['regionCode'] = region.lower()
    try:
        found = google(urllib.request.Request(
            AUTOCOMPLETE_URL, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'},
        ))
    except OSError as e:
        logger.warning('No address suggestions from Google Maps: %s', e)
        return Response({'available': True, 'suggestions': []})
    suggestions = []
    for item in found.get('suggestions', []):
        place = item.get('placePrediction')
        if not place or not place.get('placeId'):
            continue
        shape = place.get('structuredFormat', {})
        suggestions.append({
            'placeId': place['placeId'],
            'text': place.get('text', {}).get('text', ''),
            'main': shape.get('mainText', {}).get('text') or place.get('text', {}).get('text', ''),
            'secondary': shape.get('secondaryText', {}).get('text'),
        })
    return Response({'available': True, 'suggestions': suggestions})


@api_view(['GET'])
def place(request, place_id):
    """?session=<token>: {address, latitude, longitude}, the full address of a place they picked from the suggestions
    and where it is on the map, which ends the session. Save the map point with the address (see
    views.set_address)."""
    if not available():
        return error("Address suggestions aren't turned on.", status.HTTP_404_NOT_FOUND)
    if not PLACE_ID.fullmatch(place_id):
        return error('No such place.', status.HTTP_404_NOT_FOUND)
    query = f'?{urllib.parse.urlencode({"sessionToken": session})}' if (session := session_of(request)) else ''
    try:
        found = google(urllib.request.Request(
            DETAILS_URL + place_id + query, headers={'X-Goog-FieldMask': 'formattedAddress,location'},
        ))
    except OSError as e:
        logger.warning('No address from Google Maps: %s', e)
        return error("Couldn't get that address from Google Maps. Type it in instead.", status.HTTP_502_BAD_GATEWAY)
    point = found.get('location', {})
    return Response({
        'address': found.get('formattedAddress', ''),
        'latitude': point.get('latitude'),
        'longitude': point.get('longitude'),
    })
