// Small building blocks for the website's forms and cards.
import { createElement, useState, type ReactNode } from 'react';
import { ActivityIndicator, Alert, Linking, Platform, Pressable, Text, TextInput, View, type TextInputProps } from 'react-native';
import * as Clipboard from 'expo-clipboard';

import { CalendarPicker } from '../components/CalendarPicker';
import { formatDate, startOfDay } from '../dates';
import { SPORTS, type Sport } from '../sports';
import { useTheme } from '../theme';
import { fullName, pagePath, pageRoleOf, ROLES, type ApiUser, type Role } from './api';
import { deviceZone, searchZones, zoneGroups, zoneName } from './timezones';

// grow fills the space it's given, like when cards side by side should be the same height.
export function Card({ children, title, grow }: { children: ReactNode; title?: string; grow?: boolean }) {
  const { t } = useTheme();
  return (
    <View style={{ backgroundColor: t.surface, borderRadius: 12, padding: 20, borderWidth: 1, borderColor: t.grid, flexGrow: grow ? 1 : 0 }}>
      {title && <Text style={{ fontSize: 18, fontWeight: '700', color: t.heading, marginBottom: 12 }}>{title}</Text>}
      {children}
    </View>
  );
}

// Their name, as a link to their player or coach page in a new tab when they have one.
export function NameLink({ person }: { person: ApiUser }) {
  const { t } = useTheme();
  const role = pageRoleOf(person);
  if (!role) return <Text style={{ fontWeight: '700' }}>{fullName(person)}</Text>;
  return (
    <Text
      accessibilityRole="link"
      style={{ fontWeight: '700', color: t.accent }}
      onPress={() => Linking.openURL(pagePath(role, person.username!))}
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
        style={{ borderWidth: 1, borderColor: t.border, borderRadius: 8, padding: 10, fontSize: 16, color: t.text, backgroundColor: t.background }}
        {...input}
      />
      {hint && <Text style={{ color: t.muted, fontSize: 13, marginTop: 4 }}>{hint}</Text>}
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
          borderRadius: 8,
          padding: 10,
          backgroundColor: t.background,
          maxWidth: 320,
        }}
      >
        <Text style={{ color: t.text, fontSize: 16 }}>{day === startOfDay(Date.now()) ? `Today, ${formatDate(day)}` : formatDate(day)}</Text>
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
  const background = { primary: '#1971c2', secondary: t.chip, danger: '#e03131' }[kind];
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
        borderRadius: 8,
        alignItems: 'center',
        alignSelf: 'flex-start',
        minWidth: 96,
      })}
    >
      {busy ? <ActivityIndicator color={color} /> : <Text style={{ color, fontWeight: '600', fontSize: 15 }}>{label}</Text>}
    </Pressable>
  );
}

export function Message({ text, kind = 'error' }: { text: string | null; kind?: 'error' | 'success' | 'info' }) {
  const { t } = useTheme();
  if (!text) return null;
  const colors = {
    error: { bg: '#ffe3e3', fg: '#c92a2a' },
    success: { bg: '#d3f9d8', fg: '#2b8a3e' },
    info: { bg: t.chip, fg: t.text },
  }[kind];
  return (
    <Text
      accessibilityRole={kind === 'error' ? 'alert' : undefined}
      style={{ backgroundColor: colors.bg, color: colors.fg, padding: 10, borderRadius: 8, marginBottom: 12 }}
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
            fontSize: 16,
            padding: 10,
            borderRadius: 8,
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
              fontSize: 16,
              padding: 10,
              borderRadius: 8,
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
        style={{ borderWidth: 1, borderColor: t.border, borderRadius: 8, padding: 10, fontSize: 16, color: t.text, backgroundColor: t.background, marginBottom: 8 }}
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
          borderRadius: 4,
          borderWidth: 2,
          borderColor: checked ? '#1971c2' : t.border,
          backgroundColor: checked ? '#1971c2' : 'transparent',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        {checked && <Text style={{ color: '#fff', fontSize: 13, fontWeight: '800', lineHeight: 15 }}>✓</Text>}
      </View>
      <Text style={{ color: t.text, fontSize: 15, flexShrink: 1 }}>
        {label}
        {detail && <Text style={{ color: t.muted }}> · {detail}</Text>}
      </Text>
    </Pressable>
  );
}

// Player, Coach, and Parent: an adult account can be any or all of them.
// The sports a player plays, kept in the order src/sports.ts lists them.
export function SportCheckboxes({ value, onChange }: { value: Sport[]; onChange: (sports: Sport[]) => void }) {
  const all = Object.keys(SPORTS) as Sport[];
  const toggle = (sport: Sport) => onChange(all.filter((k) => (k === sport) !== value.includes(k)));
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 24, marginBottom: 12 }}>
      {all.map((key) => (
        <Checkbox key={key} label={SPORTS[key].name} checked={value.includes(key)} onPress={() => toggle(key)} />
      ))}
    </View>
  );
}

export function RoleCheckboxes({ value, onChange }: { value: Role[]; onChange: (roles: Role[]) => void }) {
  const toggle = (role: Role) => onChange(ROLES.map((r) => r.key).filter((k) => (k === role) !== value.includes(k)));
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 24, marginBottom: 12 }}>
      {ROLES.map((r) => (
        <Checkbox key={r.key} label={r.label} checked={value.includes(r.key)} onPress={() => toggle(r.key)} />
      ))}
    </View>
  );
}
