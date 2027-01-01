import Svg, { Rect, Circle, Line, Path } from 'react-native-svg';

// The phone app's tabs.
export type Tab = 'home' | 'teams' | 'schedule' | 'inbox' | 'account' | 'nbaLive';

// Those, and the website's icons for parts of the site that aren't tabs in the app, for its header on phones and
// Home's shortcuts.
export type Icon = Tab | 'messages' | 'marketing' | 'staff';

export function TabIcon({ tab, color }: { tab: Icon; color: string }) {
  const stroke = { stroke: color, strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, fill: 'none' };
  return (
    <Svg width={24} height={24} viewBox="0 0 24 24">
      {tab === 'home' && (
        <>
          <Path d="M3.5 11 L12 4 L20.5 11" {...stroke} />
          <Path d="M6 9.5 V20 H18 V9.5" {...stroke} />
          <Path d="M10 20 V14.5 H14 V20" {...stroke} />
        </>
      )}
      {tab === 'teams' && (
        <>
          <Circle cx={9} cy={8} r={3.2} {...stroke} />
          <Path d="M3 20 C3 15.5 5.5 13.5 9 13.5 C12.5 13.5 15 15.5 15 20" {...stroke} />
          <Path d="M15.5 4.9 A3.2 3.2 0 0 1 15.5 11.1" {...stroke} />
          <Path d="M17.5 13.8 C19.8 14.5 21 16.5 21 20" {...stroke} />
        </>
      )}
      {tab === 'schedule' && (
        <>
          <Rect x={3.5} y={5} width={17} height={15.5} rx={2} {...stroke} />
          <Line x1={3.5} y1={10} x2={20.5} y2={10} {...stroke} />
          <Line x1={8} y1={3} x2={8} y2={6.5} {...stroke} />
          <Line x1={16} y1={3} x2={16} y2={6.5} {...stroke} />
          <Rect x={7} y={13} width={3} height={3} rx={0.5} fill={color} />
        </>
      )}
      {tab === 'inbox' && (
        <>
          <Path d="M6 16.5 V11 A6 6 0 0 1 18 11 V16.5 L19.5 18 H4.5 Z" {...stroke} />
          <Path d="M10 20.5 A2.2 2.2 0 0 0 14 20.5" {...stroke} />
        </>
      )}
      {tab === 'messages' && (
        <>
          <Path d="M4 6.5 A2.5 2.5 0 0 1 6.5 4 H17.5 A2.5 2.5 0 0 1 20 6.5 V14 A2.5 2.5 0 0 1 17.5 16.5 H10 L6 20 V16.5 A2 2 0 0 1 4 14.5 Z" {...stroke} />
          <Line x1={8.5} y1={8.8} x2={15.5} y2={8.8} {...stroke} />
          <Line x1={8.5} y1={12} x2={13} y2={12} {...stroke} />
        </>
      )}
      {tab === 'marketing' && (
        <>
          <Path d="M4 10 V14 H7 L15 18.5 V5.5 L7 10 Z" {...stroke} />
          <Path d="M7 14 L8.5 19.5 H11 L10 14.8" {...stroke} />
          <Path d="M18 9.5 A3.5 3.5 0 0 1 18 14.5" {...stroke} />
        </>
      )}
      {tab === 'staff' && (
        <>
          <Path d="M12 3.5 L19.5 6.5 V11.5 C19.5 16 16.3 19.2 12 20.5 C7.7 19.2 4.5 16 4.5 11.5 V6.5 Z" {...stroke} />
          <Path d="M8.8 12 L11 14.2 L15.2 9.8" {...stroke} />
        </>
      )}
      {tab === 'account' && (
        <>
          <Circle cx={12} cy={8} r={4} {...stroke} />
          <Path d="M4 21 C4 16 7.5 14 12 14 C16.5 14 20 16 20 21" {...stroke} />
        </>
      )}
      {tab === 'nbaLive' && (
        <>
          <Rect x={3} y={5} width={18} height={12} rx={2} {...stroke} />
          <Line x1={9} y1={21} x2={15} y2={21} {...stroke} />
          <Line x1={12} y1={17} x2={12} y2={21} {...stroke} />
          <Circle cx={12} cy={11} r={2.5} fill={color} />
        </>
      )}
    </Svg>
  );
}
