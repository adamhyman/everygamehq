// Time zones: what people choose from, and how times say which zone they're in.

// For anyone whose time zone isn't known yet, as the server assumes.
export const DEFAULT_ZONE = 'America/Los_Angeles';

// The common ones, first in lists, by the names people use for them.
export const TIME_ZONES: { key: string; label: string }[] = [
  { key: 'America/New_York', label: 'Eastern' },
  { key: 'America/Chicago', label: 'Central' },
  { key: 'America/Denver', label: 'Mountain' },
  { key: 'America/Phoenix', label: 'Arizona' },
  { key: 'America/Los_Angeles', label: 'Pacific' },
  { key: 'America/Anchorage', label: 'Alaska' },
  { key: 'Pacific/Honolulu', label: 'Hawaii' },
  { key: 'America/Halifax', label: 'Atlantic' },
  { key: 'America/St_Johns', label: 'Newfoundland' },
];

// Every time zone in the world, as the server knows them (the IANA time zone database), by region: "Europe: London"
// is Europe/London. Antarctica's research stations are left out.
const WORLD = `
  Africa: Abidjan Accra Addis_Ababa Algiers Asmara Bamako Bangui Banjul Bissau Blantyre Brazzaville Bujumbura Cairo
    Casablanca Ceuta Conakry Dakar Dar_es_Salaam Djibouti Douala El_Aaiun Freetown Gaborone Harare Johannesburg Juba
    Kampala Khartoum Kigali Kinshasa Lagos Libreville Lome Luanda Lubumbashi Lusaka Malabo Maputo Maseru Mbabane
    Mogadishu Monrovia Nairobi Ndjamena Niamey Nouakchott Ouagadougou Porto-Novo Sao_Tome Tripoli Tunis Windhoek
  America: Adak Anchorage Anguilla Antigua Araguaina Argentina/Buenos_Aires Argentina/Catamarca Argentina/Cordoba
    Argentina/Jujuy Argentina/La_Rioja Argentina/Mendoza Argentina/Rio_Gallegos Argentina/Salta Argentina/San_Juan
    Argentina/San_Luis Argentina/Tucuman Argentina/Ushuaia Aruba Asuncion Atikokan Bahia Bahia_Banderas Barbados Belem
    Belize Blanc-Sablon Boa_Vista Bogota Boise Cambridge_Bay Campo_Grande Cancun Caracas Cayenne Cayman Chicago
    Chihuahua Ciudad_Juarez Costa_Rica Coyhaique Creston Cuiaba Curacao Danmarkshavn Dawson Dawson_Creek Denver
    Detroit Dominica Edmonton Eirunepe El_Salvador Fort_Nelson Fortaleza Glace_Bay Goose_Bay Grand_Turk Grenada
    Guadeloupe Guatemala Guayaquil Guyana Halifax Havana Hermosillo Indiana/Indianapolis Indiana/Knox Indiana/Marengo
    Indiana/Petersburg Indiana/Tell_City Indiana/Vevay Indiana/Vincennes Indiana/Winamac Inuvik Iqaluit Jamaica Juneau
    Kentucky/Louisville Kentucky/Monticello Kralendijk La_Paz Lima Los_Angeles Lower_Princes Maceio Managua Manaus
    Marigot Martinique Matamoros Mazatlan Menominee Merida Metlakatla Mexico_City Miquelon Moncton Monterrey
    Montevideo Montserrat Nassau New_York Nome Noronha North_Dakota/Beulah North_Dakota/Center North_Dakota/New_Salem
    Nuuk Ojinaga Panama Paramaribo Phoenix Port-au-Prince Port_of_Spain Porto_Velho Puerto_Rico Punta_Arenas
    Rankin_Inlet Recife Regina Resolute Rio_Branco Santarem Santiago Santo_Domingo Sao_Paulo Scoresbysund Sitka
    St_Barthelemy St_Johns St_Kitts St_Lucia St_Thomas St_Vincent Swift_Current Tegucigalpa Thule Tijuana Toronto
    Tortola Vancouver Whitehorse Winnipeg Yakutat
  Asia: Aden Almaty Amman Anadyr Aqtau Aqtobe Ashgabat Atyrau Baghdad Bahrain Baku Bangkok Barnaul Beirut Bishkek
    Brunei Chita Colombo Damascus Dhaka Dili Dubai Dushanbe Famagusta Gaza Hebron Ho_Chi_Minh Hong_Kong Hovd Irkutsk
    Jakarta Jayapura Jerusalem Kabul Kamchatka Karachi Kathmandu Khandyga Kolkata Krasnoyarsk Kuala_Lumpur Kuching
    Kuwait Macau Magadan Makassar Manila Muscat Nicosia Novokuznetsk Novosibirsk Omsk Oral Phnom_Penh Pontianak
    Pyongyang Qatar Qostanay Qyzylorda Riyadh Sakhalin Samarkand Seoul Shanghai Singapore Srednekolymsk Taipei
    Tashkent Tbilisi Tehran Thimphu Tokyo Tomsk Ulaanbaatar Urumqi Ust-Nera Vientiane Vladivostok Yakutsk Yangon
    Yekaterinburg Yerevan
  Atlantic: Azores Bermuda Canary Cape_Verde Faroe Madeira Reykjavik South_Georgia St_Helena Stanley
  Australia: Adelaide Brisbane Broken_Hill Darwin Eucla Hobart Lindeman Lord_Howe Melbourne Perth Sydney
  Europe: Amsterdam Andorra Astrakhan Athens Belgrade Berlin Bratislava Brussels Bucharest Budapest Busingen Chisinau
    Copenhagen Dublin Gibraltar Guernsey Helsinki Isle_of_Man Istanbul Jersey Kaliningrad Kirov Kyiv Lisbon Ljubljana
    London Luxembourg Madrid Malta Mariehamn Minsk Monaco Moscow Oslo Paris Podgorica Prague Riga Rome Samara
    San_Marino Sarajevo Saratov Simferopol Skopje Sofia Stockholm Tallinn Tirane Ulyanovsk Vaduz Vatican Vienna
    Vilnius Volgograd Warsaw Zagreb Zurich
  Indian: Antananarivo Chagos Christmas Cocos Comoro Kerguelen Mahe Maldives Mauritius Mayotte Reunion
  Pacific: Apia Auckland Bougainville Chatham Chuuk Easter Efate Fakaofo Fiji Funafuti Galapagos Gambier Guadalcanal
    Guam Honolulu Kanton Kiritimati Kosrae Kwajalein Majuro Marquesas Midway Nauru Niue Norfolk Noumea Pago_Pago Palau
    Pitcairn Pohnpei Port_Moresby Rarotonga Saipan Tahiti Tarawa Tongatapu Wake Wallis
`;
const REGIONS: { key: string; label: string }[] = [
  { key: 'America', label: 'Americas' },
  { key: 'Europe', label: 'Europe' },
  { key: 'Asia', label: 'Asia' },
  { key: 'Africa', label: 'Africa' },
  { key: 'Australia', label: 'Australia' },
  { key: 'Pacific', label: 'Pacific' },
  { key: 'Atlantic', label: 'Atlantic' },
  { key: 'Indian', label: 'Indian Ocean' },
];
export const WORLD_ZONES: string[] = WORLD.trim()
  .split(/\s+(?=[A-Za-z]+:)/)
  .flatMap((line) => {
    const [region, names] = line.split(':');
    return names.trim().split(/\s+/).map((name) => `${region}/${name}`);
  });

