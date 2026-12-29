import "./Bird.css";

/** A bird on a power line, for a place where nothing is yet. */
export const Bird = () => (
  <svg className="bird-on-line" viewBox="0 0 150 64" aria-hidden="true">
    <path className="line" d="M0 22Q38 44 76 24M88 24Q120 42 150 30M82 62V12M71 20H93M74 29H90" />
    <g className="bird">
      <path className="body" d="M22 24.5q1-8.5 9-8.5 6 0 7 5l5 1.6-5 1.8q-1.5 8.6-9 8.6-5 0-6-3.5l-8 3.5z" />
      <circle className="eye" cx="33.5" cy="21" r="1.1" />
      <path className="line" d="M28 33v3M31 33v3.5" />
    </g>
  </svg>
);
