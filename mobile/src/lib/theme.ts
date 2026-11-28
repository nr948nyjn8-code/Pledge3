import { Platform } from 'react-native';
import { getCurrentFormat, toFraction } from './oddsFmt';

export const C = {
  // Midnight navy with a warm gold accent: easy on the eyes, feels premium, gold draws the tap.
  bg: '#0A0F1E',
  card: '#131A2C',
  card2: '#1A2338',
  line: '#26304A',
  ink: '#F5F7FB',
  sub: '#A3ADC2',
  faint: '#66708A',
  accent: '#FFC24B',
  accentSoft: '#2E2610',
  accentLine: '#6E5622',
  green: '#34D399',
  greenSoft: '#0E2A22',
  red: '#F87171',
  redSoft: '#2E1518',
  amber: '#FB923C',
  amberSoft: '#2E1D10',
  blue: '#7AA2FF',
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
