"""Suggested travel times between a coach's locations: Google Maps' driving time between their addresses, through the
Routes API, when GOOGLE_MAPS_API_KEY is set. Coaches see them as suggestions; only the times they save count (see
scheduling/travel.py). Each pair of addresses is asked about once and kept as a TravelEstimate."""

import json
import logging
import math
import urllib.error
import urllib.request

from django.conf import settings

from .models import TravelEstimate
from .travel import MAX_TRAVEL

logger = logging.getLogger(__name__)

URL = 'https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix'
# Google takes at most 50 addresses in one request, origins and destinations together.
MAX_DESTINATIONS = 49


def available():
    return bool(settings.GOOGLE_MAPS_API_KEY)


def address_key(address):
    """An address as estimates are kept by: lowercase, with spaces evened out. Blank for no address."""
    return ' '.join((address or '').lower().split())


def rounded(seconds):
    """Google's driving seconds as a suggested travel time: a quarter more for traffic, since Google's is without it,
    rounded up to 5-minute steps, at least 5. None when it's longer than a travel time can be. Estimates keep Google's seconds, so a change here applies to all of them."""
    minutes = max(5, math.ceil(seconds * 1.25 / 60 / 5) * 5)
    return minutes if minutes <= MAX_TRAVEL else None


def driving_times(origin, destinations):
    """{index in destinations: seconds, or None when there's no route} from origin to each of destinations, driving,
    without traffic (the cheapest kind). Destinations Google had trouble with are left out, so they're asked about
    again later. Raises OSError when the request fails."""
    body = {
        'origins': [{'waypoint': {'address': origin}}],
        'destinations': [{'waypoint': {'address': d}} for d in destinations],
        'travelMode': 'DRIVE',
        'routingPreference': 'TRAFFIC_UNAWARE',
    }
    request = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        headers={
            'Content-Type': 'application/json',
            'X-Goog-Api-Key': settings.GOOGLE_MAPS_API_KEY,
            # Without status, every element looks fine.
            'X-Goog-FieldMask': 'originIndex,destinationIndex,duration,status,condition',
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            elements = json.load(response)
    except urllib.error.HTTPError as e:
        raise OSError(f'Google Maps refused the request: {e.read().decode(errors="replace")}') from e
    found = {}
    for element in elements:
        index = element.get('destinationIndex', 0)
        if element.get('condition') == 'ROUTE_EXISTS' and 'duration' in element:
            found[index] = float(element['duration'].rstrip('s'))
        elif element.get('condition') == 'ROUTE_NOT_FOUND':
            found[index] = None
    return found


def estimates(addresses):
    """{(a, b): Google's driving seconds, or None for no route} for every pair of these address keys, a < b: the ones
    kept, plus any Google hasn't been asked about yet, asked now. A failed request leaves those pairs out."""
    addresses = sorted(set(a for a in addresses if a))
    pairs = {(a, b) for i, a in enumerate(addresses) for b in addresses[i + 1:]}
    known = {
        (e.origin, e.destination): e.seconds
        for e in TravelEstimate.objects.filter(origin__in=addresses, destination__in=addresses)
    }
    missing = sorted(pairs - known.keys())
    if missing and available():
        by_origin = {}
        for a, b in missing:
            by_origin.setdefault(a, []).append(b)
        for origin, destinations in by_origin.items():
            for start in range(0, len(destinations), MAX_DESTINATIONS):
                batch = destinations[start:start + MAX_DESTINATIONS]
                try:
                    times = driving_times(origin, batch)
                except OSError as e:
                    logger.warning('No travel time suggestions from Google Maps: %s', e)
                    return {pair: seconds for pair, seconds in known.items() if pair in pairs}
                for index, seconds in times.items():
                    seconds = None if seconds is None else round(seconds)
                    TravelEstimate.objects.get_or_create(
                        origin=origin, destination=batch[index], defaults={'seconds': seconds}
                    )
                    known[(origin, batch[index])] = seconds
    return {pair: seconds for pair, seconds in known.items() if pair in pairs}


def suggestions(locations):
    """[[locationId, locationId, minutes]] for each pair of these locations Google Maps has a driving time for, the
    smaller id first, like saved travel times, with minutes as rounded() suggests. Locations without an address are
    left out."""
    keyed = [(location, address_key(location.address)) for location in locations]
    times = estimates(key for _, key in keyed)
    found = []
    for i, (a, key_a) in enumerate(keyed):
        for b, key_b in keyed[i + 1:]:
            # Two locations at the same address take no time to get between, so there's nothing to suggest.
            if not key_a or not key_b or key_a == key_b:
                continue
            seconds = times.get((min(key_a, key_b), max(key_a, key_b)))
            minutes = None if seconds is None else rounded(seconds)
            if minutes is not None:
                found.append([min(a.id, b.id), max(a.id, b.id), minutes])
    return sorted(found)
