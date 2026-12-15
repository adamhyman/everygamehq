"""Each sport's field and the stats recorded in it. The app has the same list in frontend/src/sports.ts; keep them
matching.

A sport's field is (width, length) in its own units, with x across and y from the near end, or None for one with no
field, like piano. Each kind of stat says
whether it has a place on the field, and its outcomes. Adding a sport here is what lets syncing accept its stats.
"""

BASKETBALL = 'basketball'
SOCCER = 'soccer'
PIANO = 'piano'
KARATE = 'karate'
KRAV_MAGA = 'krav_maga'

SPORTS = {
    BASKETBALL: {
        'name': 'Basketball',
        # Before events' titles in calendar apps, for people who choose to.
        'emoji': '🏀',
        # Feet: x from the left sideline, y from the near baseline.
        'field': (50, 94),
        'kinds': {
            # A missed shot with a foul isn't charged as a field goal attempt.
            'shot': {'position': True, 'outcomes': ['made', 'madeFoul', 'missed', 'missedFoul']},
            'free_throw': {'position': False, 'outcomes': ['made', 'missed']},
            # Rebounds saved before offensive and defensive were split have no outcome.
            'rebound': {'position': False, 'outcomes': ['offensive', 'defensive'], 'outcome_required': False},
        },
    },
    # Only people with the multi-sport beta see it, like any sport but basketball.
    SOCCER: {
        'name': 'Soccer',
        'emoji': '⚽',
        # Yards: x from the left touchline, y from the player's own goal line toward the goal they attack.
        # Fields vary in size, especially for younger players; this is a full-size field.
        'field': (75, 120),
        # No stats yet; only practice.
        'kinds': {},
    },
    # Lessons and practice, with teachers as coaches. Only people with the multi-sport beta see it.
    PIANO: {
        'name': 'Piano',
        'emoji': '🎹',
        'field': None,
        # No stats; only practice drills.
        'kinds': {},
    },
    # Only people with the multi-sport beta see it.
    KARATE: {
        'name': 'Karate',
        'emoji': '🥋',
        'field': None,
        # No stats; only practice.
        'kinds': {},
    },
    # Self-defense. Only people with the multi-sport beta see it.
    KRAV_MAGA: {
        'name': 'Krav Maga',
        'emoji': '🥊',
        'field': None,
        # No stats; only practice.
        'kinds': {},
    },
}
