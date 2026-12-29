import type { DefaultProps, UpdateParameters } from "@deck.gl/core";
import { PathLayer } from "@deck.gl/layers";
import { GAP_OF_ARROWS, LOOP } from "./lanes";

/** In pixels. */
const STROKE = 1.7;
/** Milliseconds between two pictures. More of them would not look better at this speed. */
const PAUSE = 30;
/** Milliseconds until the browser is ready for the next picture, if this one took no time. */
const FRAME = 20;
/** The most that counts, because a page can also be busy with something else. */
const LONGEST = 500;

const block = `\
layout(std140) uniform flowUniforms {
  float time;
} flow;
`;
const flowUniforms = { name: "flow", vs: block, fs: block, uniformTypes: { time: "f32" } } as const;

/** Where the loop of all arrows is. */
export const secondOfLoop = () => (performance.now() / 1000) % LOOP;

interface Own<D> {
  /** For each point of the path: how far along it is, and the whole length, in parts of the world. */
  getAlong: (item: D) => [number, number][];
  /** Pixels per second, below zero against the path, the size in pixels, or 0 for no arrows, and
      how many pixels the arrows were along at the start of the loop. */
  getFlow: (item: D) => [number, number, number];
  isMoving: boolean;
}

interface Pace {
  isWaiting: boolean;
  /** Milliseconds that a picture takes longer than usual, about. */
  cost: number;
  next: () => void;
}

/**
 * Small arrows that move along each path. The graphics card finds where they are from the time
 * alone, so that thousands of lines need no work for each picture.
 */
export class FlowArrows<D> extends PathLayer<D, Own<D>> {
  static override layerName = "FlowArrows";
  static override defaultProps: DefaultProps = {
    getAlong: { type: "accessor", value: () => [] },
    getFlow: { type: "accessor", value: [0, 0, 0] },
    isMoving: true,
  };

  override getShaders() {
    const shaders = super.getShaders();
    return {
      ...shaders,
      modules: [...shaders.modules, flowUniforms],
      inject: {
        "vs:#decl": `
in vec2 instanceAlong;
in vec3 instanceFlow;
out vec3 vAlong;
out vec3 vFlow;
`,
        "vs:#main-end": `
vAlong = vec3(instanceAlong * 512.0 * project.scale, widthPixels.x);
vFlow = instanceFlow;
`,
        "fs:#decl": `
in vec3 vAlong;
in vec3 vFlow;
`,
        // An arrow is where the way along the line and the way across it add up to its tip.
        "fs:#main-end": `
float whole = vAlong.y;
float along = vAlong.x + vPathPosition.y * vAlong.z;
if (vFlow.x < 0.0) along = whole - along;
float across = abs(vPathPosition.x) * vAlong.z;
float gap = ${GAP_OF_ARROWS.toFixed(1)};
float start = flow.time < 0.0 ? mod(whole, gap) / 2.0 : vFlow.z + abs(vFlow.x) * flow.time;
float behind = mod(along + across - start + gap / 2.0, gap) - gap / 2.0;
float tip = along + across - behind;
float line = 1.0 - smoothstep(${(STROKE / 2 - 0.5).toFixed(2)}, ${(STROKE / 2 + 0.5).toFixed(2)}, abs(behind) * 0.7071);
float arm = 1.0 - smoothstep(vFlow.y - 0.5, vFlow.y + 0.5, across);
// They fade in and out at the ends, where the buses are.
float end = clamp((min(tip, whole - tip) - 3.0) / 6.0, 0.0, 1.0);
fragColor.a *= line * arm * end * step(0.01, vFlow.y);
if (fragColor.a < 0.01) discard;
`,
      },
    };
  }

  override initializeState() {
    super.initializeState();
    this.getAttributeManager()!.addInstanced({
      instanceAlong: { size: 2, accessor: "getAlong" },
      instanceFlow: { size: 3, accessor: "getFlow" },
    });
  }

  override updateState(params: UpdateParameters<this>) {
    super.updateState(params);
    if (params.props.isMoving !== params.oldProps.isMoving) this.setNeedsRedraw();
  }

  override draw(options: { uniforms: unknown }) {
    const { isMoving } = this.props;
    const time = isMoving ? secondOfLoop() : -1;
    (this.state.model as never as { shaderInputs: { setProps: (props: object) => void } }).shaderInputs.setProps({
      flow: { time },
    });
    super.draw(options as never);
    // From far away, all lines can be too short for an arrow.
    if (isMoving && this.getNumInstances() > 0) this.drawAgain();
  }

  /** Draw the next picture after a pause. This is kept in the state, which outlives the layer. */
  private drawAgain() {
    const state = this.state as { pace?: Pace };
    const pace = (state.pace ??= { isWaiting: false, cost: 0, next: () => {} });
    // Each change of the map replaces the layer, also during a pause.
    pace.next = () => this.setNeedsRedraw();
    if (pace.isWaiting) return;
    pace.isWaiting = true;
    const start = performance.now();
    // The browser draws nothing while the page is hidden, and this then waits, too.
    requestAnimationFrame(() => {
      // Without a graphics card, a picture of a large network takes long, and the page has to
      // wait for it. Then the pauses are longer, so that this takes a third of the time at most.
      const passed = performance.now() - start;
      pace.cost += (Math.min(LONGEST, Math.max(0, passed - FRAME)) - pace.cost) / 4;
      setTimeout(() => {
        pace.isWaiting = false;
        pace.next();
      }, Math.max(PAUSE - passed, 2 * pace.cost));
    });
  }
}

/** The width of a path that has room for arrows of this size. */
export const widthOf = (size: number) => 2 * (size + STROKE);
