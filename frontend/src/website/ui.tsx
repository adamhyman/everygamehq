// Small building blocks for the website's forms and cards.
import { createElement, useEffect, useRef, useState, type ReactNode } from 'react';
import { ActivityIndicator, Alert, Platform, Pressable, Text, TextInput, View, type TextInputProps } from 'react-native';
import * as Clipboard from 'expo-clipboard';

import { CalendarPicker } from '../components/CalendarPicker';
import { formatDate, startOfDay } from '../dates';
import { SPORTS, type Sport } from '../sports';
import { font, radius, useTheme } from '../theme';
import { api, fullName, pageRoleOf, personPath, parsePrice, ROLE_DESCRIPTIONS, ROLES, type ApiUser, type MapPoint, type PlaceSuggestion, type Role } from './api';
import { useOpenPage } from './routes';
import { deviceZone, searchZones, zoneGroups, zoneName } from './timezones';

// grow fills the space it's given, like when cards side by side should be the same height. action is a link at the
// right of the title, like "See your calendar".
export function Card({
  children,
  title,
  grow,
  action,
}: {
  children: ReactNode;
  title?: string;
  grow?: boolean;
  action?: { label: string; onPress: () => void };
}) {
  const { t } = useTheme();
  return (
    <View style={{ backgroundColor: t.surface, borderRadius: radius.lg, padding: 20, borderWidth: 1, borderColor: t.grid, flexGrow: grow ? 1 : 0 }}>
      {title && (
        <View style={{ flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between', gap: 12, marginBottom: 12 }}>
          <Text style={{ fontSize: font.lg, fontWeight: '700', color: t.heading, flexShrink: 1 }}>{title}</Text>
          {action && (
            <Text accessibilityRole="link" onPress={action.onPress} style={{ color: t.accent, fontWeight: '600' }}>
              {action.label} ›
            </Text>
          )}
        </View>
      )}
      {children}
    </View>
  );
}

// Facts about something, like an event's When and Where, each a small label over its value, side by side where
// there's room.
export function Facts({ items }: { items: { label: string; value: ReactNode }[] }) {
  const { t } = useTheme();
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 24, rowGap: 14 }}>
      {items.map((f) => (
        <View key={f.label} style={{ flexGrow: 1, flexBasis: 220, gap: 2 }}>
          <Text style={{ fontSize: font.xs, fontWeight: '700', color: t.muted, textTransform: 'uppercase', letterSpacing: 0.5 }}>{f.label}</Text>
          {typeof f.value === 'string' ? <Text style={{ fontSize: font.md, color: t.text }}>{f.value}</Text> : f.value}
        </View>
      ))}
    </View>
  );
}

// A button that looks like a link, for actions in a list's rows, like Edit or Remove. danger makes it red.
export function TextButton({ label, onPress, danger = false, busy = false }: { label: string; onPress: () => void; danger?: boolean; busy?: boolean }) {
  const { t } = useTheme();
  if (busy) return <ActivityIndicator size="small" />;
  return (
    <Text accessibilityRole="button" onPress={onPress} style={{ color: danger ? t.danger : t.accent, fontWeight: '600' }}>
      {label}
    </Text>
  );
}

