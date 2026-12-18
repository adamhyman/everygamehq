import { Platform } from 'react-native';
import { registerRootComponent } from 'expo';

import App from './App';
import Website from './src/website/Website';

// In a browser this is the website; on phones, the app. Both show the same pages.
registerRootComponent(Platform.OS === 'web' ? Website : App);
