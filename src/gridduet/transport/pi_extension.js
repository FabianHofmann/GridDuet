/**
 * Gives Pi the tools of GridDuet, and nothing else. Pi loads this file, see `pi.py`.
 *
 * Pi could connect to GridDuet by itself, but would then also start the MCP servers
 * that the human has set up in Pi.
 */
import { readFileSync } from "node:fs";
import { Agent, request } from "node:http";

const PREFIX = "mcp__pypsa__";

/** Without `fetch`, which Pi may send through a proxy, and which gives up after minutes. */
const post = (url, headers, body, signal) =>
  new Promise((resolve, reject) => {
    const sent = request(url, { method: "POST", headers, signal, agent: new Agent() }, (response) => {
      const parts = [];
      response.on("data", (part) => parts.push(part));
      response.on("error", reject);
      response.on("end", () => resolve({ response, text: Buffer.concat(parts).toString("utf8") }));
    });
    sent.on("error", reject);
    sent.end(body);
  });

export default async function (pi) {
  const setup = JSON.parse(process.env.GRIDDUET_PI);
  if (setup.local) pi.registerProvider(setup.local.name, setup.local.config);

  const { url, headers } = JSON.parse(readFileSync(setup.mcp, "utf8")).mcpServers.pypsa;
  let calls = 0;
  const ask = async (method, params, signal) => {
    const id = ++calls;
    const { response, text } = await post(
      url,
      { ...headers, "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
      JSON.stringify({ jsonrpc: "2.0", id, method, params }),
      signal,
    );
    if (response.statusCode !== 200) throw new Error(`GridDuet answers ${response.statusCode}: ${text.slice(0, 300)}`);
    const isStream = response.headers["content-type"]?.includes("text/event-stream");
    const messages = isStream
      ? text.split(/\r?\n/).filter((line) => line.startsWith("data:")).map((line) => JSON.parse(line.slice(5)))
      : [JSON.parse(text)];
    const answer = messages.find((message) => message.id === id);
    if (!answer || answer.error) throw new Error(answer?.error?.message ?? "GridDuet does not answer.");
    return answer.result;
  };

  // Only the text of `SHORTEN` in `pi.py` runs this, which is no message to the model.
  pi.registerCommand("gridduet-shorten", {
    description: "Sum up the conversation",
    // The events of Pi say how it ended.
    handler: (_, ctx) => new Promise((done) => ctx.compact({ onComplete: done, onError: done })),
  });
  // Pi knows how much the model reads at once, but does not tell it in its events.
  pi.on("agent_start", (_, ctx) => {
    pi.appendEntry("gridduet-window", { tokens: ctx.model?.contextWindow ?? null });
  });

  const { tools } = await ask("tools/list", {});
  for (const tool of tools)
    pi.registerTool({
      name: PREFIX + tool.name,
      label: tool.name,
      description: tool.description ?? "",
      parameters: tool.inputSchema,
      async execute(_id, params, signal) {
        const { content, isError } = await ask("tools/call", { name: tool.name, arguments: params }, signal);
        // Pi takes only an exception as a failure.
        if (isError) throw new Error(content.map((part) => part.text ?? "").join("\n"));
        return { content, details: {} };
      },
    });
}
