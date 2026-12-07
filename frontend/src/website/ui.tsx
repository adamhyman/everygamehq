// Small building blocks for the website's forms and cards.
import { useState, type ReactNode } from 'react';
import { ActivityIndicator, Alert, Linking, Platform, Pressable, Text, TextInput, View, type TextInputProps } from 'react-native';
import * as Clipboard from 'expo-clipboard';

import { CalendarPicker } from '../components/CalendarPicker';
import { formatDate, startOfDay } from '../dates';
import { SPORTS, type Sport } from '../sports';
import { useTheme } from '../theme';
import { fullName, pagePath, pageRoleOf, ROLES, type ApiUser, type Role } from './api';

export function Card({ children, title }: { children: ReactNode; title?: string }) {
  const { t } = useTheme();
  return (
    <View style={{ backgroundColor: t.surface, borderRadius: 12, padding: 20, borderWidth: 1, borderColor: t.grid }}>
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
