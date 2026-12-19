// An isometric repository stack. Decorative only, never represents measured data.
export function Layers() {
  return (
    <svg className="layers" viewBox="0 0 510 220" aria-hidden="true">
      <defs>
        <linearGradient id="plate" x2="0.9" y2="0.45">
          <stop stopColor="#8bc2ff" />
          <stop offset="1" stopColor="#2859ef" />
        </linearGradient>
        <linearGradient id="side">
          <stop stopColor="#457fff" />
          <stop offset=".5" stopColor="#224fdd" />
          <stop offset="1" stopColor="#123cc1" />
        </linearGradient>
        <pattern id="mesh" width="68" height="36" patternUnits="userSpaceOnUse">
          <path
            d="M0 0L68 36M0 36L68 0"
            stroke="#96bdff"
            strokeWidth=".65"
            opacity=".65"
          />
          <circle cx="34" cy="18" r="1.5" fill="#739ffc" />
        </pattern>
        <g id="tile">
          <path
            fill="url(#side)"
            d="M-89 0v11q0 4 6 7l73 38q10 5 20 0l73-38q6-3 6-7V0Z"
          />
          <path
            fill="url(#plate)"
            stroke="#cee7ff"
            d="M-84-6l74-39q10-5 20 0l74 39q10 6 0 12L10 45q-10 5-20 0L-84 6q-10-6 0-12Z"
          />
          <path
            d="m-73 14 5 2m4 2 5 2m4 2 5 2"
            stroke="#a6f6ff"
            strokeWidth="2"
          />
        </g>
        <g id="hub">
          <path fill="#98b7ff" d="m-16 0v5l16 9 16-9V0Z" />
          <path stroke="#82aafa" fill="#fff" d="m-16 0 16-9 16 9-16 9Z" />
          <ellipse rx="6" ry="3.3" fill="#4879ff" />
        </g>
      </defs>
      <path fill="url(#mesh)" d="M0 0h510v220H0z" />
      <g stroke="#638df7" strokeWidth="1.7" fill="none" strokeLinejoin="round">
        <path d="m100 70 50 27 69-36 75 39 92-49 52 27 90-48M67 170l85-45 82 43 43-23 72 38 89-47 76 41" />
        <path
          strokeDasharray="4 4"
          d="m128 220 112-59m80-81 88-47m-85 74 152 80"
        />
      </g>
      <use href="#hub" x="100" y="70" />
      <use href="#hub" x="438" y="78" />
      <use href="#hub" x="152" y="125" />
      <use href="#hub" x="438" y="136" />
      <g transform="translate(283 77)">
        <ellipse
          cy="72"
          rx="93"
          ry="38"
          fill="#397aff"
          opacity=".19"
          style={{ filter: "blur(10px)" }}
        />
        <use href="#tile" y="58" />
        <use href="#tile" y="29" />
        <use href="#tile" />
        <path
          d="m-43 0 22-12m-22 12 22 12m63-12L21-12M42 0 21 12M6-17-7 17"
          stroke="white"
          strokeWidth="7"
          fill="none"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      </g>
    </svg>
  );
}
