// The colors on calendars: the usual ones for light and dark mode, and the ones each person picks in their calendar's
// Settings, which are saved to their account (see the server's accounts/profiles.py:parse_calendar_colors).
import { createContext, useContext } from 'react';

import { DARK_THEME, useTheme } from '../theme';

// Days someone isn't available, days a coach is, events people sign up for, team events, and on a coach's calendar,
// events they or their children signed up for. Only coaches have available and signedUp.
export type CalendarColorKey = 'notAvailable' | 'available' | 'event' | 'teamEvent' | 'signedUp';
export type EventColorKey = 'event' | 'teamEvent' | 'signedUp';
export type ColorMode = 'light' | 'dark';
export type CalendarColorSet = Record<CalendarColorKey, string>;
// What someone picked. Anything left out uses the usual color.
export type CalendarColors = Partial<Record<ColorMode, Partial<CalendarColorSet>>>;

// Not available is the page's background. Dark mode's events are brighter, so they stand out on it.
export const USUAL_CALENDAR_COLORS: Record<ColorMode, CalendarColorSet> = {
  light: { notAvailable: '#f8f9fa', available: '#d3f9d8', event: '#f08c00', teamEvent: '#1971c2', signedUp: '#fcc419' },
  dark: { notAvailable: '#121416', available: '#d3f9d8', event: '#fab005', teamEvent: '#4dabf7', signedUp: '#ffe066' },
};

// The picked colors, changing them, and why saving them didn't work. Without a provider (see ColorSettings.tsx),
// calendars use the usual colors.
export const CalendarColorsContext = createContext<{
  picked: CalendarColors;
  change?: (colors: CalendarColors) => void;
  error?: string | null;
}>({ picked: {} });

/** Whether the website or app is in dark mode. */
export function useColorMode(): ColorMode {
  return useTheme().t === DARK_THEME.t ? 'dark' : 'light';
}

/** The calendar's colors in the mode it's showing. */
export function useCalendarColors(): CalendarColorSet {
  const mode = useColorMode();
  const { picked } = useContext(CalendarColorsContext);
  return { ...USUAL_CALENDAR_COLORS[mode], ...picked[mode] };
}

// How bright a #rrggbb color looks, from 0 (black) to 1 (white).
function luminance(hex: string) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

const DARK_INK = '#1f2326';
const LIGHT_INK = '#f1f3f5';

/** Whether dark text reads better than light text on a color. */
export function isLightColor(hex: string) {
  const l = luminance(hex);
  return (l + 0.05) / (luminance(DARK_INK) + 0.05) > (luminance(LIGHT_INK) + 0.05) / (l + 0.05);
}

/** Text that's easy to read on a color. muted is for less important text, like "+2". */
export const inkOn = (hex: string, muted = false) =>
  isLightColor(hex) ? (muted ? '#5c636a' : DARK_INK) : muted ? '#adb5bd' : LIGHT_INK;