// Like "London", or "Knox, Indiana" for America/Indiana/Knox.
export function placeOf(zone: string) {
  const parts = zone.split('/').map((p) => p.replace(/_/g, ' '));
  return parts.length > 2 ? `${parts[parts.length - 1]}, ${parts[parts.length - 2]}` : parts[parts.length - 1];
}

// The time zone of this phone or computer, like America/Denver.
export const deviceZone = (): string | undefined => Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;

// Like "Mountain time", or "London time" for one that isn't in the common list.
export function zoneName(zone: string) {
  return `${TIME_ZONES.find((z) => z.key === zone)?.label ?? placeOf(zone)} time`;
}

// After a time, like " (Mountain time)", when it's in a different time zone from this device. Otherwise nothing.
export function zoneNote(zone: string | undefined, from = deviceZone()) {
  return zone && from && zone !== from ? ` (${zoneName(zone)})` : '';
}

// The date (like "2026-12-09") and minutes after midnight it is now where zone is, or on this device without one.
export function nowIn(zone?: string): { date: string; minutes: number } {
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: zone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).formatToParts(new Date());
  } catch {
    // A device that doesn't know the zone: its own time.
    return nowIn();
  }
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? '0';
  return { date: `${part('year')}-${part('month')}-${part('day')}`, minutes: Number(part('hour')) * 60 + Number(part('minute')) };
}

