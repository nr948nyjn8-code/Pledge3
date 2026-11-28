// Odds display format, kept free of imports so theme.ts can use it.
export type OddsFormat = 'decimal' | 'fraction';

let current: OddsFormat = 'decimal';
export const getCurrentFormat = () => current;
export const setCurrentFormat = (f: OddsFormat) => {
  current = f;
};

// Prices UK bookmakers actually quote, as [numerator, denominator].
const COMMON: [number, number][] = [
  [1, 100], [1, 50], [1, 33], [1, 25], [1, 20], [1, 16], [1, 14], [1, 12], [1, 10], [1, 9], [1, 8], [2, 15],
  [1, 7], [1, 6], [2, 11], [1, 5], [2, 9], [1, 4], [2, 7], [3, 10], [1, 3], [4, 11], [2, 5], [4, 9], [1, 2],
  [8, 15], [4, 7], [8, 13], [4, 6], [8, 11], [4, 5], [5, 6], [10, 11], [1, 1], [11, 10], [6, 5], [5, 4],
  [11, 8], [6, 4], [13, 8], [7, 4], [15, 8], [2, 1], [9, 4], [12, 5], [5, 2], [11, 4], [3, 1], [10, 3], [7, 2], [4, 1],
  [9, 2], [5, 1], [11, 2], [6, 1], [13, 2], [7, 1], [15, 2], [8, 1], [17, 2], [9, 1], [10, 1], [11, 1], [12, 1],
  [14, 1], [16, 1], [18, 1], [20, 1], [25, 1], [33, 1], [40, 1], [50, 1], [66, 1], [80, 1], [100, 1],
];

/** 2.5 -> "6/4", 2.0 -> "Evens", 151 -> "150/1". */
export function toFraction(dec: number): string {
  const v = dec - 1;
  if (v <= 0) return '–';
  if (v > 100) return `${Math.round(v)}/1`;
  let best = COMMON[0];
  for (const f of COMMON) if (Math.abs(f[0] / f[1] - v) < Math.abs(best[0] / best[1] - v)) best = f;
  // A price between the usual steps (e.g. a whole slip): fall back to whole numbers.
  if (Math.abs(best[0] / best[1] - v) / v > 0.06) return v >= 1 ? `${Math.round(v)}/1` : `1/${Math.round(1 / v)}`;
  return best[0] === best[1] ? 'Evens' : `${best[0]}/${best[1]}`;
}

