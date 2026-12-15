// A drawing of a drill from above. Dashed blue arrows show where the ball goes, and solid green ones where the player
// moves. A drill done around one player is drawn close up, with them facing the bottom of the picture; drills that
// cover more of the floor show the basket or the goal at the top, or the whole court or field from above. Exercises like squats and jumps
// are drawn from the side instead, as a stick figure facing right. Drawn in a 200 by 160 box.
import { View } from 'react-native';
import Svg, { Circle, Ellipse, G, Line, Path, Polygon, Rect, Text as SvgText } from 'react-native-svg';

import { useTheme } from '../theme';

const W = 200;
const H = 160;
const BALL = '#e8590c';
const BALL_LINE = '#7a2e05';
const CONE = '#fab005';
// Close-ups of one player are scaled up from the middle so the player fills more of the box.
const PLAYER_ZOOM = 1.3;
const CLOSE_UPS = new Set([
  'pound', 'crossover', 'between-legs', 'behind-back', 'figure-8', 'spider', 'two-ball',
  'jab-step', 'rip-through', 'spin-move', 'stance',
  'inside-outside', 'step-over', 'toe-taps', 'sole-rolls',
]);

type Point = [number, number];

export function DrillPicture({ drill, width }: { drill: string; width: number }) {
  const { t } = useTheme();
  const draw = DRAWINGS[drill];
  const zoom = CLOSE_UPS.has(drill) ? PLAYER_ZOOM : 1;
  return (
    <View accessibilityRole="image" accessibilityLabel="Drawing of the drill" style={{ width, height: (width * H) / W }}>
      <Svg width="100%" height="100%" viewBox={`0 0 ${W} ${H}`}>
        <Rect x={1} y={1} width={W - 2} height={H - 2} rx={10} fill={t.background} stroke={t.grid} strokeWidth={2} />
        <G transform={`translate(${W / 2} ${H / 2}) scale(${zoom}) translate(${-W / 2} ${-H / 2})`}>
          {draw?.({ body: t.mutedStrong, shoulders: t.control, path: t.accent, move: t.series[2], floor: t.border, badgeText: t.surface })}
        </G>
      </Svg>
    </View>
  );
}

type Colors = { body: string; shoulders: string; path: string; move: string; floor: string; badgeText: string };

// The player from above: shoulders, head, and feet.
function Player({ c, feet = [[86, 94], [114, 94]], y = 72 }: { c: Colors; feet?: Point[]; y?: number }) {
  return (
    <G>
      {feet.map(([x, fy]) => (
        <Ellipse key={`${x},${fy}`} cx={x} cy={fy} rx={5} ry={8} fill={c.body} />
      ))}
      <Ellipse cx={100} cy={y} rx={28} ry={10} fill={c.shoulders} stroke={c.body} strokeWidth={2} />
      <Circle cx={100} cy={y} r={9} fill={c.body} />
    </G>
  );
}

function Ball({ at: [x, y], faded, bounce }: { at: Point; faded?: boolean; bounce?: boolean }) {
  return (
    <G opacity={faded ? 0.35 : 1}>
      {bounce && <Circle cx={x} cy={y} r={13} fill="none" stroke={BALL} strokeWidth={1.5} strokeDasharray="3 3" />}
      {bounce && <Circle cx={x} cy={y} r={19} fill="none" stroke={BALL} strokeWidth={1} strokeDasharray="3 4" opacity={0.6} />}
      <Circle cx={x} cy={y} r={7} fill={BALL} stroke={BALL_LINE} strokeWidth={1} />
      <Line x1={x - 7} y1={y} x2={x + 7} y2={y} stroke={BALL_LINE} strokeWidth={0.8} />
      <Line x1={x} y1={y - 7} x2={x} y2={y + 7} stroke={BALL_LINE} strokeWidth={0.8} />
    </G>
  );
}

function SoccerBall({ at: [x, y], faded }: { at: Point; faded?: boolean }) {
  const patch = [0, 1, 2, 3, 4].map((i) => {
    const angle = ((i * 72 - 90) * Math.PI) / 180;
    return `${x + 3 * Math.cos(angle)},${y + 3 * Math.sin(angle)}`;
  });
  return (
    <G opacity={faded ? 0.35 : 1}>
      <Circle cx={x} cy={y} r={7} fill="#ffffff" stroke="#212529" strokeWidth={1} />
      <Polygon points={patch.join(' ')} fill="#212529" />
    </G>
  );
}

// Something drawn around the default player instead, moved so the player's middle is at `at`, and scaled. `up` turns
// it around, so a player faces the top of the picture.
function At({
  at: [x, y],
  scale = 1,
  up,
  faded,
  children,
}: {
  at: Point;
  scale?: number;
  up?: boolean;
  faded?: boolean;
  children: React.ReactNode;
}) {
  return (
    <G transform={`translate(${x} ${y}) scale(${scale}) rotate(${up ? 180 : 0}) translate(-100 -82)`} opacity={faded ? 0.45 : 1}>
      {children}
    </G>
  );
}

// A path with arrowheads at the given tips. Each tip is [point, a point just before it].
function Trail({ color, dashed, d, tips }: { color: string; dashed: boolean; d: string; tips: [Point, Point][] }) {
  return (
    <G>
      <Path d={d} fill="none" stroke={color} strokeWidth={2} strokeDasharray={dashed ? '5 4' : undefined} />
      {tips.map(([tip, from]) => (
        <Polygon key={tip.join()} points={arrowhead(tip, from)} fill={color} />
      ))}
    </G>
  );
}

// Where the ball goes.
const BallPath = ({ c, d, tips }: { c: Colors; d: string; tips: [Point, Point][] }) => <Trail color={c.path} dashed d={d} tips={tips} />;

// Where the player goes.
const MovePath = ({ c, d, tips }: { c: Colors; d: string; tips: [Point, Point][] }) => <Trail color={c.move} dashed={false} d={d} tips={tips} />;

// Both ends of a straight line get arrowheads: back and forth.
const both = (a: Point, b: Point): [Point, Point][] => [
  [b, a],
  [a, b],
];

// A footprint, for showing where feet land.
function Foot({ c, at: [x, y], faded }: { c: Colors; at: Point; faded?: boolean }) {
  return <Ellipse cx={x} cy={y} rx={5} ry={8} fill={c.body} opacity={faded ? 0.35 : 1} />;
}

// The basket at the top of the picture, with the lane and the free throw line.
function Hoop({ c }: { c: Colors }) {
  return (
    <G>
      <Line x1={4} y1={8} x2={196} y2={8} stroke={c.floor} strokeWidth={2} />
      <Path d="M76 8 L76 86 L124 86 L124 8" fill="none" stroke={c.floor} strokeWidth={2} />
      <Path d="M76 86 A24 24 0 0 0 124 86" fill="none" stroke={c.floor} strokeWidth={2} />
      <Line x1={88} y1={13} x2={112} y2={13} stroke={c.body} strokeWidth={3} />
      <Circle cx={100} cy={21} r={6} fill="none" stroke={BALL} strokeWidth={2} />
    </G>
  );
}

// The goal at the top of the picture, with the goal box, the penalty box, and the penalty spot.
function Goal({ c }: { c: Colors }) {
  return (
    <G fill="none" stroke={c.floor} strokeWidth={2}>
      <Line x1={4} y1={12} x2={196} y2={12} />
      <Path d="M50 12 L50 36 L150 36 L150 12" />
      <Path d="M14 12 L14 92 L186 92 L186 12" />
      <Path d="M76 92 A28 28 0 0 0 124 92" />
      <Circle cx={100} cy={68} r={1.5} fill={c.floor} />
      <Path d="M70 12 L70 4 L130 4 L130 12" stroke={c.body} strokeWidth={3} />
    </G>
  );
}

// A wall across the top, for passing against.
function Wall({ c }: { c: Colors }) {
  return (
    <G>
      <Rect x={14} y={8} width={172} height={8} fill={c.floor} />
      <Rect x={92} y={16} width={16} height={6} fill="none" stroke={c.path} strokeWidth={1.5} />
    </G>
  );
}

// The whole court from above, lying sideways: baselines at the left and right, sidelines at the top and bottom.
// The near free throw line is at x 48, half court at 100, the far free throw line at 152.
function FullCourt({ c }: { c: Colors }) {
  return (
    <G fill="none" stroke={c.floor} strokeWidth={2}>
      <Rect x={12} y={24} width={176} height={112} />
      <Line x1={100} y1={24} x2={100} y2={136} />
      <Circle cx={100} cy={80} r={12} />
      <Rect x={12} y={62} width={36} height={36} />
      <Rect x={152} y={62} width={36} height={36} />
      <Line x1={17} y1={73} x2={17} y2={87} stroke={c.body} strokeWidth={3} />
      <Line x1={183} y1={73} x2={183} y2={87} stroke={c.body} strokeWidth={3} />
      <Circle cx={22} cy={80} r={3} stroke={BALL} />
      <Circle cx={178} cy={80} r={3} stroke={BALL} />
    </G>
  );
}

// The whole field from above, lying sideways: goal lines at the left and right, sidelines at the top and bottom.
// The near penalty box ends at x 38, halfway is at 100, and the far penalty box starts at 162.
function SoccerField({ c }: { c: Colors }) {
  return (
    <G fill="none" stroke={c.floor} strokeWidth={2}>
      <Rect x={12} y={24} width={176} height={112} />
      <Line x1={100} y1={24} x2={100} y2={136} />
      <Circle cx={100} cy={80} r={14} />
      <Rect x={12} y={48} width={26} height={64} />
      <Rect x={162} y={48} width={26} height={64} />
      <Rect x={12} y={66} width={9} height={28} />
      <Rect x={179} y={66} width={9} height={28} />
      <Line x1={10} y1={74} x2={10} y2={86} stroke={c.body} strokeWidth={3} />
      <Line x1={190} y1={74} x2={190} y2={86} stroke={c.body} strokeWidth={3} />
    </G>
  );
}

