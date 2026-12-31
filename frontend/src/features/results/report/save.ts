/** Make a file of the report, as it is on the page. It is light, also if the page is dark. */
import { whileLight } from "../../../core/theme";

const escape = (text: string) =>
  text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll('"', "&quot;");

/** The file has all that it needs. Nothing in it may tell others that it was opened. */
const POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:";

const PAGE = `
:root, body { height: auto; overflow: visible; background: #fff; }
body { margin: 0; display: block; }
.report-page { max-width: 860px; margin: 0 auto; padding: 32px 24px; box-shadow: none; border: 0; }
.report-block, .report-chart, tr, li { break-inside: avoid; }
.report-block > h2 { break-after: avoid; }
.report-block { display: block !important; }
.report-page .report-chart { height: auto; }
.report-chart .fill > div { position: static; }
.report-chart .heatmap { grid-template-rows: 220px auto auto; }
[data-dimmed="true"] { opacity: 1 !important; }
@page { margin: 14mm; }
@media print { .report-page { max-width: none; padding: 0; } }
* { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
`;

/** A copy without anything that needs the app: buttons are text, and canvases are pictures. */
function still(page: HTMLElement): string {
  const copy = page.cloneNode(true) as HTMLElement;
  const drawn = page.querySelectorAll("canvas");
  copy.querySelectorAll("canvas").forEach((canvas, i) => {
    const image = document.createElement("img");
    image.src = drawn[i]!.toDataURL();
    image.alt = canvas.getAttribute("aria-label") ?? "";
    image.className = `canvas ${canvas.className}`;
    canvas.replaceWith(image);
  });
  copy.querySelectorAll("[data-screen], .cursor, .hover").forEach((element) => element.remove());
  copy.querySelectorAll("button").forEach((button) => {
    const text = document.createElement("span");
    text.className = `button ${button.className}`;
    text.append(...button.childNodes);
    button.replaceWith(text);
  });
  copy.querySelectorAll("*").forEach((element) => {
    for (const name of ["data-agent", "title", "tabindex"]) element.removeAttribute(name);
  });
  // The width of the charts was measured on the page.
  drawChartsToScale(copy, page);
  return copy.outerHTML;
}

function drawChartsToScale(copy: HTMLElement, page: HTMLElement) {
  const maps = page.querySelectorAll<HTMLElement>(".pie-map");
  copy.querySelectorAll<HTMLElement>(".pie-map").forEach((map, i) => {
    const { width, height } = maps[i]!.getBoundingClientRect();
    const isAbove = getComputedStyle(maps[i]!.parentElement!).flexDirection === "column";
    map.style.cssText += `; aspect-ratio: ${width} / ${height}; min-height: 0; align-self: ${isAbove ? "stretch" : "flex-start"};`;
    // What is drawn over the picture shrinks with it.
    map.querySelector(":scope > svg")!.setAttribute("viewBox", `0 0 ${width} ${height}`);
  });
  const shown = page.querySelectorAll<SVGSVGElement>("svg.time-chart");
  copy.querySelectorAll<SVGSVGElement>("svg.time-chart").forEach((svg, i) => {
    const { width, height } = shown[i]!.getBoundingClientRect();
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.style.cssText = "width: 100%; height: auto;";
  });
}

const asData = (blob: Blob) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });

/** The look of the page. A file takes the font with it, but only its Latin letters. */
async function styles(isFile: boolean): Promise<string> {
  const found: string[] = [];
  for (const sheet of document.styleSheets) {
    for (const rule of sheet.cssRules) {
      if (!(rule instanceof CSSFontFaceRule)) {
        found.push(rule.cssText);
        continue;
      }
      const source = /url\("?([^")]+)"?\)/.exec(rule.cssText)?.[1];
      if (!source || !/U\+0(000)?-(00)?FF/i.test(rule.cssText)) continue;
      const { href } = new URL(source, sheet.href ?? document.baseURI);
      // The page itself may not load a font from its own text.
      const font = isFile ? await asData(await (await fetch(href)).blob()) : href;
      found.push(rule.cssText.replace(source, font));
    }
  }
  return found.join("\n").replaceAll("</", "<\\/");
}

async function toHtml(page: HTMLElement, title: string, isFile: boolean): Promise<string> {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
${isFile ? `<meta http-equiv="Content-Security-Policy" content="${POLICY}">` : ""}
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escape(title)}</title>
<style>${await styles(isFile)}
${PAGE}</style>
</head>
<body>
${whileLight(() => still(page))}
</body>
</html>
`;
}

const fileName = (title: string) => title.normalize("NFKC").trim().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "") || "report";

export async function saveHtml(page: HTMLElement, title: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([await toHtml(page, title, true)], { type: "text/html" }));
  link.download = `${fileName(title)}.html`;
  link.click();
  // The browser reads it after this.
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

/** Open the print dialog with the report alone. There it can become a PDF. */
export async function print(page: HTMLElement, title: string) {
  const html = await toHtml(page, title, false);
  const frame = document.createElement("iframe");
  frame.className = "print-frame";
  frame.onload = () => {
    const inside = frame.contentWindow!;
    inside.onafterprint = () => frame.remove();
    inside.focus();
    inside.print();
  };
  document.querySelector(".print-frame")?.remove();
  frame.srcdoc = html;
  document.body.append(frame);
}
