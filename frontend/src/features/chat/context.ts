import type { ChatContext } from "../../core/generated";

/** From this share of the limit on, it is time to shorten the conversation. */
const NEAR_LIMIT = 0.8;
const MEANING =
  "What the agent reads for each step: its instructions, its tools and the conversation. The model has counted it for the last step.";

const inFull = (tokens: number) => tokens.toLocaleString("en");

/** Such as `64K` or `1M`, rounded, because a limit need not be exact here. */
const short = (tokens: number) =>
  tokens >= 1e6 ? `${Math.round(tokens / 1e5) / 10}M` : tokens >= 1000 ? `${Math.round(tokens / 1000)}K` : `${tokens}`;

export function describeContext({ tokens, limit, shortened }: ChatContext) {
  if (tokens === null)
    return {
      text: shortened ? "Shortened. The next answer counts the tokens" : "The model does not tell its tokens",
      title: MEANING.split(" The model")[0]!,
      share: null,
      isNearLimit: false,
    };
  const share = limit === null ? null : Math.min(tokens / limit, 1);
  const isNearLimit = share !== null && share >= NEAR_LIMIT;
  return {
    text: `${inFull(tokens)}${limit === null ? "" : ` of ${short(limit)}`} tokens${isNearLimit ? ". Try /compact" : ""}`,
    title: limit === null ? MEANING : `${MEANING} It can read ${inFull(limit)} at once.`,
    share,
    isNearLimit,
  };
}