// A stick figure from the side or front: a head, a body from neck to hip, and arms and legs as lines through their
// joints. Limbs on the far side are drawn lighter.
function Body({
  c,
  head,
  neck,
  hip,
  limbs,
  far = [],
  faded,
}: {
  c: Colors;
  head: Point;
  neck: Point;
  hip: Point;
  limbs: Point[][];
  far?: Point[][];
  faded?: boolean;
}) {
  const line = (points: Point[]) => 'M' + points.map((p) => p.join(' ')).join(' L');
  return (
    <G opacity={faded ? 0.4 : 1} fill="none" stroke={c.body} strokeWidth={5} strokeLinecap="round" strokeLinejoin="round">
      {far.map((limb) => (
        <Path key={limb.join()} d={line(limb)} opacity={0.45} />
      ))}
      <Path d={line([neck, hip])} />
      {limbs.map((limb) => (
        <Path key={limb.join()} d={line(limb)} />
      ))}
      <Circle cx={head[0]} cy={head[1]} r={8} fill={c.body} stroke="none" />
    </G>
  );
}

// The floor under a stick figure.
const Floor = ({ c }: { c: Colors }) => <Line x1={14} y1={142} x2={186} y2={142} stroke={c.floor} strokeWidth={2} />;

// A shadow on the floor, under someone in the air.
const Shadow = ({ c, x }: { c: Colors; x: number }) => <Ellipse cx={x} cy={142} rx={18} ry={3} fill={c.floor} />;

// A line on the floor.
const FloorLine = ({ c, from: [x1, y1], to: [x2, y2] }: { c: Colors; from: Point; to: Point }) => (
  <Line x1={x1} y1={y1} x2={x2} y2={y2} stroke={c.floor} strokeWidth={3} />
);

function arrowhead([x, y]: Point, [fx, fy]: Point) {
  const angle = Math.atan2(y - fy, x - fx);
  const back = (side: number) => [x - 9 * Math.cos(angle) - side * 4.5 * Math.sin(angle), y - 9 * Math.sin(angle) + side * 4.5 * Math.cos(angle)];
  return [[x, y], back(1), back(-1)].map((p) => p.join(',')).join(' ');
}

function Badge({ c, at: [x, y], label }: { c: Colors; at: Point; label: string }) {
  return (
    <G>
      <Circle cx={x} cy={y} r={label.length > 1 ? 9 : 7} fill={c.path} />
      <SvgText x={x} y={y + 3.5} fontSize={10} fontWeight="700" fill={c.badgeText} textAnchor="middle">
        {label}
      </SvgText>
    </G>
  );
}

function Cone({ at: [x, y] }: { at: Point }) {
  return <Polygon points={`${x},${y - 8} ${x - 7},${y + 6} ${x + 7},${y + 6}`} fill={CONE} stroke="#946200" strokeWidth={1} />;
}

// Piano drills: two octaves of keyboard from above, from C, with a dot on each of the drill's keys and, in it, the
// finger that plays it (1 is the thumb). Keys are counted in half steps from the first C, so 12 is the next C.
const KEY_W = 180 / 14;
const NATURALS = [0, 2, 4, 5, 7, 9, 11];

function keyAt(key: number) {
  const octave = Math.floor(key / 12);
  const note = key % 12;
  const white = NATURALS.indexOf(note);
  if (white >= 0) return { black: false, x: 10 + (octave * 7 + white) * KEY_W };
  // A black key sits over the line between the white keys either side of it.
  return { black: true, x: 10 + (octave * 7 + NATURALS.indexOf(note - 1) + 1) * KEY_W - 4 };
}

function Keyboard({
  c,
  keys = [],
  fingers = {},
  labels = {},
  arrow,
}: {
  c: Colors;
  keys?: number[];
  fingers?: Record<number, string>;
  // Words above a key, like a chord's name.
  labels?: Record<number, string>;
  // Which way the hands move: up the keyboard and back, or out from the middle.
  arrow?: 'both' | 'right' | 'out';
}) {
  const all = Array.from({ length: 24 }, (_, i) => i).map((key) => ({ key, ...keyAt(key) }));
  const top = 44;
  return (
    <G>
      {all.filter((k) => !k.black).map((k) => (
        <Rect key={k.key} x={k.x} y={top} width={KEY_W} height={84} fill="#fff" stroke={c.body} strokeWidth={1} />
      ))}
      {all.filter((k) => k.black).map((k) => (
        <Rect key={k.key} x={k.x} y={top} width={8} height={50} rx={1} fill={c.body} />
      ))}
      {keys.map((key) => {
        const at = keyAt(key);
        const x = at.x + (at.black ? 4 : KEY_W / 2);
        const y = at.black ? top + 40 : top + 72;
        return (
          <G key={key}>
            <Circle cx={x} cy={y} r={at.black ? 4.5 : 5.5} fill={c.path} />
            {fingers[key] && (
              <SvgText x={x} y={y + 3} fontSize={8} fontWeight="700" fill={c.badgeText} textAnchor="middle">
                {fingers[key]}
              </SvgText>
            )}
          </G>
        );
      })}
      {Object.entries(labels).map(([key, label]) => {
        const at = keyAt(Number(key));
        return (
          <SvgText key={key} x={at.x + (at.black ? 4 : KEY_W / 2)} y={top - 8} fontSize={11} fontWeight="700" fill={c.body} textAnchor="middle">
            {label}
          </SvgText>
        );
      })}
      {arrow && <KeyArrow c={c} arrow={arrow} />}
    </G>
  );
}

function KeyArrow({ c, arrow }: { c: Colors; arrow: 'both' | 'right' | 'out' }) {
  const y = 144;
  const head = (x: number, dir: 1 | -1) => <Polygon points={`${x},${y} ${x - 7 * dir},${y - 4} ${x - 7 * dir},${y + 4}`} fill={c.move} />;
  const [from, to] = arrow === 'out' ? [100, 180] : [30, 170];
  return (
    <G>
      <Line x1={arrow === 'out' ? 20 : from} y1={y} x2={to} y2={y} stroke={c.move} strokeWidth={2.5} />
      {head(to, 1)}
      {arrow !== 'right' && head(arrow === 'out' ? 20 : from, -1)}
    </G>
  );
}

// Reading drills: a line of music, a treble staff with notes on it.
function Staff({ c, notes = [], label }: { c: Colors; notes?: [number, number][]; label?: string }) {
  const lines = [50, 60, 70, 80, 90];
  return (
    <G>
      {lines.map((y) => (
        <Line key={y} x1={16} y1={y} x2={184} y2={y} stroke={c.body} strokeWidth={1} />
      ))}
      <Line x1={16} y1={50} x2={16} y2={90} stroke={c.body} strokeWidth={1.5} />
      <Line x1={184} y1={50} x2={184} y2={90} stroke={c.body} strokeWidth={1.5} />
      <SvgText x={24} y={84} fontSize={34} fill={c.body}>
        𝄞
      </SvgText>
      {notes.map(([x, y]) => (
        <G key={`${x},${y}`}>
          <Ellipse cx={x} cy={y} rx={6} ry={4.5} fill={c.path} transform={`rotate(-20 ${x} ${y})`} />
          <Line x1={x + 5.5} y1={y - 1} x2={x + 5.5} y2={y - 30} stroke={c.path} strokeWidth={1.5} />
        </G>
      ))}
      {label && (
        <SvgText x={100} y={124} fontSize={13} fontWeight="700" fill={c.move} textAnchor="middle">
          {label}
        </SvgText>
      )}
    </G>
  );
}

// Notes for the staff pictures: a short tune climbing and falling.
const TUNE: [number, number][] = [[62, 85], [82, 80], [102, 75], [122, 70], [142, 75], [162, 80]];

// Karate: a stick figure facing right, in a front stance (left leg forward) unless the drill says otherwise.
const FRONT_STANCE = { head: [98, 36] as Point, neck: [96, 46] as Point, hip: [92, 88] as Point };
const FRONT_LEGS: Point[][] = [
  [[92, 88], [118, 108], [124, 140]],
  [[92, 88], [66, 114], [48, 140]],
];
// Hands up, guarding the face, for kicks and sparring.
const GUARD: Point[][] = [[[100, 46], [116, 58], [120, 44]]];
const GUARD_FAR: Point[][] = [[[100, 46], [94, 64], [104, 58]]];
// The far fist pulled back to the hip, as each technique is thrown.
const HIP_FIST: Point[][] = [[[96, 48], [82, 66], [88, 84]]];

// Krav Maga: the rear hand stays up guarding the face, not pulled back to the hip.
const FACE_GUARD: Point[][] = [[[96, 48], [108, 60], [112, 46]]];
// A heavy bag hanging at the right.
function Bag({ c }: { c: Colors }) {
  return (
    <G>
      <Line x1={170} y1={8} x2={170} y2={26} stroke={c.floor} strokeWidth={2} />
      <Rect x={158} y={26} width={24} height={86} rx={6} fill={c.floor} stroke={c.body} strokeWidth={1.5} />
    </G>
  );
}