// Tabs along the bottom of a page's heading, the open one underlined.
export function UnderlineTabs<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { key: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const { t } = useTheme();
  return (
    <View accessibilityRole="tablist" style={{ flexDirection: 'row', gap: 24, borderBottomWidth: 1, borderBottomColor: t.grid }}>
      {options.map((o) => {
        const on = o.key === value;
        return (
          <Pressable
            key={o.key}
            onPress={() => onChange(o.key)}
            accessibilityRole="tab"
            accessibilityState={{ selected: on }}
            style={{ paddingVertical: 10, marginBottom: -1, borderBottomWidth: 2, borderBottomColor: on ? t.accent : 'transparent' }}
          >
            <Text style={{ fontWeight: '600', color: on ? t.heading : t.mutedStrong }}>{o.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

// Their name, as a link to their player or coach page when they have one.
export function NameLink({ person }: { person: ApiUser }) {
  const { t } = useTheme();
  const openPage = useOpenPage();
  const role = pageRoleOf(person);
  if (!role) return <Text style={{ fontWeight: '700' }}>{fullName(person)}</Text>;
  return (
    <Text
      accessibilityRole="link"
      style={{ fontWeight: '700', color: t.accent }}
      onPress={() => openPage(personPath(role, person.username!))}
    >
      {fullName(person)}
    </Text>
  );
}

export function Field({ label, hint, ...input }: TextInputProps & { label: string; hint?: string }) {
  const { t } = useTheme();
  return (
    // minWidth, not flexBasis: in a column flexBasis sets height, which left big gaps between stacked fields.
    <View style={{ marginBottom: 12, flexGrow: 1, minWidth: 220 }}>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>{label}</Text>
      <TextInput
        // Screen readers name the field by its label.
        accessibilityLabel={label}
        placeholderTextColor={t.muted}
        style={{ borderWidth: 1, borderColor: t.border, borderRadius: radius.md, padding: 10, fontSize: font.md, color: t.text, backgroundColor: t.background }}
        {...input}
      />
      {hint && <Text style={{ color: t.muted, fontSize: font.sm, marginTop: 4 }}>{hint}</Text>}
    </View>
  );
}

// The country from the browser's language, like US from en-US, which address suggestions favor when nothing else says
// where someone is.
const browserRegion = () => {
  const language = typeof navigator !== 'undefined' ? navigator.language : '';
  const region = language?.split('-')[1];
  return region && /^[A-Za-z]{2}$/.test(region) ? region : null;
};

// A new token for one round of typing an address and picking one, which Google bills as one lookup.
const newSession = () =>
  globalThis.crypto?.randomUUID?.() ?? Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join('');

/** An address field that suggests places and addresses from Google Maps as it's typed in, when the server has it.
 * Picking one fills in its full address. onName gets a named place's name, like Roxbury Park, to fill in what the
 * place is called; a plain street address has none. onPoint gets where a picked address is, to save with it, and
 * null once the address is typed in instead. Typing your own still works. organizationId: the address is for that
 * organization's location, so suggestions favor places near its others. */
export function AddressField({
  label,
  value,
  onChangeText,
  onName,
  onPoint,
  organizationId,
  placeholder,
  hint,
}: {
  label: string;
  value: string;
  onChangeText: (text: string) => void;
  onName?: (name: string) => void;
  onPoint?: (point: MapPoint | null) => void;
  organizationId?: number;
  placeholder?: string;
  hint?: string;
}) {
  const { t } = useTheme();
  const [suggestions, setSuggestions] = useState<PlaceSuggestion[]>([]);
  const [picking, setPicking] = useState(false);
  const session = useRef(newSession());
  // Only what they type is looked up: not an address already there, or one just picked.
  const typed = useRef(false);
  // The server has no Google Maps, so there's nothing to ask.
  const off = useRef(false);

  useEffect(() => {
    const text = value.trim();
    if (!typed.current || off.current || text.length < 3) {
      setSuggestions([]);
      return;
    }
    // Asked once they pause, not on every letter.
    const timer = setTimeout(() => {
      api.placeSuggestions(text, session.current, browserRegion(), organizationId).then(
        (found) => {
          off.current = !found.available;
          if (typed.current) setSuggestions(found.suggestions);
        },
        () => setSuggestions([]),
      );
    }, 300);
    return () => clearTimeout(timer);
  }, [value]);

  const pick = async (s: PlaceSuggestion) => {
    typed.current = false;
    setSuggestions([]);
    setPicking(true);
    try {
      const found = await api.placeAddress(s.placeId, session.current);
      onChangeText(found.address || s.text);
      onPoint?.(found.address && found.latitude !== null && found.longitude !== null ? { latitude: found.latitude, longitude: found.longitude } : null);
    } catch {
      onChangeText(s.text);
      onPoint?.(null);
    } finally {
      setPicking(false);
      session.current = newSession();
    }
    // A street address starts with its number; a named place doesn't.
    if (onName && !/^\d/.test(s.main)) onName(s.main);
  };

  return (
    <View style={{ flexGrow: 1, minWidth: 220 }}>
      <Field
        label={label}
        value={value}
        onChangeText={(text) => {
          typed.current = true;
          onChangeText(text);
          onPoint?.(null);
        }}
        maxLength={200}
        placeholder={placeholder}
        hint={picking ? 'Getting the address…' : hint}
        autoCorrect={false}
      />
      {suggestions.length > 0 && (
        <View accessibilityRole="list" style={{ marginTop: -8, marginBottom: 12, borderWidth: 1, borderColor: t.border, borderRadius: radius.md, overflow: 'hidden' }}>
          {suggestions.map((s, i) => (
            <Pressable
              key={s.placeId}
              onPress={() => pick(s)}
              accessibilityRole="button"
              accessibilityLabel={s.text}
              style={({ hovered, pressed }: { hovered?: boolean; pressed: boolean }) => ({
                paddingVertical: 8,
                paddingHorizontal: 10,
                borderTopWidth: i ? 1 : 0,
                borderTopColor: t.grid,
                backgroundColor: hovered || pressed ? t.chip : t.background,
              })}
            >
              <Text style={{ color: t.text, fontWeight: '600' }}>{s.main}</Text>
              {!!s.secondary && <Text style={{ color: t.muted, fontSize: font.sm }}>{s.secondary}</Text>}
            </Pressable>
          ))}
          <Text style={{ color: t.muted, fontSize: font.tiny, paddingHorizontal: 10, paddingVertical: 4, textAlign: 'right' }}>
            Suggestions from Google Maps
          </Text>
        </View>
      )}
    </View>
  );
}

// A day, picked from a calendar that opens below it. day is the start of the day, in milliseconds.
export function DayField({ day, onChange }: { day: number; onChange: (day: number) => void }) {
  const { t } = useTheme();
  const [picking, setPicking] = useState(false);
  return (
    <View>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>Date</Text>
      <Pressable
        onPress={() => setPicking(!picking)}
        accessibilityRole="button"
        accessibilityState={{ expanded: picking }}
        style={{
          flexDirection: 'row',
          justifyContent: 'space-between',
          borderWidth: 1,
          borderColor: t.border,
          borderRadius: radius.md,
          padding: 10,
          backgroundColor: t.background,
          maxWidth: 320,
        }}
      >
        <Text style={{ color: t.text, fontSize: font.md }}>{day === startOfDay(Date.now()) ? `Today, ${formatDate(day)}` : formatDate(day)}</Text>
        <Text style={{ color: t.muted }}>{picking ? '▴' : '▾'}</Text>
      </Pressable>
      {picking && (
        <View style={{ maxWidth: 320 }}>
          <CalendarPicker
            value={day}
            onChange={(picked) => {
              onChange(picked);
              setPicking(false);
            }}
          />
        </View>
      )}
    </View>
  );
}

// When something done on this day happened: now for today, or noon on an earlier day.
export const timeOnDay = (day: number) => {
  const now = Date.now();
  return day === startOfDay(now) ? now : day + 12 * 60 * 60 * 1000;
};

export function Button({
  label,
  onPress,
  kind = 'primary',
  busy = false,
  disabled = false,
}: {
  label: string;
  onPress: () => void;
  kind?: 'primary' | 'secondary' | 'danger';
  busy?: boolean;
  disabled?: boolean;
}) {
  const { t } = useTheme();
  const background = { primary: t.primary, secondary: t.chip, danger: t.dangerSolid }[kind];
  const color = kind === 'secondary' ? t.text : '#fff';
  return (
    <Pressable
      onPress={onPress}
      disabled={busy || disabled}
      accessibilityRole="button"
      style={({ hovered, pressed }: { hovered?: boolean; pressed: boolean }) => ({
        backgroundColor: background,
        opacity: disabled ? 0.5 : pressed ? 0.75 : hovered ? 0.9 : 1,
        paddingVertical: 10,
        paddingHorizontal: 16,
        borderRadius: radius.md,
        alignItems: 'center',
        alignSelf: 'flex-start',
        minWidth: 96,
      })}
    >
      {busy ? <ActivityIndicator color={color} /> : <Text style={{ color, fontWeight: '600', fontSize: font.md }}>{label}</Text>}
    </Pressable>
  );
}

export function Message({ text, kind = 'error' }: { text: string | null; kind?: 'error' | 'success' | 'info' }) {
  const { t } = useTheme();
  if (!text) return null;
  const colors = {
    error: { bg: t.dangerBg, fg: t.danger },
    success: { bg: t.successBg, fg: t.success },
    info: { bg: t.chip, fg: t.text },
  }[kind];
  return (
    <Text
      accessibilityRole={kind === 'error' ? 'alert' : undefined}
      style={{ backgroundColor: colors.bg, color: colors.fg, padding: 10, borderRadius: radius.md, marginBottom: 12 }}
    >
      {text}
    </Text>
  );
}

// A dropdown: the browser's own on the website, or the same choices as buttons in the app, which has none.
export function Dropdown<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: { key: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  label: string;
}) {
  const { t } = useTheme();
  if (Platform.OS !== 'web') return <Choice options={options} value={value} onChange={onChange} />;
  return (
    <View style={{ marginBottom: 12 }}>
      {createElement(
        'select',
        {
          value,
          'aria-label': label,
          onChange: (e: { target: { value: string } }) => onChange(e.target.value as T),
          style: {
            fontSize: font.md,
            padding: 10,
            borderRadius: radius.md,
            border: `1px solid ${t.border}`,
            color: t.text,
            backgroundColor: t.background,
            maxWidth: '100%',
          },
        },
        options.map((o) => createElement('option', { key: o.key, value: o.key }, o.label)),
      )}
    </View>
  );
}

// Any time zone in the world. On the website, a dropdown with the common ones first, then each region's. The app has
// no dropdown, so there it's a search by city, starting with the common ones.
export function TimeZoneField({ label, value, onChange }: { label: string; value: string; onChange: (zone: string) => void }) {
  const { t, styles } = useTheme();
  const [search, setSearch] = useState('');
  const heading = <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>{label}</Text>;
  if (Platform.OS === 'web') {
    return (
      <View style={{ marginBottom: 12 }}>
        {heading}
        {createElement(
          'select',
          {
            value,
            'aria-label': label,
            onChange: (e: { target: { value: string } }) => onChange(e.target.value),
            style: {
              fontSize: font.md,
              padding: 10,
              borderRadius: radius.md,
              border: `1px solid ${t.border}`,
              color: t.text,
              backgroundColor: t.background,
              maxWidth: '100%',
            },
          },
          zoneGroups(value, deviceZone()).map((group) =>
            createElement(
              'optgroup',
              { key: group.label, label: group.label },
              group.options.map((o) => createElement('option', { key: o.key, value: o.key }, o.label)),
            ),
          ),
        )}
      </View>
    );
  }
  const found = search.trim() ? searchZones(search) : zoneGroups(value, deviceZone())[0].options;
  return (
    <View style={{ marginBottom: 12 }}>
      {heading}
      <Text style={{ color: t.text, marginBottom: 6 }}>{zoneName(value)}</Text>
      <TextInput
        value={search}
        onChangeText={setSearch}
        placeholder="Search for a city, like London"
        placeholderTextColor={t.muted}
        accessibilityLabel={`${label}: search for a city`}
        autoCorrect={false}
        style={{ borderWidth: 1, borderColor: t.border, borderRadius: radius.md, padding: 10, fontSize: font.md, color: t.text, backgroundColor: t.background, marginBottom: 8 }}
      />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {found.map((o) => (
          <Pressable
            key={o.key}
            onPress={() => {
              onChange(o.key);
              setSearch('');
            }}
            accessibilityRole="radio"
            accessibilityState={{ selected: value === o.key }}
            style={[styles.chip, value === o.key && styles.chipOn]}
          >
            <Text style={[styles.chipText, value === o.key && styles.chipTextOn]}>{o.label}</Text>
          </Pressable>
        ))}
        {!found.length && <Text style={{ color: t.muted }}>No time zone has that city. Try the nearest big city.</Text>}
      </View>
    </View>
  );
}

// On an event form: its times are in the usual time zone (the team's, or the coach's), unless it's somewhere else.
export function EventZoneField({ value, usual, onChange }: { value: string; usual: string; onChange: (zone: string) => void }) {
  const { t } = useTheme();
  const [elsewhere, setElsewhere] = useState(value !== usual);
  if (elsewhere) {
    return (
      <View>
        <TimeZoneField label="Time zone" value={value} onChange={onChange} />
        <Pressable
          onPress={() => {
            setElsewhere(false);
            onChange(usual);
          }}
          accessibilityRole="button"
          style={{ marginTop: -4, marginBottom: 12 }}
        >
          <Text style={{ color: t.accent }}>Use {zoneName(usual)}</Text>
        </Pressable>
      </View>
    );
  }
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
      <Text style={{ color: t.mutedStrong }}>Times are in {zoneName(usual)}.</Text>
      <Pressable onPress={() => setElsewhere(true)} accessibilityRole="button">
        <Text style={{ color: t.accent }}>Different time zone</Text>
      </Pressable>
    </View>
  );
}

export function Choice<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { key: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const { styles } = useTheme();
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
      {options.map((o) => (
        <Pressable
          key={o.key}
          onPress={() => onChange(o.key)}
          accessibilityRole="radio"
          accessibilityState={{ selected: value === o.key }}
          style={[styles.chip, value === o.key && styles.chipOn]}
        >
          <Text style={[styles.chipText, value === o.key && styles.chipTextOn]}>{o.label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export function copy(text: string) {
  if (Platform.OS !== 'web') return Clipboard.setStringAsync(text).catch(() => false);
  return navigator.clipboard?.writeText(text).then(
    () => true,
    () => false,
  ) ?? Promise.resolve(false);
}

// Asks before something can't be undone. Phones have no window.confirm, so they get an alert with buttons.
// A message to read before going on, with just OK.
export function notice(title: string, message: string) {
  if (Platform.OS === 'web') return Promise.resolve(window.alert(`${title}\n\n${message}`));
  return new Promise<void>((resolve) => Alert.alert(title, message, [{ text: 'OK', onPress: () => resolve() }], { onDismiss: () => resolve() }));
}

export function confirm(message: string, action = 'OK') {
  if (Platform.OS === 'web') return Promise.resolve(window.confirm(message));
  return new Promise<boolean>((resolve) =>
    Alert.alert('Are you sure?', message, [
      { text: 'Cancel', style: 'cancel', onPress: () => resolve(false) },
      { text: action, style: 'destructive', onPress: () => resolve(true) },
    ], { cancelable: true, onDismiss: () => resolve(false) }),
  );
}

// In a row of columns, each checkbox takes at least 300px of width; on its own, it's just as tall as its text.
const IN_COLUMNS = { flexBasis: 300, flexGrow: 1 };

export function Checkbox({
  checked,
  label,
  detail,
  onPress,
  inColumns = false,
}: {
  checked: boolean;
  label: string;
  detail?: string;
  onPress: () => void;
  inColumns?: boolean;
}) {
  const { t } = useTheme();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="checkbox"
      accessibilityState={{ checked }}
      style={[{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 6 }, inColumns && IN_COLUMNS]}
    >
      <View
        style={{
          width: 20,
          height: 20,
          borderRadius: radius.sm,
          borderWidth: 2,
          borderColor: checked ? t.primary : t.border,
          backgroundColor: checked ? t.primary : 'transparent',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        {checked && <Text style={{ color: '#fff', fontSize: font.sm, fontWeight: '800', lineHeight: 15 }}>✓</Text>}
      </View>
      <Text style={{ color: t.text, fontSize: font.md, flexShrink: 1 }}>
        {label}
        {detail && <Text style={{ color: t.muted }}> · {detail}</Text>}
      </Text>
    </Pressable>
  );
}

/** A price in dollars, like an event's or a season's registration fee. At $0 it asks whether to say "Free" or
 * nothing at all. */
export function PriceField({
  label,
  hint,
  value,
  onChange,
  showFree,
  onShowFree,
  where,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (text: string) => void;
  showFree: boolean;
  onShowFree: (show: boolean) => void;
  // Where "Free" would show, like "the event page".
  where: string;
}) {
  const { t } = useTheme();
  return (
    <View style={{ marginBottom: 12, flexGrow: 1, minWidth: 220 }}>
      <Field label={label} value={value} onChangeText={onChange} inputMode="decimal" placeholder="No price shown" hint={hint} />
      {parsePrice(value) === 0 && (
        <>
          <Text style={{ color: t.mutedStrong, marginBottom: 2 }}>At $0, {where} shows:</Text>
          <Choice
            options={[
              { key: 'free', label: '"Free"' },
              { key: 'nothing', label: 'Nothing' },
            ]}
            value={showFree ? 'free' : 'nothing'}
            onChange={(key) => onShowFree(key === 'free')}
          />
        </>
      )}
    </View>
  );
}

// Player, Coach, and Parent: an adult account can be any or all of them.
// The sports a player plays, or a location is for, kept in the order src/sports.ts lists them. options narrows which
// can be chosen, like the sports a coach coaches; it's every sport when left off.
export function SportCheckboxes({ value, onChange, options }: { value: Sport[]; onChange: (sports: Sport[]) => void; options?: Sport[] }) {
  const all = (Object.keys(SPORTS) as Sport[]).filter((k) => !options || options.includes(k));
  const toggle = (sport: Sport) => onChange(all.filter((k) => (k === sport) !== value.includes(k)));
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 24, marginBottom: 12 }}>
      {all.map((key) => (
        <Checkbox key={key} label={SPORTS[key].name} checked={value.includes(key)} onPress={() => toggle(key)} />
      ))}
    </View>
  );
}

// Sports' names, like "Basketball, Soccer".
export const sportNames = (sports: Sport[]) => sports.map((k) => SPORTS[k].name).join(', ');

export function RoleCheckboxes({ value, onChange }: { value: Role[]; onChange: (roles: Role[]) => void }) {
  const toggle = (role: Role) => onChange(ROLES.map((r) => r.key).filter((k) => (k === role) !== value.includes(k)));
  return (
    <View style={{ marginBottom: 12 }}>
      {ROLES.map((r) => (
        <Checkbox
          key={r.key}
          label={r.label}
          detail={ROLE_DESCRIPTIONS[r.key]}
          checked={value.includes(r.key)}
          onPress={() => toggle(r.key)}
        />
      ))}
    </View>
  );
}
