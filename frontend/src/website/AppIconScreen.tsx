// Choosing the app's icon on the home screen from the saved ones in assets/app-icons. Only builds of the app can change
// it: not the website, and not Expo Go, which always shows its own icon.
import { useState } from 'react';
import { Image, Platform, Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { SECTION_PATHS } from './routes';
import { Card, Message } from './ui';

type IconModule = typeof import('expo-alternate-app-icons');

// Missing in Expo Go and on the website, where loading it fails.
const appIcons: IconModule | null = (() => {
  if (Platform.OS === 'web') return null;
  try {
    const module: IconModule = require('expo-alternate-app-icons');
    return module.supportsAlternateIcons ? module : null;
  } catch {
    return null;
  }
})();

export const canChooseAppIcon = !!appIcons;

// Each name matches one in the expo-alternate-app-icons plugin in app.json; null is the app's own icon.
const ICONS: { name: string | null; label: string; preview: number }[] = [
  { name: null, label: 'Blue', preview: require('../../assets/app-icons/previews/blue.png') },
  { name: 'Navy', label: 'Navy', preview: require('../../assets/app-icons/previews/navy.png') },
  { name: 'Purple', label: 'Purple', preview: require('../../assets/app-icons/previews/purple.png') },
  { name: 'PurpleGold', label: 'Purple and gold', preview: require('../../assets/app-icons/previews/purple-gold.png') },
  { name: 'RedGlow', label: 'Red glow', preview: require('../../assets/app-icons/previews/red-glow.png') },
  { name: 'RedWhiteBlue', label: 'Red, white, and blue', preview: require('../../assets/app-icons/previews/red-white-blue.png') },
];

export function AppIconScreen({ goTo }: { goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [current, setCurrent] = useState<string | null>(() => {
    try {
      return appIcons?.getAppIconName() ?? null;
    } catch {
      return null;
    }
  });
  const [error, setError] = useState<string | null>(null);

  const choose = async (name: string | null) => {
    if (!appIcons || name === current) return;
    setError(null);
    try {
      await appIcons.setAlternateAppIcon(name);
      setCurrent(name);
    } catch {
      setError("The icon couldn't be changed. Try again.");
    }
  };

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => goTo(SECTION_PATHS.account)}>
        ‹ Account
      </Text>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>App icon</Text>
      {!appIcons ? (
        <Message text="Choose the app icon in the EveryGameHQ app on your phone, under Account." kind="info" />
      ) : (
        <Card>
          <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
            Pick how EveryGameHQ looks on your home screen.
            {Platform.OS === 'android' && ' It can take a moment for your home screen to show the new icon.'}
          </Text>
          <Message text={error} />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 16 }}>
            {ICONS.map((icon) => {
              const chosen = icon.name === current;
              return (
                <Pressable
                  key={icon.label}
                  accessibilityRole="radio"
                  accessibilityState={{ checked: chosen }}
                  accessibilityLabel={icon.label}
                  onPress={() => choose(icon.name)}
                  style={{ width: 96, alignItems: 'center', gap: 6 }}
                >
                  <View style={{ padding: 3, borderRadius: 24, borderWidth: 3, borderColor: chosen ? t.accent : 'transparent' }}>
                    <Image source={icon.preview} style={{ width: 80, height: 80, borderRadius: 18 }} />
                  </View>
                  <Text style={{ color: chosen ? t.accent : t.text, fontWeight: chosen ? '700' : '400', textAlign: 'center' }}>
                    {icon.label}
                  </Text>
                </Pressable>
              );
            })}
          </View>
        </Card>
      )}
    </View>
  );
}
