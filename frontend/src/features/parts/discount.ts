interface Period {
  year: number;
  years: number;
  weight: number;
}

/** The sum of the discounted years from `start` on, like the backend adds them up. */
function weigh(rate: number, start: number, years: number): number {
  let sum = 0;
  for (let year = start; year < start + years; year++) sum += (1 + rate) ** -year;
  return sum;
}

/** The rate behind the weights of the periods, in percent, or null if none fits them. */
export function discountRate(periods: Period[]): number | null {
  const first = periods[0]?.year ?? 0;
  const total = (rate: number) =>
    periods.reduce((sum, { year, years }) => sum + weigh(rate, year - first, years), 0);
  const wanted = periods.reduce((sum, { weight }) => sum + weight, 0);
  let [low, high] = [0, 1];
  for (let i = 0; i < 40; i++) {
    const rate = (low + high) / 2;
    if (total(rate) > wanted) low = rate;
    else high = rate;
  }
  const fits = periods.every(({ year, years, weight }, i) => {
    const next = periods[i + 1];
    const isWhole = next === undefined || next.year - year === years;
    return isWhole && Math.abs(weigh(low, year - first, years) - weight) < 0.001 * weight;
  });
  return fits ? +(low * 100).toFixed(3) : null;
}
