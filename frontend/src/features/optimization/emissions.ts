/** t of CO2 per MWh of fuel when it is burnt, from the technology data of PyPSA. */
const TYPICAL: [RegExp, number][] = [
  // Not from fossil fuels, or kept out of the air.
  [/bio|waste|charcoal|\b(ccs?|h2|hydrogen|green|renewable|synthetic|e-?gas)\b/i, 0],
  [/lignite|brown ?coal/i, 0.407],
  [/coal/i, 0.336],
  [/\bgas\b|[oc]cgt/i, 0.198],
  [/\boil\b|diesel/i, 0.257],
];

/** What a fuel with this name usually emits, or null if the name says nothing, or that it is none. */
export const typicalFactor = (name: string): number | null =>
  TYPICAL.find(([pattern]) => pattern.test(name.replaceAll("_", " ")))?.[1] || null;
