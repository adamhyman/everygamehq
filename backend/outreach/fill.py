"""Fill-ins in a coach's message, like "Hi {first name}, it would be great if {player} can come!", which each person
gets with their own names in it.

{first name} is whoever gets it: a parent, or an adult player. {player} is the first names of their children it's for
("Kim and Lee"), or for an adult player, "you". The event ones are for an invite."""

import re

from accounts.notify import page
from scheduling.times import clock

FILL_IN = re.compile(r'\{([^{}]*)\}')
PERSON = {'first name', 'player'}
EVENT = {'event link', 'event day', 'event time'}


def key(name):
    return ' '.join(name.lower().split())


def check(text, event):
    """Raises ValueError for a fill-in there isn't, or an event's without one, in a way a coach can fix."""
    for m in FILL_IN.finditer(text):
        name = key(m[1])
        if name in EVENT and event is None:
            raise ValueError(f'{{{m[1]}}} needs an event: choose one to invite them to, or take it out.')
        if name not in PERSON | EVENT:
            raise ValueError(
                f"There's no fill-in called {{{m[1]}}}. Use {{first name}}, {{player}}, {{event link}}, {{event day}}, "
                'or {event time}.'
            )


def joined(names):
    """Like "Kim", "Kim and Lee", or "Kim, Lee, and Max"."""
    if len(names) <= 2:
        return ' and '.join(names)
    return f'{", ".join(names[:-1])}, and {names[-1]}'


def person_values(person, players):
    """The fill-ins for one person, for these of their players."""
    if [p.pk for p in players] == [person.pk]:
        player = 'you'
    else:
        names = [p.first_name for p in players if p.first_name]
        player = joined(names) if names else 'your children' if len(players) > 1 else 'your child'
    return {'first name': person.first_name or 'there', 'player': player}


def event_values(event):
    if event is None:
        return {}
    return {
        'event link': page(event.page_path()) or event.page_path(),
        'event day': f'{event.date:%A, %B} {event.date.day}',
        'event time': f'{clock(event.start)} to {clock(event.end)}',
    }


def fill(text, values):
    """The text with each fill-in replaced. Ones that aren't fill-ins are left as they are."""
    return FILL_IN.sub(lambda m: values.get(key(m[1]), m[0]), text)