// The moment (milliseconds) that's minutes after midnight on date, like "2026-12-09", where the time zone is. On a
// device that can't tell, as if it were here.
export function momentOf(date: string, minutes: number, zone: string) {
  const [y, m, d] = date.split('-').map(Number);
  const asIfGmt = Date.UTC(y, m - 1, d, 0, minutes);
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: zone,
      hourCycle: 'h23',
      year: 'numeric',
      month: 'numeric',
      day: 'numeric',
      hour: 'numeric',
      minute: 'numeric',
    }).formatToParts(asIfGmt);
    const part = (type: string) => Number(parts.find((p) => p.type === type)?.value);
    // How far ahead of GMT the time zone is around then.
    const ahead = Date.UTC(part('year'), part('month') - 1, part('day'), part('hour'), part('minute')) - asIfGmt;
    if (Number.isFinite(ahead)) return asIfGmt - ahead;
  } catch {
    // An older phone without time zones in its date formatting.
  }
  return new Date(y, m - 1, d, 0, minutes).getTime();
}

type ZoneOption = { key: string; label: string };

// Each time zone's offset, worked out once: it only changes when the clocks do.
const offsets = new Map<string, string>();

// Like "GMT-7" or "GMT+5:30": how far the time zone is from GMT today. Only a guide when choosing one, since it
// changes with daylight saving time; events are saved in the time zone itself. Empty if this device can't tell.
export function offsetOf(zone: string) {
  if (!offsets.has(zone)) {
    let label = '';
    try {
      const now = new Date();
      now.setSeconds(0, 0);
      const parts = new Intl.DateTimeFormat('en-US', {
        timeZone: zone,
        hourCycle: 'h23',
        year: 'numeric',
        month: 'numeric',
        day: 'numeric',
        hour: 'numeric',
        minute: 'numeric',
      }).formatToParts(now);
      const part = (type: string) => Number(parts.find((p) => p.type === type)?.value);
      const there = Date.UTC(part('year'), part('month') - 1, part('day'), part('hour'), part('minute'));
      const minutes = Math.round((there - now.getTime()) / 60_000);
      if (Number.isFinite(minutes)) {
        const hours = Math.floor(Math.abs(minutes) / 60);
        const rest = Math.abs(minutes) % 60;
        label = `GMT${minutes < 0 ? '-' : '+'}${hours}${rest ? `:${String(rest).padStart(2, '0')}` : ''}`;
      }
    } catch {
      // An older phone without time zones in its date formatting.
    }
    offsets.set(zone, label);
  }
  return offsets.get(zone)!;
}

// The option's label with its offset, like "Mountain time (GMT-7)".
const withOffset = ({ key, label }: ZoneOption): ZoneOption => ({ key, label: offsetOf(key) ? `${label} (${offsetOf(key)})` : label });

// For a dropdown: the common ones first (with these added, like the device's own), then every one by region. Each
// label has the time zone's offset today, like "London (GMT+0)".
export function zoneGroups(...more: (string | undefined)[]): { label: string; options: ZoneOption[] }[] {
  const common: ZoneOption[] = TIME_ZONES.map((z) => ({ key: z.key, label: `${z.label} time` }));
  for (const zone of more) {
    if (zone && !common.some((o) => o.key === zone)) common.push({ key: zone, label: zoneName(zone) });
  }
  return [
    { label: 'Common', options: common.map(withOffset) },
    ...REGIONS.map((r) => ({
      label: r.label,
      options: WORLD_ZONES.filter((z) => z.startsWith(`${r.key}/`))
        .map((z) => ({ key: z, label: placeOf(z) }))
        .sort((a, b) => a.label.localeCompare(b.label))
        .map(withOffset),
    })),
  ];
}

// Time zones whose place or name has the text, like "lond" for London. At most limit of them.
export function searchZones(text: string, limit = 8): ZoneOption[] {
  const wanted = text.trim().toLowerCase();
  if (!wanted) return [];
  const all = [
    ...TIME_ZONES.map((z) => ({ key: z.key, label: `${z.label} time`, words: `${z.label} ${z.key.replace(/_/g, ' ')}` })),
    ...WORLD_ZONES.map((z) => ({ key: z, label: placeOf(z), words: z.replace(/_/g, ' ') })),
  ];
  const seen = new Set<string>();
  return all
    .filter((z) => z.words.toLowerCase().includes(wanted) && !seen.has(z.key) && seen.add(z.key))
    .slice(0, limit)
    .map(({ key, label }) => withOffset({ key, label }));
}
