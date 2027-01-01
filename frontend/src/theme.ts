import { createContext, useContext } from 'react';
import { StyleSheet } from 'react-native';

const LIGHT_COLORS = {
  background: '#f8f9fa',
  surface: '#ffffff',
  heading: '#000000',
  text: '#212529',
  muted: '#868e96',
  mutedStrong: '#495057',
  chip: '#e9ecef',
  control: '#dee2e6',
  border: '#ced4da',
  swatchBorder: '#adb5bd',
  accent: '#1971c2',
  // Filled buttons, selected chips, and your own message bubbles, with white on them.
  primary: '#1971c2',
  success: '#2b8a3e',
  successBg: '#d3f9d8',
  danger: '#c92a2a',
  dangerBg: '#ffe3e3',
  // Filled danger buttons, unread counts, and the live badge, with white on them.
  dangerSolid: '#e03131',
  warning: '#8a5a00',
  warningBg: '#fff3bf',
  warningInk: '#5c3c00',
  backdrop: 'rgba(0,0,0,0.4)',
  heatCourt: '#ffffff',
  heatLine: '#868e96',
  heatHoop: '#343a40',
  grid: '#e9ecef',
  bar: '#ced4da',
  // Chart series, in this order so neighbors stay distinguishable with color blindness.
  series: ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'],
};

const DARK_COLORS: typeof LIGHT_COLORS = {
  background: '#121416',
  surface: '#1f2326',
  heading: '#f1f3f5',
  text: '#f1f3f5',
  muted: '#adb5bd',
  mutedStrong: '#ced4da',
  chip: '#2b3035',
  control: '#343a40',
  border: '#495057',
  swatchBorder: '#868e96',
  accent: '#4dabf7',
  primary: '#1c7ed6',
  success: '#69db7c',
  successBg: '#1b3325',
  danger: '#ff8787',
  dangerBg: '#3b1f22',
  dangerSolid: '#e03131',
  warning: '#ffd43b',
  warningBg: '#3a3016',
  warningInk: '#ffe8a1',
  backdrop: 'rgba(0,0,0,0.6)',
  heatCourt: '#343a40',
  heatLine: '#ffffff',
  heatHoop: '#ffffff',
  grid: '#2b3035',
  bar: '#495057',
  series: ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#008300', '#9085e9', '#e66767'],
};

// The sizes every screen picks from, so text, corners, and gaps match from page to page.
export const font = {
  tiny: 11, // crowded spots, like times in a calendar grid
  xs: 12,
  sm: 14, // secondary text: hints, details, timestamps
  md: 16, // body text and buttons
  lg: 18, // card titles
  xl: 22, // section headings and big numbers
  xxl: 28, // page titles
  display: 32, // help and legal page titles
} as const;

export const radius = {
  sm: 4, // swatches, badges, checkboxes
  md: 8, // buttons, fields, boxes inside cards
  lg: 12, // cards
  xl: 16, // dialogs and message bubbles
  pill: 999,
} as const;

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 20, xxl: 32 } as const;

// The website's typeface; phones use their own system font.
export const WEB_FONT = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";

