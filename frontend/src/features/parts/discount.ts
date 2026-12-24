/** The rate that leads to the weight of the first period, in percent. */
export function discountRate(years: number, weight: number): number {
  if (years < 2 || weight >= years) return 0;
  let [low, high] = [0, 1];
  for (let i = 0; i < 40; i++) {
    const rate = (low + high) / 2;
    let sum = 0;
    for (let year = 0; year < years; year++) sum += (1 + rate) ** -year;
    if (sum > weight) low = rate;
    else high = rate;
  }
  return +(low * 100).toFixed(3);
}
