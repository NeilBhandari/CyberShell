/** A faceted glass shield, engraved on a stack of floating circuit layers. */
export function Art() {
  const edge =
    "M190 95 297 46 Q306 42 317 46 L424 95 Q437 102 424 110 L318 161 Q306 166 294 161 L189 110 Q177 103 190 95Z";
  return (
    <svg className="art" viewBox="0 0 530 260" aria-hidden="true">
      <defs>
        <linearGradient id="edge">
          <stop stopColor="#9576ff" />
          <stop offset=".35" stopColor="#452bb5" />
          <stop offset=".5" stopColor="#c1adff" />
          <stop offset=".6" stopColor="#6840ed" />
          <stop offset=".88" stopColor="#332089" />
          <stop offset="1" stopColor="#a07dff" />
        </linearGradient>
        <linearGradient id="glass" x2=".4" y2="1">
          <stop stopColor="#3d2985" />
          <stop offset=".54" stopColor="#8663fb" />
          <stop offset="1" stopColor="#4428b2" />
        </linearGradient>
        <linearGradient id="rim" x2="1" y2=".3">
          <stop stopColor="#8664e7" />
          <stop offset=".4" stopColor="#eadbff" />
          <stop offset=".8" stopColor="#c8b4ff" />
          <stop offset="1" stopColor="#9672ff" />
        </linearGradient>
        <radialGradient id="bloom">
          <stop stopColor="#7954ff" stopOpacity=".83" />
          <stop offset="1" stopColor="#582aff" stopOpacity="0" />
        </radialGradient>
        <pattern id="mesh" patternUnits="userSpaceOnUse" width="64" height="30">
          <path
            d="M0 0 64 30M0 30 64 0"
            stroke="#997dff"
            strokeWidth=".6"
            opacity=".19"
          />
          <circle cx="32" cy="15" r="1" fill="#ab91ff" opacity=".45" />
        </pattern>
        <filter id="blur" x="-50%" y="-100%" width="200%" height="300%">
          <feGaussianBlur stdDeviation="6" />
        </filter>
        <path id="plate" d={edge} />
      </defs>
      <ellipse
        cx="307"
        cy="142"
        rx="255"
        ry="157"
        fill="url(#bloom)"
        opacity=".54"
      />
      <path fill="url(#mesh)" d="M0 0h530v260H0z" />
      <g fill="none" stroke="#987bff">
        {[
          "M0 225 150 155h72",
          "M65 10 170 60h66l80 38",
          "M530 20 403 80",
          "M161 260 262 213",
          "M353 182 479 242",
          "M388 141h66l76-36",
          "M53 92 159 142h55",
          "M403 127 530 187",
          "M356 65l71-34h62",
        ].map((d, i) => (
          <path key={i} d={d} opacity=".57" />
        ))}
      </g>
      {[
        [149, 155],
        [170, 60],
        [454, 141],
        [159, 142],
        [478, 242],
        [427, 31],
        [96, 206],
        [468, 158],
        [221, 232],
        [489, 31],
        [124, 37],
        [438, 95],
      ].map(([x, y]) => (
        <g key={x}>
          <circle cx={x} cy={y} r="7" fill="#9876ff" filter="url(#blur)" />
          <circle cx={x} cy={y} r="2.3" fill="#e1d4ff" />
        </g>
      ))}
      <g transform="translate(4 8)">
        {[52, 27, 0].map((y, i) => (
          <g key={y} transform={"translate(0 " + y + ")"}>
            <use
              href="#plate"
              stroke="#7441ff"
              strokeWidth="12"
              filter="url(#blur)"
              transform="translate(0,13)"
            />
            <path
              d="M184 102v13q0 5 8 9l102 49q12 6 24 0l106-51q6-3 6-8v-12L305 145Z"
              fill="url(#edge)"
              stroke="#b590ff"
              strokeWidth=".8"
            />
            <use
              href="#plate"
              fill={i === 2 ? "url(#glass)" : "#251861"}
              stroke="url(#rim)"
              strokeWidth="1.6"
            />
            <use
              href="#plate"
              fill="none"
              stroke="#c4adff"
              strokeWidth=".9"
              opacity=".55"
              transform="translate(24.5,8) scale(.92)"
            />
            {[0, 1, 2].map((k) => (
              <path
                key={k}
                d={"M" + (384 + 8 * k) + " " + (135 - 4 * k) + "v5"}
                stroke="#e4daff"
                strokeWidth="2"
              />
            ))}
          </g>
        ))}
        <g
          transform="matrix(1.36 .16 -.36 .83 252 50)"
          fill="none"
          stroke="#e6dcff"
          strokeWidth="6"
          strokeLinejoin="round"
          strokeLinecap="round"
        >
          <path
            d="M54 12 Q70 23 91 26V55Q90 77 54 94Q18 77 17 55V26Q38 23 54 12Z"
            fill="#5836ce"
            opacity=".95"
          />
          <path d="M37 49 51 63 72 35" stroke="white" strokeWidth="7" />
        </g>
      </g>
    </svg>
  );
}
