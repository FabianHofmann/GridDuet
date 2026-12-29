import { create } from "zustand";

const KEY = "gridduet moving flows";
const calm = window.matchMedia("(prefers-reduced-motion: reduce)");

/** Whether the arrows on the map move with the flow. This stays in this browser. Until someone
    chooses, they rest if the system asks for less motion. */
export const useMotion = create<{ isMoving: boolean }>(() => ({
  isMoving: (localStorage.getItem(KEY) ?? (calm.matches ? "no" : "yes")) === "yes",
}));

export function moveFlows(isMoving: boolean) {
  localStorage.setItem(KEY, isMoving ? "yes" : "no");
  useMotion.setState({ isMoving });
}
