import {
  Atom, BatteryMedium, Boxes, Car, Circle, Cloud, Cylinder, Droplets, Factory, Flame, Fuel, House, Leaf,
  Mountain, Plane, Repeat, Ship, Sun, Thermometer, Wind, Zap, type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import type { Picture } from "./technology";

const ICONS: Record<Picture, LucideIcon> = {
  wind: Wind, sun: Sun, atom: Atom, leaf: Leaf, factory: Factory, flame: Flame, mountain: Mountain,
  water: Droplets, battery: BatteryMedium, tank: Cylinder, heat: Thermometer, car: Car, ship: Ship,
  plane: Plane, cloud: Cloud, oil: Fuel, bolt: Zap, house: House, swap: Repeat, parts: Boxes, dot: Circle,
};
/** What is behind a picture: round, or longer to have room for a number. */
export const PLATES = { round: 24, long: 40, longer: 48 };
export type Plate = keyof typeof PLATES;
export const HEIGHT = 24;

interface Cell {
  x: number;
  y: number;
  width: number;
  height: number;
  mask: true;
}
export interface Atlas {
  image: ImageBitmap;
  cells: Record<Picture | Plate, Cell>;
}

/** Pixels of the image for one on the map, for sharp screens. */
const SCALE = 4;
/** Around each, so that none bleeds into the next one. */
const SPACE = 8;

/** Draw all pictures in one image, in white. The map gives them their colours. */
async function draw(): Promise<Atlas> {
  const names = Object.keys(ICONS) as Picture[];
  const root = createRoot(document.createElement("div"));
  const holder = await new Promise<HTMLElement>((resolve) =>
    root.render(
      <div ref={(element) => void (element && resolve(element))}>
        {names.map((name) => {
          const Icon = ICONS[name];
          return <Icon key={name} size={HEIGHT * SCALE} color="#fff" strokeWidth={2.4} />;
        })}
      </div>,
    ),
  );
  const sources = [...holder.children].map((svg) => new XMLSerializer().serializeToString(svg));
  root.unmount();
  const images = await Promise.all(
    sources.map(async (source) => {
      const image = new Image();
      image.src = `data:image/svg+xml,${encodeURIComponent(source)}`;
      await image.decode();
      return image;
    }),
  );
  const size = HEIGHT * SCALE;
  const step = size + SPACE;
  const plates = Object.entries(PLATES) as [Plate, number][];
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(names.length * step, plates.reduce((all, [, width]) => all + width * SCALE + SPACE, 0));
  canvas.height = 2 * step;
  const context = canvas.getContext("2d")!;
  context.fillStyle = "#fff";
  const cells = {} as Atlas["cells"];
  for (const [i, name] of names.entries()) {
    cells[name] = { x: i * step, y: 0, width: size, height: size, mask: true };
    context.drawImage(images[i]!, i * step, 0, size, size);
  }
  let x = 0;
  for (const [name, width] of plates) {
    cells[name] = { x, y: step, width: width * SCALE, height: size, mask: true };
    context.beginPath();
    context.roundRect(x, step, width * SCALE, size, size / 2);
    context.fill();
    x += width * SCALE + SPACE;
  }
  return { image: await createImageBitmap(canvas), cells };
}

let drawn: Promise<Atlas> | undefined;

/** The pictures for the map, or null until they are drawn. */
export function useAtlas(): Atlas | null {
  const [atlas, setAtlas] = useState<Atlas | null>(null);
  useEffect(() => {
    let isCurrent = true;
    drawn ??= draw();
    drawn.then(
      (found) => isCurrent && setAtlas(found),
      (error: unknown) => {
        // The next map tries again.
        drawn = undefined;
        console.error("The pictures for the map could not be drawn.", error);
      },
    );
    return () => {
      isCurrent = false;
    };
  }, []);
  return atlas;
}
