/**
 * Checks the golden rule: the agent can do whatever a user can do in the GUI.
 *
 * Each control says in `data-agent` how the agent does the same: the name of an action,
 * or of one of its arguments, such as `select` or `show_table.sort_by`. If there are
 * several, a space separates them. Every action is a tool of the agent, so a name that
 * exists is enough. What is no JSX, such as a shortcut or a layer of a map, has a comment
 * `// data-agent: select` in the line above.
 *
 * A control without an equivalent needs one of the words below. Add another word only for
 * something that the agent must not do, or that no one would ask it for.
 */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseSync } from "vite";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = resolve(process.argv[2] ?? join(HERE, "src"));
const TYPES = join(HERE, "src", "core", "generated.ts");

const WITHOUT_AGENT = {
  step: "a step towards another control, which names the action: a field, opening or closing a dialog",
  decision: "the answer of the human to what the agent asks",
  conversation: "the talk with the agent itself",
  shell: "the terminal, which has more rights than the agent",
  caller: "a helper, whose callers are checked",
  page: "folding a list, closing a message or loading the page again",
};
const HANDLER = /^on[A-Z]/;
/** These only follow the pointer or the page, and do nothing that someone would ask for. */
const PASSIVE =
  /^on(Pointer(Move|Enter|Leave|Cancel)|Mouse(Move|Enter|Leave|Over|Out)|Focus|Scroll|Load|Error|Close|Cancel|Animation\w+|Transition\w+)(Capture)?$/;
/** Components of packages that take input without a handler. */
const FOREIGN = { "@xyflow/react": ["ReactFlow", "Controls"] };
/** Calls that listen to input beside JSX. */
const LISTENERS = new Set(["useShortcut", "useCommands", "MapboxOverlay", "createMap", "addEventListener"]);
/** The files that define these. */
const DEFINED_IN = { useShortcut: "shortcuts.ts", useCommands: "commands.ts", createMap: "basemap.ts" };

const parse = (path, text = readFileSync(path, "utf8")) => {
  const { program, comments, errors } = parseSync(path, text);
  if (errors.length > 0) throw new Error(`${path}: ${errors[0].message}`);
  return { program, comments, text };
};

function* walk(node) {
  if (!node || typeof node !== "object") return;
  if (Array.isArray(node)) {
    for (const child of node) yield* walk(child);
    return;
  }
  if (typeof node.type === "string") yield node;
  for (const child of Object.values(node)) if (typeof child === "object") yield* walk(child);
}

/** The arguments of each action. */
function readActions() {
  const nodes = [...walk(parse(TYPES).program)];
  const keys = (type) => type.members.map(({ key }) => key.name ?? key.value);
  const aliases = new Map(
    nodes
      .filter((n) => n.type === "TSTypeAliasDeclaration" && n.typeAnnotation.type === "TSTypeLiteral")
      .map((n) => [n.id.name, keys(n.typeAnnotation)]),
  );
  const actions = nodes.find((n) => n.type === "TSInterfaceDeclaration" && n.id.name === "Actions");
  return new Map(
    actions.body.body.map(({ key, typeAnnotation }) => {
      const members = typeAnnotation.typeAnnotation.members;
      const type = members.find((m) => m.key.name === "arguments").typeAnnotation.typeAnnotation;
      const found = type.type === "TSTypeLiteral" ? keys(type) : aliases.get(type.typeName.name);
      return [key.name, found ?? []];
    }),
  );
}

const actions = readActions();
const problems = [];

function check(where, value) {
  const words = value.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) problems.push(`${where}: data-agent is empty`);
  for (const word of words) {
    if (Object.hasOwn(WITHOUT_AGENT, word)) continue;
    const [name, argument, ...more] = word.split(".");
    const known = actions.get(name);
    if (!known) problems.push(`${where}: there is no action '${name}'`);
    else if (more.length > 0 || (argument !== undefined && !known.includes(argument)))
      problems.push(`${where}: the action '${name}' has no argument '${word.slice(name.length + 1)}'`);
  }
}

for (const entry of readdirSync(SRC, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !/\.tsx?$/.test(entry.name)) continue;
  const path = join(entry.parentPath, entry.name);
  const { program, comments, text } = parse(path);
  const lineAt = (offset) => text.slice(0, offset).split("\n").length;
  const notes = new Map(
    comments.flatMap(({ value, end }) => {
      const found = /^\s*data-agent:(.*)$/s.exec(value);
      return found ? [[lineAt(end), found[1]]] : [];
    }),
  );
  /** What comes from packages, and its name there. Our own hand their handlers on. */
  const imported = new Map(
    program.body
      .filter(({ type, source }) => type === "ImportDeclaration" && !source.value.startsWith("."))
      .flatMap(({ source, specifiers }) =>
        specifiers.map((s) => [s.local.name, FOREIGN[source.value]?.includes(s.imported?.name)]),
      ),
  );
  for (const node of walk(program)) {
    const where = `${relative(SRC, path)}:${lineAt(node.start)}`;
    if (node.type === "JSXOpeningElement") {
      let root = node.name;
      while (root.type === "JSXMemberExpression") root = root.object;
      const name = text.slice(node.name.start, node.name.end);
      const isElement = /^[a-z][^.]*$/.test(name);
      if (!isElement && !imported.has(root.name)) continue;
      const attributes = node.attributes.filter((a) => a.type === "JSXAttribute");
      const isControl = imported.get(root.name) ||
        (root !== node.name && Object.values(FOREIGN).flat().includes(node.name.property.name)) ||
        // A link, or handlers that cannot be seen here.
        name === "a" ||
        (isElement && attributes.length < node.attributes.length) ||
        attributes.some(({ name: { name } }) => HANDLER.test(name) && !PASSIVE.test(name));
      if (!isControl) continue;
      const mark = attributes.find((a) => a.name.name === "data-agent");
      if (!mark)
        problems.push(`${where}: <${name}> does not say in data-agent how the agent does the same`);
      else if (mark.value?.type !== "Literal")
        problems.push(`${where}: data-agent must be a plain text`);
      else check(where, mark.value.value);
    } else if (node.type === "CallExpression" || node.type === "NewExpression") {
      const name = node.callee.name ?? node.callee.property?.name;
      if (!LISTENERS.has(name) || DEFINED_IN[name] === entry.name) continue;
      const note = notes.get(lineAt(node.start) - 1);
      if (note === undefined)
        problems.push(`${where}: ${name} needs a comment "// data-agent: …" in the line above`);
      else check(where, note);
    }
  }
}

if (problems.length > 0) {
  console.error(problems.join("\n"));
  console.error(
    "\nThe agent must be able to do whatever a user can do. See “The golden rule” in README.md.",
  );
  process.exit(1);
}
