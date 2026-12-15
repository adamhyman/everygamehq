// Each sport's field and the stats recorded in it. The server has the same list in backend/tracker/sports.py; keep
// them matching.
//
// A sport's field is [width, length] in its own units, with x across and y from the near end, or null for one with no
// field, like piano. Each kind of stat says
// whether it has a place on the field, and its outcomes.

export type Sport = 'basketball' | 'soccer' | 'piano' | 'karate' | 'krav_maga';

export type StatKind = { position: boolean; outcomes: string[]; outcomeRequired?: boolean };

export const SPORTS: Record<Sport, { name: string; emoji: string; field: [number, number] | null; kinds: Record<string, StatKind> }> = {
  basketball: {
    name: 'Basketball',
    // Before events' titles in calendar apps, for people who choose to.
    emoji: '🏀',
    // Feet: x from the left sideline, y from the near baseline.
    field: [50, 94],
    kinds: {
      // A missed shot with a foul isn't charged as a field goal attempt.
      shot: { position: true, outcomes: ['made', 'madeFoul', 'missed', 'missedFoul'] },
      free_throw: { position: false, outcomes: ['made', 'missed'] },
      // Rebounds saved before offensive and defensive were split have no outcome.
      rebound: { position: false, outcomes: ['offensive', 'defensive'], outcomeRequired: false },
    },
  },
  // Only people with the multi-sport beta see it, like any sport but basketball.
  soccer: {
    name: 'Soccer',
    emoji: '⚽',
    // Yards: x from the left touchline, y from the player's own goal line toward the goal they attack.
    // Fields vary in size, especially for younger players; this is a full-size field.
    field: [75, 120],
    // No stats yet; only practice.
    kinds: {},
  },
  // Lessons and practice, with teachers as coaches. Only people with the multi-sport beta see it.
  piano: {
    name: 'Piano',
    emoji: '🎹',
    field: null,
    // No stats; only practice drills.
    kinds: {},
  },
  // Only people with the multi-sport beta see it.
  karate: {
    name: 'Karate',
    emoji: '🥋',
    field: null,
    // No stats; only practice.
    kinds: {},
  },
  // Self-defense. Only people with the multi-sport beta see it.
  krav_maga: {
    name: 'Krav Maga',
    emoji: '🥊',
    field: null,
    // No stats; only practice.
    kinds: {},
  },
};
