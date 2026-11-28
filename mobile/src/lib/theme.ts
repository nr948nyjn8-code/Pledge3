import { Platform } from 'react-native';
import { getCurrentFormat, toFraction } from './oddsFmt';

export const C = {
  bg: '#07090B',
  card: '#111417',
  card2: '#181C20',
  line: '#22272D',
  ink: '#F3F5F7',
  sub: '#98A2AD',
  faint: '#5C6670',
  accent: '#3DDBB4',
  accentSoft: '#0E2A24',
  accentLine: '#1F5E50',
  green: '#3DDB8A',
  greenSoft: '#0F2A1C',
  red: '#F2605C',
  redSoft: '#2D1312',
  amber: '#F6C453',
  amberSoft: '#2C240F',
  blue: '#6AA8FF',
};

export const font = Platform.select({ web: 'Inter, system-ui, -apple-system, Segoe UI, sans-serif', default: undefined });

export const pct = (p?: number | null, dp = 0) => (p == null ? '–' : `${(p * 100).toFixed(dp)}%`);
// Shows a price in the format picked on Home (decimal 2.50 or fraction 6/4).
export const odds = (o?: number | null) => {
  if (o == null) return '–';
  return getCurrentFormat() === 'fraction' ? toFraction(o) : o.toFixed(2);
};
export const probColour = (p: number) => (p >= 0.65 ? C.green : p >= 0.45 ? C.amber : C.red);
export const edgeColour = (e?: number | null) => (e == null ? C.sub : e >= 3 ? C.green : e >= 0 ? C.sub : C.red);
export const VERDICT_COLOUR: Record<string, string> = { back: C.green, lean: C.amber, avoid: C.red };

export const kickoff = (date: string, time?: string) =>
  `${new Date(`${date}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}${time ? ` · ${time}` : ''}`;
