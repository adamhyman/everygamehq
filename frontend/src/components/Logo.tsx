// The EveryGameHQ logo: an E made of a calendar page and a G made of a basketball. The same drawing as
// assets/logo/logo.svg (and logo-dark.svg, whose calendar rings are white), so keep them in step.
import Svg, { ClipPath, Defs, G, Path, Rect, Use } from 'react-native-svg';

import { DARK_THEME, useTheme } from '../theme';

const ORANGE = '#f47b20';
const INK = '#111';
const E = 'M12,22 H50 Q54,22 54,26 V36 H25 V45 H48 V59 H25 V68 H50 Q54,68 54,72 V78 Q54,82 50,82 H12 Q8,82 8,78 V26 Q8,22 12,22 Z';
const G_SHAPE = 'M106.98,37.00 A30,30 0 1 0 111,52 V48.7 H81 V60 H93.09 A14.5,14.5 0 1 1 93.56,44.75 Z';
// Calendar days, as [x, y], and the ones marked in orange.
const DAYS = [
  [13, 38],
  [21, 49], [29, 49], [37, 49],
  [13, 60.5],
  [13, 72], [21, 72], [29, 72], [45, 72],
];
const MARKED = [
  [13, 49],
  [37, 72],
];

export function Logo({ height = 32 }: { height?: number }) {
  const rings = useTheme() === DARK_THEME ? '#fff' : '#14233c';
  return (
    <Svg width={(height * 112) / 78} height={height} viewBox="4 10 112 78" accessibilityLabel="EveryGameHQ">
      <Defs>
        <Path id="logo-e" d={E} />
        <Path id="logo-g" d={G_SHAPE} />
        <ClipPath id="logo-e-clip">
          <Path d={E} />
        </ClipPath>
        <ClipPath id="logo-g-clip">
          <Path d={G_SHAPE} />
        </ClipPath>
      </Defs>
      <G clipPath="url(#logo-g-clip)">
        <Rect x={40} y={10} width={80} height={80} fill={ORANGE} />
        <G fill="none" stroke={INK} strokeWidth={2} strokeLinecap="round">
          <Path d="M74,22 Q51,52 74,82" />
          <Path d="M50,52 H81" />
          <Path d="M57,35 Q62,44 70,42 Q83,32 98,27" />
          <Path d="M57,69 Q62,60 70,62 Q84,72 103,73" />
        </G>
      </G>
      <Use href="#logo-g" fill="none" stroke={INK} strokeWidth={3} strokeLinejoin="round" />
      <Use href="#logo-e" fill="#fff" />
      <G clipPath="url(#logo-e-clip)">
        <Rect x={0} y={20} width={60} height={9} fill={ORANGE} />
        {DAYS.map(([x, y]) => (
          <Rect key={`${x},${y}`} x={x} y={y} width={5} height={5} rx={1} fill="#c9d3de" />
        ))}
        {MARKED.map(([x, y]) => (
          <Rect key={`${x},${y}`} x={x} y={y} width={5} height={5} rx={1} fill={ORANGE} />
        ))}
      </G>
      <Use href="#logo-e" fill="none" stroke={INK} strokeWidth={3} strokeLinejoin="round" />
      <Rect x={16} y={16} width={5} height={11} rx={2.5} fill={rings} />
      <Rect x={39} y={16} width={5} height={11} rx={2.5} fill={rings} />
    </Svg>
  );
}