const makeStyles = (t: typeof LIGHT_COLORS) =>
  StyleSheet.create({
    warning: { backgroundColor: '#fff3bf', color: '#212529', textAlign: 'center', padding: 8 },
    chip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: radius.pill, backgroundColor: t.chip },
    chipOn: { backgroundColor: t.primary },
    chipAdd: { backgroundColor: t.control },
    chipText: { fontSize: font.md, color: t.text },
    chipTextOn: { color: '#fff', fontWeight: '600' },
    hint: { textAlign: 'center', color: t.muted, marginTop: 12, paddingHorizontal: 16 },
    legendText: { color: t.mutedStrong },
    zoomBar: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 8, marginTop: 10 },
    zoomBtn: { width: 44, alignItems: 'center' },
    zoomLabel: { width: 52, textAlign: 'center', color: t.mutedStrong },
    modeRow: { flexDirection: 'row', justifyContent: 'center', gap: 8, paddingBottom: 10 },
    heatLegend: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 2, marginTop: 12 },
    heatSwatch: { width: 24, height: 12, borderRadius: 2 },
    undo: { backgroundColor: t.control, paddingHorizontal: 14, paddingVertical: 10, borderRadius: radius.md },
    backdrop: { flex: 1, backgroundColor: t.backdrop, justifyContent: 'center', padding: 24 },
    card: { backgroundColor: t.surface, borderRadius: radius.xl, padding: 16 },
    cardTitle: { fontSize: font.lg, fontWeight: '700', textAlign: 'center', color: t.heading },
    input: { borderWidth: 1, borderColor: t.border, borderRadius: radius.md, padding: 10, fontSize: font.md, marginTop: 12, color: t.text },
    btn: { paddingVertical: 14, borderRadius: radius.md, alignItems: 'center' },
    btnText: { fontSize: font.md, fontWeight: '600', color: t.text },
    btnGray: { backgroundColor: t.chip },
    btnBlue: { backgroundColor: t.primary },
    panel: { marginTop: 16, marginHorizontal: 12, padding: 14, backgroundColor: t.surface, borderRadius: radius.lg },
    shotChips: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 8, marginTop: 12, paddingHorizontal: 12 },
    practiceRow: {
      flexDirection: 'row',
      alignItems: 'center',
      paddingVertical: 10,
      marginTop: 8,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: t.border,
    },
    calendarHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
    calendarNav: { paddingHorizontal: 14, paddingVertical: 6 },
    calendarGrid: { flexDirection: 'row', flexWrap: 'wrap', marginTop: 4 },
    calendarCell: { width: `${100 / 7}%`, height: 38, alignItems: 'center', justifyContent: 'center' },
    calendarDay: { width: 34, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center' },
    calendarDayOn: { backgroundColor: t.primary },
    chartCard: { backgroundColor: t.surface, borderRadius: radius.lg, paddingVertical: 10, marginHorizontal: 12, alignItems: 'center' },
    chartAxisTitles: { flexDirection: 'row', justifyContent: 'space-between', alignSelf: 'stretch', paddingHorizontal: 12 },
    seriesChip: { flexDirection: 'row', alignItems: 'center', gap: 6 },
    seriesDot: { width: 10, height: 10, borderRadius: 5 },
    panelTitle: { fontSize: font.lg, fontWeight: '700', color: t.heading },
    statCard: { backgroundColor: t.surface, borderRadius: radius.lg, padding: 14 },
    statName: { fontSize: font.lg, fontWeight: '700', marginBottom: 4, color: t.heading },
    statLine: { fontSize: font.md, marginTop: 2, color: t.heading },
    statSmall: { fontSize: font.sm, color: t.muted, marginTop: 6 },
    gameStatusRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 6 },
    gameStatus: { fontSize: font.sm, fontWeight: '600', color: t.muted },
    liveBadge: { backgroundColor: t.dangerSolid, borderRadius: radius.sm, paddingHorizontal: 6, paddingVertical: 2 },
    liveBadgeText: { fontSize: font.tiny, fontWeight: '800', color: '#fff' },
    gameTeam: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 4 },
    gameLogo: { width: 28, height: 28 },
    gameTeamName: { flex: 1, fontSize: font.md, color: t.text },
    gameScore: { fontSize: font.xl, fontWeight: '600', color: t.text, fontVariant: ['tabular-nums'] },
    gameLeading: { fontWeight: '800', color: t.heading },
  });

export const LIGHT_THEME = { t: LIGHT_COLORS, styles: makeStyles(LIGHT_COLORS) };

export const DARK_THEME = { t: DARK_COLORS, styles: makeStyles(DARK_COLORS) };

export const ThemeContext = createContext(LIGHT_THEME);

export function useTheme() {
  return useContext(ThemeContext);
}
