/**
 * Gives Pi the tools of GridDuet, and nothing else. Pi loads this file, see `pi.py`.
 *
 * Pi could connect to GridDuet by itself, but would then also start the MCP servers
 * that the human has set up in Pi.
 */
import { readFileSync } from "node:fs";

const PREFIX = "mcp__pypsa__";

export default async function (pi) {
  const setup = JSON.parse(process.env.GRIDDUET_PI);
  if (setup.local) pi.registerProvider(setup.local.name, setup.local.config);

  const { url, headers } = JSON.parse(readFileSync(setup.mcp, "utf8")).mcpServers.pypsa;
  let calls = 0;
  const ask = async (method, params, signal) => {
    const response = await fetch(url, {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
      body: JSON.stringify({ jsonrpc: "2.0", id: ++calls, method, params }),
      signal,
    });
    const text = await response.text();
    if (!response.ok) throw new Error(`GridDuet answers ${response.status}: ${text.slice(0, 300)}`);
    const isStream = response.headers.get("content-type")?.includes("text/event-stream");
    const messages = isStream
      ? text.split(/\r?\n/).filter((line) => line.startsWith("data:")).map((line) => JSON.parse(line.slice(5)))
      : [JSON.parse(text)];
    const answer = messages.find((message) => message.id === calls || "result" in message || "error" in message);
    if (!answer || answer.error) throw new Error(answer?.error?.message ?? "GridDuet does not answer.");
    return answer.result;
  };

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