const DRAWINGS: Record<string, (c: Colors) => React.ReactNode> = {
  // Shooting
  'form-shooting': (c) => (
    <>
      <Hoop c={c} />
      <At at={[100, 66]} scale={0.6}>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M106 52 Q120 28 104 25" tips={[[[104, 25], [120, 28]]]} />
    </>
  ),
  'free-throws': (c) => (
    <>
      <Hoop c={c} />
      <At at={[100, 104]} scale={0.6}>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M104 88 Q138 44 105 26" tips={[[[105, 26], [138, 44]]]} />
    </>
  ),
  'elbow-shots': (c) => (
    <>
      <Hoop c={c} />
      <At at={[124, 100]} scale={0.5}>
        <Player c={c} />
      </At>
      <At at={[76, 100]} scale={0.5} faded>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M124 88 Q130 44 106 25" tips={[[[106, 25], [130, 44]]]} />
      <Badge c={c} at={[146, 96]} label="1" />
      <Badge c={c} at={[54, 96]} label="2" />
    </>
  ),
  'pull-up': (c) => (
    <>
      <Hoop c={c} />
      <Ball at={[174, 136]} />
      <MovePath c={c} d="M166 128 Q150 104 140 96" tips={[[[140, 96], [150, 104]]]} />
      <Foot c={c} at={[124, 96]} />
      <Foot c={c} at={[138, 96]} />
      <BallPath c={c} d="M130 82 Q134 42 106 25" tips={[[[106, 25], [134, 42]]]} />
    </>
  ),
  'around-the-world': (c) => (
    <>
      <Hoop c={c} />
      <MovePath c={c} d="M169 40 A72 72 0 0 1 31 40" tips={[[[31, 40], [34, 52]]]} />
      <Badge c={c} at={[158, 30]} label="1" />
      <Badge c={c} at={[143, 64]} label="2" />
      <Badge c={c} at={[100, 80]} label="3" />
      <Badge c={c} at={[57, 64]} label="4" />
      <Badge c={c} at={[42, 30]} label="5" />
    </>
  ),
  'five-spot-threes': (c) => (
    <>
      <Hoop c={c} />
      <Path d="M34 8 L34 44 A70 70 0 0 0 166 44 L166 8" fill="none" stroke={c.floor} strokeWidth={2} />
      <Badge c={c} at={[178, 30]} label="1" />
      <Badge c={c} at={[162, 90]} label="2" />
      <Badge c={c} at={[100, 102]} label="3" />
      <Badge c={c} at={[38, 90]} label="4" />
      <Badge c={c} at={[22, 30]} label="5" />
      <Ball at={[178, 48]} />
    </>
  ),

  // Ball handling
  pound: (c) => (
    <>
      <Player c={c} />
      <Ball at={[138, 108]} bounce />
    </>
  ),
  crossover: (c) => (
    <>
      <Player c={c} />
      <BallPath c={c} d="M132 112 Q100 140 70 114" tips={[[[70, 114], [100, 140]]]} />
      <Ball at={[138, 108]} />
      <Ball at={[62, 108]} faded />
    </>
  ),
  'between-legs': (c) => (
    <>
      <Player c={c} feet={[[84, 106], [116, 84]]} />
      <BallPath c={c} d="M134 112 Q100 94 68 82" tips={[[[68, 82], [100, 94]]]} />
      <Ball at={[140, 114]} />
      <Ball at={[60, 80]} faded />
    </>
  ),
  'behind-back': (c) => (
    <>
      <Player c={c} />
      <BallPath c={c} d="M132 84 Q100 28 68 84" tips={[[[68, 84], [100, 28]]]} />
      <Ball at={[140, 90]} />
      <Ball at={[60, 90]} faded />
    </>
  ),
  'figure-8': (c) => (
    <>
      <Player c={c} feet={[[74, 100], [126, 100]]} y={56} />
      <BallPath
        c={c}
        d="M100 100 C100 76 50 76 50 100 C50 124 100 124 100 100 C100 76 150 76 150 100 C150 124 100 124 100 100"
        tips={[
          [[50, 100], [50, 76]],
          [[150, 100], [150, 76]],
        ]}
      />
      <Ball at={[100, 118]} />
    </>
  ),
  spider: (c) => (
    <>
      <Player c={c} feet={[[76, 94], [124, 94]]} y={60} />
      <Ball at={[100, 102]} />
      <Badge c={c} at={[89, 118]} label="1" />
      <Badge c={c} at={[111, 118]} label="2" />
      <Badge c={c} at={[89, 87]} label="3" />
      <Badge c={c} at={[111, 87]} label="4" />
    </>
  ),
  'two-ball': (c) => (
    <>
      <Player c={c} />
      <Ball at={[140, 106]} bounce />
      <Ball at={[60, 106]} bounce />
    </>
  ),
  'cone-weave': (c) => (
    <>
      {[136, 108, 80, 52, 24].map((y) => (
        <Cone key={y} at={[100, y]} />
      ))}
      <BallPath
        c={c}
        d="M100 156 C70 150 70 122 100 122 C130 122 130 94 100 94 C70 94 70 66 100 66 C130 66 130 38 100 38 C70 38 70 10 100 10"
        tips={[[[100, 10], [70, 10]]]}
      />
      <Ball at={[118, 150]} />
    </>
  ),
  // Finishing
  mikan: (c) => (
    <>
      <Hoop c={c} />
      <At at={[100, 58]} scale={0.6}>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M126 50 Q122 24 108 22" tips={[[[108, 22], [122, 24]]]} />
      <BallPath c={c} d="M74 50 Q78 24 92 22" tips={[[[92, 22], [78, 24]]]} />
      <Badge c={c} at={[134, 56]} label="1" />
      <Badge c={c} at={[66, 56]} label="2" />
    </>
  ),
  'reverse-mikan': (c) => (
    <>
      <Hoop c={c} />
      <At at={[100, 58]} scale={0.6}>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M124 48 Q104 40 92 22" tips={[[[92, 22], [104, 40]]]} />
      <BallPath c={c} d="M76 48 Q96 40 108 22" tips={[[[108, 22], [96, 40]]]} />
      <Badge c={c} at={[134, 56]} label="1" />
      <Badge c={c} at={[66, 56]} label="2" />
    </>
  ),
  'power-layup': (c) => (
    <>
      <Hoop c={c} />
      <MovePath c={c} d="M168 128 Q150 80 132 60" tips={[[[132, 60], [150, 80]]]} />
      <Ball at={[172, 136]} />
      <Foot c={c} at={[122, 50]} />
      <Foot c={c} at={[136, 50]} />
      <BallPath c={c} d="M124 38 L108 25" tips={[[[108, 25], [124, 38]]]} />
    </>
  ),
  'euro-step': (c) => (
    <>
      <Hoop c={c} />
      <Cone at={[132, 80]} />
      <MovePath c={c} d="M172 146 L140 104 L160 70" tips={[[[160, 70], [140, 104]]]} />
      <Badge c={c} at={[140, 104]} label="1" />
      <Badge c={c} at={[162, 62]} label="2" />
      <BallPath c={c} d="M152 54 Q130 30 108 23" tips={[[[108, 23], [130, 30]]]} />
    </>
  ),
  floater: (c) => (
    <>
      <Hoop c={c} />
      <Cone at={[100, 54]} />
      <At at={[112, 112]} scale={0.6}>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M112 98 L112 82" tips={[[[112, 82], [112, 98]]]} />
      <BallPath c={c} d="M114 76 Q140 40 106 23" tips={[[[106, 23], [140, 40]]]} />
    </>
  ),
  'drop-step': (c) => (
    <>
      <Hoop c={c} />
      <Cone at={[118, 48]} />
      <At at={[140, 58]} scale={0.5}>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M152 64 Q166 36 136 32" tips={[[[136, 32], [166, 36]]]} />
      <BallPath c={c} d="M128 30 L108 23" tips={[[[108, 23], [128, 30]]]} />
    </>
  ),

  // Footwork
  'jump-stop': (c) => (
    <>
      <Foot c={c} at={[106, 146]} faded />
      <Foot c={c} at={[94, 128]} faded />
      <Foot c={c} at={[106, 110]} faded />
      <MovePath c={c} d="M100 150 L100 84" tips={[[[100, 84], [100, 150]]]} />
      <Foot c={c} at={[86, 66]} />
      <Foot c={c} at={[114, 66]} />
      <Line x1={74} y1={52} x2={126} y2={52} stroke={c.move} strokeWidth={3} />
    </>
  ),
  pivots: (c) => (
    <>
      <Circle cx={88} cy={92} r={12} fill="none" stroke={c.path} strokeWidth={2} />
      <Foot c={c} at={[88, 92]} />
      <Foot c={c} at={[132, 92]} />
      <Foot c={c} at={[88, 48]} faded />
      <Foot c={c} at={[88, 136]} faded />
      <MovePath c={c} d="M132 82 A44 44 0 0 0 98 50" tips={[[[98, 50], [106, 52]]]} />
      <MovePath c={c} d="M132 102 A44 44 0 0 1 98 134" tips={[[[98, 134], [106, 132]]]} />
    </>
  ),
  'jab-step': (c) => (
    <>
      <Player c={c} />
      <Ball at={[124, 84]} />
      <MovePath c={c} d="M114 106 L124 128" tips={both([114, 106], [124, 128])} />
    </>
  ),
  'rip-through': (c) => (
    <>
      <Player c={c} />
      <Ball at={[132, 84]} faded />
      <BallPath c={c} d="M126 92 Q100 124 74 92" tips={[[[74, 92], [100, 124]]]} />
      <Ball at={[68, 84]} />
      <MovePath c={c} d="M86 104 L72 132" tips={[[[72, 132], [86, 104]]]} />
    </>
  ),
  'line-hops': (c) => (
    <>
      <FloorLine c={c} from={[100, 24]} to={[100, 140]} />
      <Foot c={c} at={[70, 88]} faded />
      <Foot c={c} at={[84, 88]} faded />
      <Foot c={c} at={[116, 88]} />
      <Foot c={c} at={[130, 88]} />
      <MovePath c={c} d="M78 70 Q100 40 122 70" tips={[
          [[122, 70], [100, 46]],
          [[78, 70], [100, 46]],
        ]}
      />
    </>
  ),
  'spin-move': (c) => (
    <>
      <Cone at={[100, 132]} />
      <Player c={c} />
      <Ball at={[134, 96]} />
      <MovePath c={c} d="M100 122 A40 40 0 1 1 140 82" tips={[[[140, 82], [139, 75]]]} />
    </>
  ),

  // Passing
  'chest-pass': (c) => (
    <>
      <Wall c={c} />
      <At at={[100, 124]} scale={0.7}>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M100 104 L100 26" tips={both([100, 104], [100, 26])} />
    </>
  ),
  'bounce-pass': (c) => (
    <>
      <Wall c={c} />
      <At at={[100, 124]} scale={0.7}>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M100 104 L100 54 L100 26" tips={[[[100, 26], [100, 54]]]} />
      <Circle cx={100} cy={54} r={6} fill="none" stroke={BALL} strokeWidth={1.5} />
    </>
  ),
  'overhead-pass': (c) => (
    <>
      <Wall c={c} />
      <At at={[100, 124]} scale={0.7}>
        <Player c={c} />
      </At>
      <Ball at={[100, 104]} />
      <BallPath c={c} d="M106 96 Q140 60 104 26" tips={[[[104, 26], [140, 60]]]} />
    </>
  ),
  'one-hand-push': (c) => (
    <>
      <Wall c={c} />
      <At at={[100, 124]} scale={0.7}>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M124 108 L108 26" tips={[[[108, 26], [124, 108]]]} />
      <BallPath c={c} d="M76 108 L92 26" tips={[[[92, 26], [76, 108]]]} />
      <Badge c={c} at={[132, 116]} label="R" />
      <Badge c={c} at={[68, 116]} label="L" />
    </>
  ),
  'baseball-pass': (c) => (
    <>
      <At at={[40, 128]} scale={0.55}>
        <Player c={c} />
      </At>
      <At at={[160, 34]} scale={0.55} faded>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M52 112 Q60 40 146 40" tips={[[[146, 40], [60, 40]]]} />
    </>
  ),
  'moving-passes': (c) => (
    <>
      <At at={[56, 134]} scale={0.5}>
        <Player c={c} />
      </At>
      <At at={[144, 134]} scale={0.5} faded>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M56 114 L56 16" tips={[[[56, 16], [56, 114]]]} />
      <MovePath c={c} d="M144 114 L144 16" tips={[[[144, 16], [144, 114]]]} />
      <BallPath
        c={c}
        d="M64 104 L136 82 L64 60 L136 38"
        tips={[
          [[136, 82], [64, 104]],
          [[64, 60], [136, 82]],
          [[136, 38], [64, 60]],
        ]}
      />
    </>
  ),

  // Defense
  stance: (c) => (
    <>
      <Player c={c} feet={[[74, 100], [126, 100]]} />
      <Circle cx={62} cy={88} r={6} fill={c.body} />
      <Circle cx={138} cy={88} r={6} fill={c.body} />
      <Line x1={72} y1={74} x2={64} y2={84} stroke={c.body} strokeWidth={3} />
      <Line x1={128} y1={74} x2={136} y2={84} stroke={c.body} strokeWidth={3} />
    </>
  ),
  'lane-slides': (c) => (
    <>
      <FloorLine c={c} from={[52, 24]} to={[52, 140]} />
      <FloorLine c={c} from={[148, 24]} to={[148, 140]} />
      <At at={[100, 76]} scale={0.7}>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M58 118 L142 118" tips={both([58, 118], [142, 118])} />
    </>
  ),
  closeout: (c) => (
    <>
      <Cone at={[100, 28]} />
      <At at={[100, 132]} scale={0.55}>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M100 116 L100 74" tips={[[[100, 74], [100, 116]]]} />
      <Foot c={c} at={[92, 64]} faded />
      <Foot c={c} at={[108, 58]} faded />
      <Foot c={c} at={[92, 52]} />
      <Foot c={c} at={[108, 46]} />
    </>
  ),
  zigzag: (c) => (
    <>
      {([[60, 126], [140, 98], [60, 70], [140, 42]] as Point[]).map((at) => (
        <Cone key={at.join()} at={at} />
      ))}
      <MovePath c={c} d="M100 152 L66 132 L134 104 L66 76 L134 48 L100 22" tips={[[[100, 22], [134, 48]]]} />
    </>
  ),
  mirror: (c) => (
    <>
      <At at={[100, 40]} scale={0.6} faded>
        <Player c={c} />
      </At>
      <At at={[100, 116]} scale={0.6}>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M54 64 L146 64" tips={both([54, 64], [146, 64])} />
      <MovePath c={c} d="M54 144 L146 144" tips={both([54, 144], [146, 144])} />
    </>
  ),
  'box-out': (c) => (
    <>
      <Hoop c={c} />
      <At at={[100, 124]} scale={0.6} faded>
        <Player c={c} />
      </At>
      <At at={[100, 96]} scale={0.6}>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M128 86 Q138 108 120 114" tips={[[[120, 114], [138, 108]]]} />
      <Ball at={[124, 36]} />
    </>
  ),
  // Speed
  'full-court-sprint': (c) => (
    <>
      <FullCourt c={c} />
      <MovePath c={c} d="M14 116 L186 116" tips={[[[186, 116], [14, 116]]]} />
    </>
  ),
  suicides: (c) => (
    <>
      <FullCourt c={c} />
      <MovePath c={c} d="M14 36 L48 36" tips={both([14, 36], [48, 36])} />
      <MovePath c={c} d="M14 56 L100 56" tips={both([14, 56], [100, 56])} />
      <MovePath c={c} d="M14 100 L152 100" tips={both([14, 100], [152, 100])} />
      <MovePath c={c} d="M14 127 L186 127" tips={both([14, 127], [186, 127])} />
      <Badge c={c} at={[60, 36]} label="1" />
      <Badge c={c} at={[112, 56]} label="2" />
      <Badge c={c} at={[164, 100]} label="3" />
      <Badge c={c} at={[176, 116]} label="4" />
    </>
  ),
  seventeens: (c) => (
    <>
      <FullCourt c={c} />
      <MovePath
        c={c}
        d="M40 132 L56 28 L72 132 L88 28 L104 132 L120 28 L136 132 L152 28"
        tips={[[[152, 28], [136, 132]]]}
      />
      <Badge c={c} at={[170, 46]} label="17" />
    </>
  ),
  'sprint-backpedal': (c) => (
    <>
      <FullCourt c={c} />
      <MovePath c={c} d="M14 50 L100 50" tips={[[[100, 50], [14, 50]]]} />
      <MovePath c={c} d="M100 112 L14 112" tips={[[[14, 112], [100, 112]]]} />
      <Badge c={c} at={[58, 40]} label="1" />
      <Badge c={c} at={[58, 122]} label="2" />
    </>
  ),
  'pro-agility': (c) => (
    <>
      <FloorLine c={c} from={[40, 30]} to={[40, 130]} />
      <FloorLine c={c} from={[100, 30]} to={[100, 130]} />
      <FloorLine c={c} from={[160, 30]} to={[160, 130]} />
      <MovePath c={c} d="M100 122 L156 106 L44 74 L100 44" tips={[[[100, 44], [44, 74]]]} />
      <Badge c={c} at={[168, 112]} label="1" />
      <Badge c={c} at={[30, 68]} label="2" />
      <Badge c={c} at={[112, 38]} label="3" />
    </>
  ),
  'dribble-sprint': (c) => (
    <>
      <FullCourt c={c} />
      <Ball at={[28, 112]} />
      <MovePath c={c} d="M38 112 L186 112" tips={[[[186, 112], [38, 112]]]} />
      <BallPath c={c} d="M38 124 L62 118 L86 124 L110 118 L134 124 L158 118 L182 124" tips={[]} />
    </>
  ),

  // Agility
  'jump-rope': (c) => (
    <>
      <Line x1={14} y1={148} x2={186} y2={148} stroke={c.floor} strokeWidth={2} />
      <Path d="M76 92 C56 160 144 160 124 92" fill="none" stroke={c.path} strokeWidth={2} />
      <Body
        c={c}
        head={[100, 34]}
        neck={[100, 44]}
        hip={[100, 90]}
        limbs={[
          [[100, 90], [92, 112], [90, 134]],
          [[100, 90], [108, 112], [110, 134]],
          [[100, 46], [84, 70], [76, 92]],
          [[100, 46], [116, 70], [124, 92]],
        ]}
      />
    </>
  ),
  'agility-ladder': (c) => (
    <>
      <G stroke={c.floor} strokeWidth={2}>
        <Line x1={70} y1={12} x2={70} y2={148} />
        <Line x1={130} y1={12} x2={130} y2={148} />
        {[12, 34, 56, 78, 100, 122, 144].map((y) => (
          <Line key={y} x1={70} y1={y} x2={130} y2={y} />
        ))}
      </G>
      <Foot c={c} at={[90, 133]} faded />
      <Foot c={c} at={[110, 133]} faded />
      <Foot c={c} at={[90, 111]} faded />
      <Foot c={c} at={[110, 111]} faded />
      <Foot c={c} at={[90, 89]} />
      <Foot c={c} at={[110, 89]} />
      <MovePath c={c} d="M152 140 L152 20" tips={[[[152, 20], [152, 140]]]} />
    </>
  ),
  't-drill': (c) => (
    <>
      <Cone at={[100, 142]} />
      <Cone at={[100, 54]} />
      <Cone at={[44, 54]} />
      <Cone at={[156, 54]} />
      <MovePath c={c} d="M108 132 L108 66" tips={[[[108, 66], [108, 132]]]} />
      <MovePath c={c} d="M52 34 L148 34" tips={both([52, 34], [148, 34])} />
      <MovePath c={c} d="M92 66 L92 132" tips={[[[92, 132], [92, 66]]]} />
      <Badge c={c} at={[120, 100]} label="1" />
      <Badge c={c} at={[100, 22]} label="2" />
      <Badge c={c} at={[80, 100]} label="3" />
    </>
  ),
  'box-drill': (c) => (
    <>
      {([[56, 36], [144, 36], [144, 124], [56, 124]] as Point[]).map((at) => (
        <Cone key={at.join()} at={at} />
      ))}
      <MovePath c={c} d="M64 116 L64 46 L136 46 L136 116 L74 116" tips={[[[74, 116], [136, 116]]]} />
      <Badge c={c} at={[44, 80]} label="1" />
      <Badge c={c} at={[100, 28]} label="2" />
      <Badge c={c} at={[156, 80]} label="3" />
      <Badge c={c} at={[100, 134]} label="4" />
    </>
  ),
  carioca: (c) => (
    <>
      {([[30, 84], [48, 72], [66, 84], [84, 96]] as Point[]).map((at) => (
        <Foot key={at.join()} c={c} at={at} faded />
      ))}
      {([[102, 84], [120, 72], [138, 84], [156, 96]] as Point[]).map((at) => (
        <Foot key={at.join()} c={c} at={at} />
      ))}
      <MovePath c={c} d="M30 128 L174 128" tips={[[[174, 128], [30, 128]]]} />
    </>
  ),
  'high-knees': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[100, 34]}
        neck={[100, 44]}
        hip={[100, 88]}
        limbs={[
          [[100, 88], [98, 114], [98, 140]],
          [[100, 88], [126, 84], [124, 110]],
          [[100, 46], [112, 64], [122, 52]],
        ]}
        far={[[[100, 46], [90, 66], [84, 84]]]}
      />
      <MovePath c={c} d="M140 24 L176 24" tips={[[[176, 24], [140, 24]]]} />
    </>
  ),

  // Jumping
  'vertical-jump': (c) => (
    <>
      <Floor c={c} />
      <Shadow c={c} x={100} />
      <Body
        c={c}
        head={[100, 40]}
        neck={[100, 50]}
        hip={[100, 86]}
        limbs={[
          [[100, 86], [104, 104], [100, 124]],
          [[100, 50], [106, 30], [108, 12]],
        ]}
        far={[
          [[100, 86], [96, 104], [94, 122]],
          [[100, 50], [96, 30], [94, 12]],
        ]}
      />
      <MovePath c={c} d="M140 128 L140 64" tips={[[[140, 64], [140, 128]]]} />
    </>
  ),
  'tuck-jumps': (c) => (
    <>
      <Floor c={c} />
      <Shadow c={c} x={104} />
      <Body
        c={c}
        head={[98, 40]}
        neck={[98, 50]}
        hip={[96, 86]}
        limbs={[
          [[96, 86], [120, 68], [110, 94]],
          [[98, 52], [114, 64], [124, 62]],
        ]}
        far={[[[96, 86], [122, 74], [114, 98]]]}
      />
      <MovePath c={c} d="M152 128 L152 72" tips={[[[152, 72], [152, 128]]]} />
    </>
  ),
  'box-jumps': (c) => (
    <>
      <Floor c={c} />
      <Rect x={120} y={100} width={56} height={42} fill={c.shoulders} stroke={c.body} strokeWidth={2} />
      <Body
        c={c}
        faded
        head={[54, 72]}
        neck={[54, 80]}
        hip={[44, 108]}
        limbs={[
          [[44, 108], [64, 114], [60, 140]],
          [[54, 82], [36, 104]],
        ]}
      />
      <MovePath c={c} d="M68 76 Q104 6 136 42" tips={[[[136, 42], [104, 6]]]} />
      <Body
        c={c}
        head={[150, 40]}
        neck={[148, 50]}
        hip={[144, 78]}
        limbs={[
          [[144, 78], [160, 86], [154, 100]],
          [[148, 52], [168, 62]],
        ]}
      />
    </>
  ),
  'broad-jumps': (c) => (
    <>
      <Floor c={c} />
      <Line x1={70} y1={134} x2={70} y2={146} stroke={c.path} strokeWidth={3} />
      <Body
        c={c}
        faded
        head={[52, 72]}
        neck={[52, 80]}
        hip={[42, 108]}
        limbs={[
          [[42, 108], [62, 114], [58, 140]],
          [[52, 82], [34, 104]],
        ]}
      />
      <MovePath c={c} d="M66 76 Q110 10 140 70" tips={[[[140, 70], [110, 10]]]} />
      <Body
        c={c}
        head={[158, 78]}
        neck={[156, 86]}
        hip={[146, 112]}
        limbs={[
          [[146, 112], [166, 116], [162, 140]],
          [[156, 88], [176, 98]],
        ]}
      />
    </>
  ),
  'lateral-bounds': (c) => (
    <>
      <Foot c={c} at={[52, 100]} faded />
      <Foot c={c} at={[148, 100]} />
      <MovePath
        c={c}
        d="M60 88 Q100 40 140 88"
        tips={[
          [[140, 88], [100, 40]],
          [[60, 88], [100, 40]],
        ]}
      />
    </>
  ),
  'rim-touches': (c) => (
    <>
      <Floor c={c} />
      <Line x1={164} y1={8} x2={164} y2={52} stroke={c.body} strokeWidth={4} />
      <Line x1={164} y1={46} x2={142} y2={46} stroke={BALL} strokeWidth={3} />
      <Path d="M144 46 L148 62 M152 46 L152 62 M160 46 L156 62" stroke={c.floor} strokeWidth={1.5} />
      <Shadow c={c} x={112} />
      <Body
        c={c}
        head={[112, 54]}
        neck={[112, 64]}
        hip={[112, 98]}
        limbs={[
          [[112, 98], [116, 116], [112, 134]],
          [[112, 64], [124, 44], [136, 26]],
        ]}
        far={[
          [[112, 98], [108, 116], [106, 132]],
          [[112, 66], [106, 84], [104, 100]],
        ]}
      />
      <MovePath c={c} d="M70 60 L70 120" tips={both([70, 60], [70, 120])} />
    </>
  ),

  // Strength
  squats: (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[104, 62]}
        neck={[98, 72]}
        hip={[80, 108]}
        limbs={[
          [[80, 108], [108, 106], [104, 140]],
          [[98, 74], [132, 80]],
        ]}
        far={[
          [[80, 108], [112, 102], [112, 140]],
          [[98, 72], [134, 74]],
        ]}
      />
      <MovePath c={c} d="M158 70 L158 124" tips={both([158, 70], [158, 124])} />
    </>
  ),
  lunges: (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[100, 50]}
        neck={[100, 60]}
        hip={[100, 100]}
        limbs={[
          [[100, 100], [124, 110], [124, 140]],
          [[100, 62], [112, 80], [104, 98]],
        ]}
        far={[[[100, 100], [86, 132], [64, 138]]]}
      />
      <MovePath c={c} d="M60 24 L140 24" tips={[[[140, 24], [60, 24]]]} />
    </>
  ),
  'push-ups': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[154, 98]}
        neck={[144, 102]}
        hip={[94, 120]}
        limbs={[
          [[94, 120], [66, 130], [38, 140]],
          [[144, 104], [144, 140]],
        ]}
        far={[[[144, 102], [150, 140]]]}
      />
      <MovePath c={c} d="M176 92 L176 132" tips={both([176, 92], [176, 132])} />
    </>
  ),
  plank: (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[152, 114]}
        neck={[140, 118]}
        hip={[90, 129]}
        limbs={[
          [[90, 129], [64, 134], [38, 140]],
          [[140, 120], [140, 140], [160, 140]],
        ]}
        far={[[[140, 118], [146, 140], [166, 140]]]}
      />
    </>
  ),
  'wall-sit': (c) => (
    <>
      <Floor c={c} />
      <Rect x={44} y={20} width={8} height={122} fill={c.floor} />
      <Body
        c={c}
        head={[64, 56]}
        neck={[62, 66]}
        hip={[62, 104]}
        limbs={[
          [[62, 104], [98, 104], [98, 140]],
          [[62, 68], [80, 78], [70, 84]],
        ]}
        far={[[[62, 104], [102, 102], [102, 140]]]}
      />
    </>
  ),
  'calf-raises': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[100, 34]}
        neck={[100, 44]}
        hip={[100, 86]}
        limbs={[
          [[100, 86], [100, 112], [100, 130], [110, 140]],
          [[100, 46], [104, 66], [106, 86]],
        ]}
        far={[
          [[100, 86], [96, 112], [96, 130], [106, 140]],
          [[100, 46], [96, 66], [96, 86]],
        ]}
      />
      <MovePath c={c} d="M136 124 L136 84" tips={[[[136, 84], [136, 124]]]} />
    </>
  ),

  // Soccer shooting. Players face the goal.
  'instep-drive': (c) => (
    <>
      <Goal c={c} />
      <At at={[100, 132]} scale={0.55} up>
        <Player c={c} />
      </At>
      <SoccerBall at={[100, 112]} />
      <BallPath c={c} d="M103 105 Q118 56 120 9" tips={[[[120, 9], [118, 56]]]} />
    </>
  ),
  'side-foot-finish': (c) => (
    <>
      <Goal c={c} />
      <At at={[100, 102]} scale={0.5} up>
        <Player c={c} />
      </At>
      <SoccerBall at={[100, 82]} />
      <BallPath c={c} d="M97 75 L78 9" tips={[[[78, 9], [97, 75]]]} />
      <BallPath c={c} d="M103 75 L122 9" tips={[[[122, 9], [103, 75]]]} />
      <Badge c={c} at={[74, 50]} label="1" />
      <Badge c={c} at={[126, 50]} label="2" />
    </>
  ),
  volleys: (c) => (
    <>
      <Goal c={c} />
      <At at={[100, 132]} scale={0.55} up>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M122 124 Q134 100 110 104" tips={[[[110, 104], [134, 100]]]} />
      <SoccerBall at={[102, 106]} />
      <BallPath c={c} d="M100 98 Q90 52 82 9" tips={[[[82, 9], [90, 52]]]} />
    </>
  ),
  'weak-foot-shooting': (c) => (
    <>
      <Goal c={c} />
      <At at={[100, 132]} scale={0.55} up>
        <Player c={c} />
      </At>
      <SoccerBall at={[90, 112]} />
      <BallPath c={c} d="M89 104 Q76 52 80 9" tips={[[[80, 9], [76, 52]]]} />
    </>
  ),

  // Dribbling
  'cone-dribble': (c) => (
    <>
      {[136, 108, 80, 52, 24].map((y) => (
        <Cone key={y} at={[100, y]} />
      ))}
      <BallPath
        c={c}
        d="M100 156 C70 150 70 122 100 122 C130 122 130 94 100 94 C70 94 70 66 100 66 C130 66 130 38 100 38 C70 38 70 10 100 10"
        tips={[[[100, 10], [70, 10]]]}
      />
      <SoccerBall at={[118, 150]} />
    </>
  ),
  'inside-outside': (c) => (
    <>
      <Player c={c} />
      <SoccerBall at={[120, 116]} />
      <BallPath c={c} d="M104 134 L136 134" tips={both([104, 134], [136, 134])} />
    </>
  ),
  'step-over': (c) => (
    <>
      <Player c={c} />
      <SoccerBall at={[100, 118]} />
      <MovePath c={c} d="M112 104 C128 124 108 140 86 124" tips={[[[86, 124], [108, 140]]]} />
    </>
  ),
  'drag-back': (c) => (
    <>
      <SoccerBall at={[100, 52]} faded />
      <At at={[100, 80]} scale={0.6} up>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M106 58 Q118 80 110 100" tips={[[[110, 100], [118, 80]]]} />
      <SoccerBall at={[108, 108]} />
      <MovePath c={c} d="M128 84 Q148 116 124 142" tips={[[[124, 142], [148, 116]]]} />
    </>
  ),
  'speed-dribble': (c) => (
    <>
      <Cone at={[16, 110]} />
      <Cone at={[184, 110]} />
      <SoccerBall at={[50, 90]} faded />
      <SoccerBall at={[100, 90]} faded />
      <SoccerBall at={[150, 90]} />
      <BallPath c={c} d="M58 90 L92 90" tips={[[[92, 90], [58, 90]]]} />
      <BallPath c={c} d="M108 90 L142 90" tips={[[[142, 90], [108, 90]]]} />
      <MovePath c={c} d="M26 120 L174 120" tips={[[[174, 120], [26, 120]]]} />
    </>
  ),

  // Ball control
  juggling: (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[84, 34]}
        neck={[84, 44]}
        hip={[84, 88]}
        limbs={[
          [[84, 88], [84, 114], [84, 140]],
          [[84, 88], [106, 104], [120, 108]],
          [[84, 46], [70, 64], [64, 80]],
        ]}
        far={[[[84, 46], [98, 62], [106, 76]]]}
      />
      <SoccerBall at={[122, 72]} />
      <BallPath c={c} d="M146 44 L146 100" tips={both([146, 44], [146, 100])} />
    </>
  ),
  'toe-taps': (c) => (
    <>
      <Player c={c} />
      <SoccerBall at={[100, 116]} />
      <Badge c={c} at={[118, 122]} label="L" />
      <Badge c={c} at={[82, 122]} label="R" />
    </>
  ),
  'sole-rolls': (c) => (
    <>
      <Player c={c} />
      <SoccerBall at={[100, 116]} />
      <BallPath c={c} d="M70 132 L130 132" tips={both([70, 132], [130, 132])} />
    </>
  ),
  'wall-first-touch': (c) => (
    <>
      <Wall c={c} />
      <At at={[100, 134]} scale={0.55} up>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M96 24 L108 106" tips={[[[108, 106], [96, 24]]]} />
      <SoccerBall at={[112, 116]} />
      <BallPath c={c} d="M120 114 L150 102" tips={[[[150, 102], [120, 114]]]} />
    </>
  ),
  'high-balls': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[96, 34]}
        neck={[96, 44]}
        hip={[96, 88]}
        limbs={[
          [[96, 88], [96, 114], [96, 140]],
          [[96, 88], [122, 84], [120, 110]],
          [[96, 46], [78, 58], [66, 52]],
        ]}
        far={[[[96, 46], [84, 64], [76, 74]]]}
      />
      <SoccerBall at={[114, 76]} />
      <BallPath c={c} d="M114 12 L114 62" tips={[[[114, 62], [114, 12]]]} />
    </>
  ),
  headers: (c) => (
    <>
      <Floor c={c} />
      <Shadow c={c} x={96} />
      <Body
        c={c}
        head={[96, 40]}
        neck={[96, 50]}
        hip={[96, 86]}
        limbs={[
          [[96, 86], [100, 104], [96, 124]],
          [[96, 52], [82, 66], [76, 80]],
        ]}
        far={[
          [[96, 86], [92, 104], [90, 122]],
          [[96, 52], [110, 66], [114, 80]],
        ]}
      />
      <SoccerBall at={[110, 34]} />
      <BallPath c={c} d="M186 64 Q152 18 122 30" tips={[[[122, 30], [152, 18]]]} />
    </>
  ),

  // Soccer passing
  'wall-passes': (c) => (
    <>
      <Wall c={c} />
      <At at={[100, 134]} scale={0.55} up>
        <Player c={c} />
      </At>
      <SoccerBall at={[100, 112]} />
      <BallPath c={c} d="M95 104 L95 24" tips={[[[95, 24], [95, 104]]]} />
      <BallPath c={c} d="M105 24 L105 104" tips={[[[105, 104], [105, 24]]]} />
    </>
  ),
  'one-touch-passing': (c) => (
    <>
      <Wall c={c} />
      <At at={[66, 134]} scale={0.5} up>
        <Player c={c} />
      </At>
      <At at={[134, 134]} scale={0.5} up faded>
        <Player c={c} />
      </At>
      <SoccerBall at={[66, 114]} />
      <BallPath c={c} d="M70 106 L98 24" tips={[[[98, 24], [70, 106]]]} />
      <BallPath c={c} d="M102 24 L130 106" tips={[[[130, 106], [102, 24]]]} />
      <MovePath c={c} d="M74 152 L126 152" tips={both([74, 152], [126, 152])} />
    </>
  ),
  'gate-passing': (c) => (
    <>
      <At at={[100, 22]} scale={0.5} faded>
        <Player c={c} />
      </At>
      <Cone at={[86, 78]} />
      <Cone at={[114, 78]} />
      <At at={[100, 142]} scale={0.5} up>
        <Player c={c} />
      </At>
      <SoccerBall at={[100, 124]} />
      <BallPath c={c} d="M100 116 L100 40" tips={both([100, 116], [100, 40])} />
    </>
  ),
  'long-balls': (c) => (
    <>
      <At at={[32, 132]} scale={0.5} up>
        <Player c={c} />
      </At>
      <SoccerBall at={[32, 112]} />
      <At at={[166, 50]} scale={0.5} faded>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M38 104 Q100 -10 160 68" tips={[[[160, 68], [100, -10]]]} />
    </>
  ),

  // Soccer defense. The attacker is at the top, facing down.
  jockeying: (c) => (
    <>
      <At at={[100, 40]} scale={0.55} faded>
        <Player c={c} />
      </At>
      <SoccerBall at={[100, 62]} />
      <At at={[100, 104]} scale={0.55} up>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M60 132 L140 132" tips={both([60, 132], [140, 132])} />
      <MovePath c={c} d="M160 96 L160 140" tips={[[[160, 140], [160, 96]]]} />
    </>
  ),
  'block-tackle': (c) => (
    <>
      <At at={[100, 40]} scale={0.55} faded>
        <Player c={c} />
      </At>
      <SoccerBall at={[100, 76]} />
      <At at={[100, 112]} scale={0.55} up>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M118 104 Q120 88 108 80" tips={[[[108, 80], [120, 88]]]} />
    </>
  ),
  'recovery-run': (c) => (
    <>
      <SoccerField c={c} />
      <MovePath c={c} d="M150 60 Q90 44 44 78" tips={[[[44, 78], [90, 44]]]} />
    </>
  ),

  // Goalkeeping. The keeper faces down, out of the goal.
  'keeper-catch': (c) => (
    <>
      <Goal c={c} />
      <At at={[100, 26]} scale={0.55}>
        <Player c={c} />
      </At>
      <BallPath c={c} d="M100 136 L100 46" tips={[[[100, 46], [100, 136]]]} />
      <SoccerBall at={[100, 144]} />
    </>
  ),
  'diving-saves': (c) => (
    <>
      <Goal c={c} />
      <At at={[100, 26]} scale={0.55}>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M116 32 L134 22" tips={[[[134, 22], [116, 32]]]} />
      <BallPath c={c} d="M104 134 L132 30" tips={[[[132, 30], [104, 134]]]} />
      <SoccerBall at={[100, 142]} />
    </>
  ),
  'post-to-post': (c) => (
    <>
      <Goal c={c} />
      <At at={[100, 24]} scale={0.5}>
        <Player c={c} />
      </At>
      <MovePath c={c} d="M70 46 L130 46" tips={both([70, 46], [130, 46])} />
    </>
  ),
  punts: (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[70, 36]}
        neck={[72, 46]}
        hip={[76, 88]}
        limbs={[
          [[76, 88], [74, 114], [70, 140]],
          [[76, 88], [100, 80], [122, 68]],
          [[72, 48], [56, 62], [48, 58]],
        ]}
        far={[[[72, 48], [90, 60], [100, 58]]]}
      />
      <SoccerBall at={[130, 62]} />
      <BallPath c={c} d="M138 56 Q166 20 188 14" tips={[[[188, 14], [166, 20]]]} />
    </>
  ),

  // Soccer speed
  'sprints-40': (c) => (
    <>
      <Cone at={[18, 112]} />
      <Cone at={[182, 112]} />
      <MovePath c={c} d="M24 92 L176 92" tips={[[[176, 92], [24, 92]]]} />
    </>
  ),
  'box-shuttle': (c) => (
    <>
      <SoccerField c={c} />
      <MovePath c={c} d="M14 34 L38 34" tips={both([14, 34], [38, 34])} />
      <MovePath c={c} d="M14 56 L100 56" tips={both([14, 56], [100, 56])} />
      <MovePath c={c} d="M14 124 L162 124" tips={both([14, 124], [162, 124])} />
      <Badge c={c} at={[50, 34]} label="1" />
      <Badge c={c} at={[112, 56]} label="2" />
      <Badge c={c} at={[174, 124]} label="3" />
    </>
  ),

  // Endurance
  'box-to-box': (c) => (
    <>
      <SoccerField c={c} />
      <MovePath c={c} d="M40 64 L160 64" tips={both([40, 64], [160, 64])} />
    </>
  ),
  'sprint-jog-laps': (c) => (
    <>
      <SoccerField c={c} />
      <MovePath c={c} d="M12 146 L188 146" tips={[[[188, 146], [12, 146]]]} />
      <MovePath c={c} d="M194 140 L194 20" tips={[[[194, 20], [194, 140]]]} />
      <MovePath c={c} d="M188 14 L12 14" tips={[[[12, 14], [188, 14]]]} />
      <MovePath c={c} d="M6 20 L6 140" tips={[[[6, 140], [6, 20]]]} />
      <Badge c={c} at={[100, 146]} label="1" />
      <Badge c={c} at={[194, 80]} label="2" />
      <Badge c={c} at={[100, 14]} label="3" />
      <Badge c={c} at={[6, 80]} label="4" />
    </>
  ),
  'easy-run': (c) => (
    <>
      <SoccerField c={c} />
      <MovePath
        c={c}
        d="M30 146 L170 146 Q194 146 194 122 L194 38 Q194 14 170 14 L30 14 Q6 14 6 38 L6 122"
        tips={[[[6, 122], [6, 38]]]}
      />
    </>
  ),

  // Soccer strength
  'side-plank': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[152, 92]}
        neck={[142, 97]}
        hip={[96, 116]}
        limbs={[
          [[96, 116], [67, 128], [38, 140]],
          [[142, 98], [142, 140], [162, 140]],
          [[142, 97], [146, 58]],
        ]}
      />
    </>
  ),
  // Piano
  'piano-major-scales': (c) => <Keyboard c={c} keys={[0, 2, 4, 5, 7, 9, 11, 12]} fingers={{ 0: '1', 2: '2', 4: '3', 5: '1', 7: '2', 9: '3', 11: '4', 12: '5' }} arrow="both" />,
  'piano-minor-scales': (c) => <Keyboard c={c} keys={[9, 11, 12, 14, 16, 17, 20, 21]} fingers={{ 9: '1', 11: '2', 12: '3', 14: '1', 16: '2', 17: '3', 20: '4', 21: '5' }} arrow="both" />,
  'piano-chromatic-scale': (c) => <Keyboard c={c} keys={[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]} arrow="both" />,
  'piano-contrary-motion': (c) => <Keyboard c={c} keys={[5, 7, 9, 11, 12, 14, 16, 17, 19]} fingers={{ 12: '1' }} labels={{ 12: 'C' }} arrow="out" />,
  'piano-arpeggios': (c) => <Keyboard c={c} keys={[0, 4, 7, 12, 16, 19]} fingers={{ 0: '1', 4: '2', 7: '3', 12: '1', 16: '2', 19: '3' }} arrow="both" />,
  'piano-broken-chords': (c) => <Keyboard c={c} keys={[0, 4, 7, 12, 16]} arrow="right" />,
  // The I chord, then the IV chord as it's usually played after it, keeping the shared C.
  'piano-cadences': (c) => <Keyboard c={c} keys={[0, 4, 7, 12, 17, 21]} labels={{ 4: 'I', 17: 'IV' }} />,
  'piano-five-finger': (c) => <Keyboard c={c} keys={[0, 2, 4, 5, 7]} fingers={{ 0: '1', 2: '2', 4: '3', 5: '4', 7: '5' }} arrow="both" />,
  'piano-hanon': (c) => <Keyboard c={c} keys={[0, 4, 5, 7, 9]} fingers={{ 0: '1', 4: '2', 5: '3', 7: '4', 9: '5' }} arrow="right" />,
  'piano-trills': (c) => <Keyboard c={c} keys={[4, 5]} fingers={{ 4: '2', 5: '3' }} />,
  'piano-sight-reading': (c) => <Staff c={c} notes={TUNE} label="Play it through without stopping" />,
  'piano-clap-and-count': (c) => <Staff c={c} notes={TUNE} label="1  &  2  &  3  &  4  &" />,
  'piano-slow-practice': (c) => <Staff c={c} notes={TUNE.slice(0, 3)} label="One hand at a time, slowly" />,
  'piano-metronome-ladder': (c) => <Staff c={c} notes={TUNE} label="♩ = 60 → 64 → 68" />,
  'piano-run-through': (c) => <Staff c={c} notes={TUNE} label="Start to finish" />,
  // Karate
  'karate-reverse-punch': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [126, 48], [156, 48]]]} far={HIP_FIST} />
      <MovePath c={c} d="M128 30 L172 30" tips={[[[172, 30], [128, 30]]]} />
    </>
  ),
  'karate-jab-reverse': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [126, 50], [156, 50]]]} far={[[[96, 48], [118, 62], [130, 46]]]} />
      <Badge c={c} at={[168, 50]} label="2" />
      <Badge c={c} at={[140, 32]} label="1" />
    </>
  ),
  'karate-knife-hand': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [124, 58], [150, 52]], [[150, 52], [164, 50]]]} far={HIP_FIST} />
      <MovePath c={c} d="M118 22 Q150 22 162 40" tips={[[[162, 40], [152, 26]]]} />
    </>
  ),
  'karate-front-kick': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[96, 34]}
        neck={[96, 44]}
        hip={[98, 88]}
        limbs={[[[98, 88], [126, 82], [158, 76]], ...GUARD]}
        far={[[[98, 88], [96, 114], [94, 140]], ...GUARD_FAR]}
      />
      <MovePath c={c} d="M132 64 L172 58" tips={[[[172, 58], [132, 64]]]} />
    </>
  ),
  'karate-roundhouse-kick': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[82, 40]}
        neck={[88, 50]}
        hip={[102, 90]}
        limbs={[[[102, 90], [130, 72], [160, 56]], [[88, 50], [102, 60], [106, 46]]]}
        far={[[[102, 90], [100, 116], [98, 140]], [[88, 50], [82, 68], [92, 62]]]}
      />
      <MovePath c={c} d="M124 116 Q164 108 170 48" tips={[[[170, 48], [168, 66]]]} />
    </>
  ),
  'karate-side-kick': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[66, 52]}
        neck={[76, 58]}
        hip={[104, 86]}
        limbs={[[[104, 86], [134, 82], [166, 80]], [[76, 58], [92, 70], [94, 58]]]}
        far={[[[104, 86], [102, 114], [100, 140]], [[76, 58], [70, 76], [80, 72]]]}
      />
      <MovePath c={c} d="M140 64 L176 64" tips={[[[176, 64], [140, 64]]]} />
    </>
  ),
  'karate-rising-block': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [112, 30], [132, 20]]]} far={HIP_FIST} />
      <MovePath c={c} d="M146 58 L146 18" tips={[[[146, 18], [146, 58]]]} />
    </>
  ),
  'karate-outside-block': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [118, 60], [122, 36]]]} far={HIP_FIST} />
      <MovePath c={c} d="M148 30 Q156 44 140 56" tips={[[[140, 56], [152, 48]]]} />
    </>
  ),
  'karate-low-block': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [116, 72], [134, 94]]]} far={HIP_FIST} />
      <MovePath c={c} d="M152 58 L152 100" tips={[[[152, 100], [152, 58]]]} />
    </>
  ),
  'karate-front-stance': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={FRONT_LEGS} far={[...HIP_FIST, [[96, 48], [104, 66], [100, 84]]]} />
      <MovePath c={c} d="M40 152 L160 152" tips={both([40, 152], [160, 152])} />
    </>
  ),
  'karate-horse-stance': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[100, 36]}
        neck={[100, 46]}
        hip={[100, 90]}
        limbs={[
          [[100, 90], [70, 110], [66, 140]],
          [[100, 90], [130, 110], [134, 140]],
          [[100, 48], [84, 66], [88, 86]],
          [[100, 48], [116, 66], [112, 86]],
        ]}
      />
    </>
  ),
  'karate-kata': (c) => (
    <>
      <FloorLine c={c} from={[100, 140]} to={[100, 28]} />
      <FloorLine c={c} from={[50, 28]} to={[150, 28]} />
      <FloorLine c={c} from={[50, 90]} to={[150, 90]} />
      <MovePath c={c} d="M100 136 L100 34" tips={[[[100, 34], [100, 136]]]} />
      <MovePath c={c} d="M96 90 L56 90" tips={[[[56, 90], [96, 90]]]} />
      <MovePath c={c} d="M104 28 L144 28" tips={[[[144, 28], [104, 28]]]} />
      <Badge c={c} at={[100, 146]} label="1" />
    </>
  ),
  'karate-shadow-sparring': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[100, 36]}
        neck={[100, 46]}
        hip={[98, 90]}
        limbs={[[[98, 90], [116, 114], [122, 140]], ...GUARD]}
        far={[[[98, 90], [84, 116], [76, 140]], ...GUARD_FAR]}
      />
      <MovePath c={c} d="M50 152 L150 152" tips={both([50, 152], [150, 152])} />
    </>
  ),
  'karate-leg-swings': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[92, 34]}
        neck={[92, 44]}
        hip={[92, 88]}
        limbs={[[[92, 88], [122, 64], [148, 42]], [[92, 46], [100, 66], [100, 84]]]}
        far={[[[92, 88], [92, 114], [92, 140]]]}
      />
      <MovePath c={c} d="M120 124 Q164 100 160 36" tips={[[[160, 36], [164, 52]]]} />
    </>
  ),
  'karate-butterfly-stretch': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[100, 70]}
        neck={[100, 80]}
        hip={[100, 124]}
        limbs={[
          [[100, 124], [66, 118], [94, 136]],
          [[100, 124], [134, 118], [106, 136]],
          [[100, 82], [92, 108], [98, 132]],
          [[100, 82], [108, 108], [102, 132]],
        ]}
      />
    </>
  ),
  'karate-hamstring-stretch': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[108, 96]}
        neck={[98, 104]}
        hip={[66, 136]}
        limbs={[[[66, 136], [106, 138], [150, 138]], [[98, 106], [124, 120], [148, 130]]]}
      />
      <MovePath c={c} d="M110 80 Q140 84 156 110" tips={[[[156, 110], [146, 94]]]} />
    </>
  ),
  // Krav Maga
  'krav-straight-punches': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [126, 48], [156, 48]]]} far={FACE_GUARD} />
      <Badge c={c} at={[168, 48]} label="1" />
      <Badge c={c} at={[132, 30]} label="2" />
    </>
  ),
  'krav-palm-heel': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [124, 46], [150, 44]], [[150, 44], [154, 30]]]} far={FACE_GUARD} />
      <MovePath c={c} d="M128 26 L170 26" tips={[[[170, 26], [128, 26]]]} />
    </>
  ),
  'krav-hammer-fist': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [122, 44], [140, 60]]]} far={FACE_GUARD} />
      <MovePath c={c} d="M134 22 Q160 30 156 66" tips={[[[156, 66], [160, 48]]]} />
    </>
  ),
  'krav-elbows': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [124, 46], [106, 38]]]} far={FACE_GUARD} />
      <MovePath c={c} d="M110 26 Q132 22 146 40" tips={[[[146, 40], [138, 28]]]} />
    </>
  ),
  'krav-knees': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[106, 36]}
        neck={[102, 46]}
        hip={[96, 88]}
        limbs={[[[96, 88], [128, 72], [120, 100]], [[102, 48], [126, 56], [132, 66]]]}
        far={[[[96, 88], [94, 114], [92, 140]], [[102, 48], [122, 62], [128, 72]]]}
      />
      <MovePath c={c} d="M148 108 L148 70" tips={[[[148, 70], [148, 108]]]} />
    </>
  ),
  'krav-front-kick': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[96, 34]}
        neck={[96, 44]}
        hip={[98, 88]}
        limbs={[[[98, 88], [128, 94], [158, 96]], ...GUARD]}
        far={[[[98, 88], [96, 114], [94, 140]], ...GUARD_FAR]}
      />
      <MovePath c={c} d="M132 112 L172 112" tips={[[[172, 112], [132, 112]]]} />
    </>
  ),
  'krav-defensive-kick': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[80, 38]}
        neck={[86, 48]}
        hip={[100, 88]}
        limbs={[[[100, 88], [130, 84], [158, 84]], [[158, 84], [160, 70]], [[86, 50], [100, 60], [104, 46]]]}
        far={[[[100, 88], [98, 114], [96, 140]], [[86, 50], [80, 66], [90, 60]]]}
      />
      <MovePath c={c} d="M140 102 L176 102" tips={[[[176, 102], [140, 102]]]} />
    </>
  ),
  'krav-round-kick': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[84, 40]}
        neck={[90, 50]}
        hip={[102, 90]}
        limbs={[[[102, 90], [130, 82], [160, 78]], [[90, 50], [104, 60], [108, 46]]]}
        far={[[[102, 90], [100, 116], [98, 140]], [[90, 50], [84, 68], [94, 62]]]}
      />
      <MovePath c={c} d="M124 122 Q164 118 172 74" tips={[[[172, 74], [170, 92]]]} />
    </>
  ),
  'krav-360-defense': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[100, 50]}
        neck={[100, 60]}
        hip={[100, 102]}
        limbs={[
          [[100, 102], [88, 122], [84, 140]],
          [[100, 102], [112, 122], [116, 140]],
          [[100, 62], [126, 64], [132, 38]],
          [[100, 62], [80, 74], [90, 90]],
        ]}
      />
      <MovePath c={c} d="M150 92 A52 52 0 0 0 52 52" tips={[[[52, 52], [60, 40]], [[150, 92], [152, 78]]]} />
    </>
  ),
  'krav-inside-defense': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [118, 56], [114, 40]]]} far={FACE_GUARD} />
      <MovePath c={c} d="M178 38 Q138 36 130 58" tips={[[[130, 58], [134, 44]]]} />
    </>
  ),
  'krav-burst': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [126, 52], [156, 52]]]} far={[[[96, 48], [114, 36], [124, 20]]]} />
      <MovePath c={c} d="M50 152 L150 152" tips={[[[150, 152], [50, 152]]]} />
    </>
  ),
  'krav-wrist-release': (c) => (
    <>
      <Floor c={c} />
      <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [118, 64], [142, 64]]]} far={FACE_GUARD} />
      <Circle cx={146} cy={64} r={7} fill="none" stroke={c.move} strokeWidth={2.5} />
      <MovePath c={c} d="M156 72 Q170 54 152 36" tips={[[[152, 36], [166, 44]]]} />
    </>
  ),
  'krav-choke-front': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[100, 44]}
        neck={[100, 56]}
        hip={[100, 100]}
        limbs={[
          [[100, 100], [90, 122], [88, 140]],
          [[100, 100], [110, 122], [112, 140]],
          [[100, 58], [84, 72], [92, 56]],
          [[100, 58], [116, 72], [108, 56]],
        ]}
      />
      <MovePath c={c} d="M84 52 L58 76" tips={[[[58, 76], [84, 52]]]} />
      <MovePath c={c} d="M116 52 L142 76" tips={[[[142, 76], [116, 52]]]} />
    </>
  ),
  'krav-bear-hug': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[104, 50]}
        neck={[100, 60]}
        hip={[92, 100]}
        limbs={[[[92, 100], [118, 114], [124, 140]], [[100, 62], [80, 70], [96, 80]]]}
        far={[[[92, 100], [70, 118], [62, 140]]]}
      />
      <MovePath c={c} d="M76 68 L44 68" tips={[[[44, 68], [76, 68]]]} />
      <MovePath c={c} d="M140 54 L140 82" tips={[[[140, 82], [140, 54]]]} />
    </>
  ),
  'krav-get-up': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[106, 82]}
        neck={[102, 92]}
        hip={[90, 128]}
        limbs={[[[90, 128], [118, 110], [124, 140]], [[102, 94], [80, 118], [70, 140]], [[102, 94], [118, 96], [122, 82]]]}
        far={[[[90, 128], [96, 140], [118, 140]]]}
      />
      <MovePath c={c} d="M156 130 L156 70" tips={[[[156, 70], [156, 130]]]} />
    </>
  ),
  'krav-back-fall-kick': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[42, 126]}
        neck={[52, 130]}
        hip={[84, 134]}
        limbs={[[[84, 134], [108, 114], [132, 96]], [[52, 130], [62, 114], [50, 108]]]}
        far={[[[84, 134], [104, 126], [108, 140]]]}
      />
      <MovePath c={c} d="M140 108 L166 80" tips={[[[166, 80], [140, 108]]]} />
    </>
  ),
  'krav-combatives-rounds': (c) => (
    <>
      <Floor c={c} />
      <Bag c={c} />
      <At at={[82, 82]}>
        <Body c={c} {...FRONT_STANCE} limbs={[...FRONT_LEGS, [[96, 48], [126, 50], [156, 50]]]} far={FACE_GUARD} />
      </At>
    </>
  ),
  'krav-fatigue-drill': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[104, 34]}
        neck={[100, 44]}
        hip={[94, 86]}
        limbs={[[[94, 86], [118, 104], [110, 132]], [[100, 46], [118, 62], [130, 52]]]}
        far={[[[94, 86], [76, 110], [58, 118]], [[100, 46], [84, 64], [78, 80]]]}
      />
      <MovePath c={c} d="M130 148 L172 148" tips={[[[172, 148], [130, 148]]]} />
      <SvgText x={100} y={20} fontSize={12} fontWeight="700" fill={c.move} textAnchor="middle">
        Sprint, then strike
      </SvgText>
    </>
  ),
  'krav-burpees': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[154, 98]}
        neck={[144, 102]}
        hip={[94, 120]}
        limbs={[[[94, 120], [66, 130], [38, 140]], [[144, 104], [144, 140]]]}
        far={[[[144, 102], [150, 140]]]}
      />
      <MovePath c={c} d="M100 96 L100 30" tips={[[[100, 30], [100, 96]]]} />
    </>
  ),
  'krav-sprawls': (c) => (
    <>
      <Floor c={c} />
      <Body
        c={c}
        head={[150, 92]}
        neck={[140, 102]}
        hip={[100, 132]}
        limbs={[[[100, 132], [70, 136], [40, 140]], [[140, 104], [146, 140]]]}
        far={[[[140, 102], [136, 140]]]}
      />
      <MovePath c={c} d="M84 118 L42 118" tips={[[[42, 118], [84, 118]]]} />
    </>
  ),
};
