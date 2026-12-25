// Notifications pushed to this phone: asking to send them once someone's logged in, telling the server where to send
// them, and opening the page one is about when it's tapped. Builds of the app get them; the website and Expo Go don't.
import Constants from 'expo-constants';
import { Platform } from 'react-native';

import { api } from './website/api';

type NotificationsModule = typeof import('expo-notifications');

// Missing on the website, and in Expo Go on Android, where loading it fails.
const notifications: NotificationsModule | null = (() => {
  if (Platform.OS === 'web') return null;
  try {
    return require('expo-notifications') as NotificationsModule;
  } catch {
    return null;
  }
})();

// Shown even while the app is open.
notifications?.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false }),
});

// Asks to send notifications, the first time, and gives the server this phone's push token. Quietly does nothing on
// simulators, before the app has an EAS project, or when they say no.
export async function registerForPush() {
  if (!notifications) return;
  try {
    if (Platform.OS === 'android') {
      // The server picks one: "quiet" during silent hours, so those come without a sound.
      await notifications.setNotificationChannelAsync('default', { name: 'Notifications', importance: notifications.AndroidImportance.HIGH });
      await notifications.setNotificationChannelAsync('quiet', { name: 'During silent hours', importance: notifications.AndroidImportance.LOW });
    }
    let { status } = await notifications.getPermissionsAsync();
    if (status !== 'granted') ({ status } = await notifications.requestPermissionsAsync());
    if (status !== 'granted') return;
    const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
    if (!projectId) return;
    const { data } = await notifications.getExpoPushTokenAsync({ projectId });
    await api.addPushDevice(data, Platform.OS);
  } catch {}
}

const pathOf = (response: import('expo-notifications').NotificationResponse | null) => {
  const path = response?.notification.request.content.data?.path;
  return typeof path === 'string' ? path : null;
};

// The page of a notification tapped to start the app, if one was.
export function pushThatOpenedApp() {
  try {
    return pathOf(notifications?.getLastNotificationResponse() ?? null);
  } catch {
    return null;
  }
}

// Calls open with the page of each notification tapped while the app is running, and arrived when one comes in
// while it's open. Returns a function that stops it.
export function onPush(open: (path: string) => void, arrived: () => void) {
  if (!notifications) return () => {};
  const tapped = notifications.addNotificationResponseReceivedListener((response) => {
    const path = pathOf(response);
    if (path) open(path);
  });
  const received = notifications.addNotificationReceivedListener(arrived);
  return () => {
    tapped.remove();
    received.remove();
  };
}
