/**
 * Ilustrações vetoriais da landing page (somente demonstrativas, fundo preto com uma cor de destaque por cena).
 * Cada cena usa viewBox 400×400 com "slice": funciona em cards 16:9, 4:3 e 9:16 (o centro é sempre preservado).
 */
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

interface Tone { black: string; black2: string; deep: string; mid: string; strong: string; brand: string; vivid: string; light: string; pale: string; white: string; gray: string }

const NEUTRAL = { black: "#080808", black2: "#0E0E0E", white: "#FFFFFF", gray: "#A0A0A0" };
const LIME: Tone = { ...NEUTRAL, deep: "#1C2109", mid: "#272E0C", strong: "#4C5C0D", brand: "#7F9B05", vivid: "#B9E900", light: "#D5FF00", pale: "#F1FFB3" };
const VIOLET: Tone = { ...NEUTRAL, deep: "#1A1030", mid: "#261447", strong: "#3F1A80", brand: "#6426D1", vivid: "#873BFF", light: "#BF9BFF", pale: "#DDCBFF" };
const MAGENTA: Tone = { ...NEUTRAL, deep: "#280B1B", mid: "#3B1027", strong: "#74124A", brand: "#B80F64", vivid: "#FF168A", light: "#FF8CC5", pale: "#FFD0E6" };

/** Cada cena tem uma única cor de destaque (os ids dos gradientes são fixos por cena). */
const TONES: Record<ArtVariant, Tone> = {
  podcast: MAGENTA, live: LIME, short: LIME, character: VIOLET, fantasy: VIOLET, environment: LIME,
  city: MAGENTA, robot: LIME, story: VIOLET, creative: MAGENTA, editor: LIME, creature: VIOLET,
};

export type ArtVariant =
  | "podcast"
  | "live"
  | "short"
  | "character"
  | "fantasy"
  | "environment"
  | "city"
  | "robot"
  | "story"
  | "creative"
  | "editor"
  | "creature";

function Frame({ P, id, children, glow = "50% 35%" }: { P: Tone; id: string; children: ReactNode; glow?: string }) {
  const [gx, gy] = glow.split(" ");
  return (
    <>
      <defs>
        <radialGradient id={`${id}-bg`} cx={gx} cy={gy} r="75%">
          <stop offset="0" stopColor={P.deep} />
          <stop offset="0.55" stopColor={P.black2} />
          <stop offset="1" stopColor={P.black} />
        </radialGradient>
      </defs>
      <rect width="400" height="400" fill={`url(#${id}-bg)`} />
      {children}
    </>
  );
}

const Stars = ({ P, seed = 1, n = 28, h = 220 }: { P: Tone; seed?: number; n?: number; h?: number }) => (
  <g fill={P.white}>
    {Array.from({ length: n }).map((_, i) => {
      const x = (i * 97 * seed + 31) % 400;
      const y = (i * 53 * seed + 17) % h;
      return <circle key={i} cx={x} cy={y} r={i % 5 === 0 ? 1.4 : 0.7} opacity={0.25 + ((i * 7) % 6) / 10} />;
    })}
  </g>
);

const scenes: Record<ArtVariant, (P: Tone) => ReactNode> = {
  podcast: (P) => (
    <Frame P={P} id="pod" glow="50% 30%">
      <defs>
        <radialGradient id="pod-lamp" cx="50%" cy="20%" r="45%">
          <stop offset="0" stopColor={P.vivid} stopOpacity="0.55" />
          <stop offset="1" stopColor={P.vivid} stopOpacity="0" />
        </radialGradient>
        <linearGradient id="pod-fig" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={P.mid} />
          <stop offset="1" stopColor={P.black} />
        </linearGradient>
      </defs>
      <rect width="400" height="400" fill="url(#pod-lamp)" />
      {/* parede com painéis acústicos */}
      <g opacity="0.35" stroke={P.brand} strokeWidth="1">
        {Array.from({ length: 9 }).map((_, i) => (
          <rect key={i} x={20 + i * 42} y="40" width="34" height="150" rx="6" fill={P.deep} />
        ))}
      </g>
      <rect x="0" y="250" width="400" height="150" fill={P.black} />
      <rect x="40" y="248" width="320" height="10" rx="5" fill={P.mid} />
      {/* apresentadores */}
      {[110, 290].map((cx, i) => (
        <g key={cx}>
          <path d={`M${cx - 62} 262 Q${cx - 58} 200 ${cx} 196 Q${cx + 58} 200 ${cx + 62} 262 Z`} fill="url(#pod-fig)" stroke={P.vivid} strokeOpacity="0.6" />
          <circle cx={cx} cy="160" r="34" fill="url(#pod-fig)" stroke={P.light} strokeOpacity="0.7" strokeWidth="1.5" />
          <path d={`M${cx - 36} 152 Q${cx} 112 ${cx + 36} 152`} fill="none" stroke={P.light} strokeWidth="4" strokeLinecap="round" />
          <rect x={cx - 40} y="146" width="8" height="18" rx="4" fill={P.vivid} />
          <rect x={cx + 32} y="146" width="8" height="18" rx="4" fill={P.vivid} />
          {/* microfone */}
          <path d={`M${i ? cx - 70 : cx + 70} 250 L${i ? cx - 50 : cx + 50} 205 L${i ? cx - 28 : cx + 28} 196`} stroke={P.gray} strokeWidth="3" fill="none" />
          <rect x={(i ? cx - 34 : cx + 22) - 2} y="180" width="16" height="28" rx="8" fill={P.light} />
        </g>
      ))}
      {/* legenda viral */}
      <rect x="70" y="292" width="260" height="40" rx="12" fill={P.black} stroke={P.vivid} strokeOpacity="0.5" />
      <text x="200" y="318" textAnchor="middle" fontFamily="system-ui, sans-serif" fontSize="17" fontWeight="800" fill={P.white}>
        E FOI AÍ QUE <tspan fill={P.light}>TUDO MUDOU</tspan>
      </text>
      {/* forma de onda */}
      <g fill={P.vivid}>
        {Array.from({ length: 40 }).map((_, i) => {
          const h = Math.round(4 + Math.abs(Math.sin(i * 1.7) * 18) + (i % 3) * 2);
          return <rect key={i} x={40 + i * 8} y={365 - h / 2} width="4" height={h} rx="2" opacity={0.4 + (i % 4) * 0.15} />;
        })}
      </g>
      <circle cx="34" cy="26" r="5" fill={P.vivid} />
      <text x="46" y="31" fontFamily="system-ui" fontSize="12" fontWeight="700" fill={P.white}>REC</text>
    </Frame>
  ),

  live: (P) => (
    <Frame P={P} id="live" glow="40% 40%">
      <defs>
        <linearGradient id="live-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={P.mid} />
          <stop offset="1" stopColor={P.black2} />
        </linearGradient>
      </defs>
      <rect x="22" y="40" width="356" height="250" rx="16" fill="url(#live-sky)" stroke={P.brand} strokeOpacity="0.6" />
      <circle cx="120" cy="110" r="30" fill={P.light} opacity="0.9" />
      <polygon points="22,250 110,150 170,215 240,130 330,230 378,180 378,290 22,290" fill={P.deep} />
      <polygon points="22,290 80,220 150,260 230,200 300,250 378,215 378,290" fill={P.brand} opacity="0.55" />
      {/* personagem do jogo */}
      <g transform="translate(205 205)">
        <rect x="-9" y="-30" width="18" height="30" rx="6" fill={P.white} />
        <circle cx="0" cy="-40" r="9" fill={P.white} />
        <rect x="9" y="-26" width="22" height="5" rx="2" fill={P.light} />
      </g>
      {/* chat */}
      <g fontFamily="system-ui" fontSize="10">
        {["GG demais!!", "corta essa parte", "CLIPA ISSO!!", "que jogada"].map((t, i) => (
          <g key={t} transform={`translate(262 ${66 + i * 30})`}>
            <rect width="104" height="22" rx="11" fill={P.black} opacity="0.75" />
            <circle cx="11" cy="11" r="5" fill={i % 2 ? P.light : P.vivid} />
            <text x="22" y="15" fill={P.white}>{t}</text>
          </g>
        ))}
      </g>
      {/* facecam */}
      <rect x="36" y="196" width="78" height="80" rx="12" fill={P.black} stroke={P.vivid} strokeWidth="2" />
      <circle cx="75" cy="228" r="16" fill={P.mid} stroke={P.light} />
      <path d="M48 276 Q75 240 102 276" fill={P.mid} stroke={P.light} />
      <rect x="36" y="54" width="70" height="22" rx="6" fill={P.vivid} />
      <circle cx="49" cy="65" r="4" fill={P.white} />
      <text x="58" y="69" fontFamily="system-ui" fontSize="11" fontWeight="800" fill={P.white}>AO VIVO</text>
      {/* linha do tempo de cortes */}
      <rect x="22" y="318" width="356" height="8" rx="4" fill={P.deep} />
      <rect x="22" y="318" width="210" height="8" rx="4" fill={P.brand} />
      {[70, 150, 205, 290].map((x) => (
        <rect key={x} x={x} y="310" width="26" height="24" rx="6" fill={P.light} opacity="0.85" />
      ))}
      <text x="22" y="362" fontFamily="system-ui" fontSize="12" fill={P.gray}>4 momentos detectados</text>
    </Frame>
  ),

  short: (P) => (
    <Frame P={P} id="short" glow="50% 50%">
      <defs>
        <linearGradient id="short-scr" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={P.brand} />
          <stop offset="1" stopColor={P.deep} />
        </linearGradient>
      </defs>
      <rect x="120" y="20" width="160" height="340" rx="28" fill={P.black} stroke={P.light} strokeOpacity="0.5" strokeWidth="2" />
      <rect x="130" y="30" width="140" height="320" rx="20" fill="url(#short-scr)" />
      <circle cx="200" cy="150" r="46" fill={P.black2} opacity="0.6" />
      <circle cx="200" cy="138" r="18" fill={P.light} />
      <path d="M168 196 Q200 156 232 196" fill={P.light} />
      <rect x="146" y="232" width="108" height="30" rx="8" fill={P.black} opacity="0.8" />
      <text x="200" y="252" textAnchor="middle" fontFamily="system-ui" fontSize="13" fontWeight="800" fill={P.white}>
        ISSO É <tspan fill={P.light}>INSANO</tspan>
      </text>
      <g fill={P.white}>
        <circle cx="252" cy="200" r="9" opacity="0.9" />
        <circle cx="252" cy="226" r="9" opacity="0.7" />
        <circle cx="252" cy="252" r="9" opacity="0.5" />
      </g>
      <rect x="146" y="320" width="108" height="4" rx="2" fill={P.white} opacity="0.3" />
      <rect x="146" y="320" width="62" height="4" rx="2" fill={P.white} />
      <rect x="60" y="120" width="44" height="78" rx="10" fill={P.deep} stroke={P.brand} opacity="0.7" />
      <rect x="296" y="160" width="44" height="78" rx="10" fill={P.deep} stroke={P.brand} opacity="0.7" />
    </Frame>
  ),

  character: (P) => (
    <Frame P={P} id="char" glow="50% 25%">
      <defs>
        <radialGradient id="char-head" cx="35%" cy="30%" r="70%">
          <stop offset="0" stopColor={P.light} />
          <stop offset="0.45" stopColor={P.vivid} />
          <stop offset="1" stopColor={P.mid} />
        </radialGradient>
        <radialGradient id="char-body" cx="35%" cy="25%" r="80%">
          <stop offset="0" stopColor={P.vivid} />
          <stop offset="1" stopColor={P.deep} />
        </radialGradient>
        <linearGradient id="char-spot" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={P.light} stopOpacity="0.35" />
          <stop offset="1" stopColor={P.light} stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points="170,0 230,0 330,400 70,400" fill="url(#char-spot)" />
      <ellipse cx="200" cy="350" rx="110" ry="18" fill={P.black} opacity="0.8" />
      <ellipse cx="200" cy="350" rx="80" ry="10" fill={P.vivid} opacity="0.25" />
      <rect x="140" y="230" width="120" height="120" rx="56" fill="url(#char-body)" />
      <ellipse cx="200" cy="160" rx="92" ry="86" fill="url(#char-head)" />
      <ellipse cx="160" cy="105" rx="22" ry="12" fill={P.white} opacity="0.35" transform="rotate(-25 160 105)" />
      {/* orelhas */}
      <ellipse cx="118" cy="92" rx="16" ry="30" fill="url(#char-head)" transform="rotate(-25 118 92)" />
      <ellipse cx="282" cy="92" rx="16" ry="30" fill="url(#char-head)" transform="rotate(25 282 92)" />
      {/* olhos */}
      {[165, 235].map((x) => (
        <g key={x}>
          <ellipse cx={x} cy="168" rx="22" ry="26" fill={P.white} />
          <ellipse cx={x + 3} cy="172" rx="13" ry="16" fill={P.black} />
          <circle cx={x + 8} cy="164" r="5" fill={P.white} />
        </g>
      ))}
      <path d="M182 212 Q200 226 218 212" stroke={P.black} strokeWidth="5" fill="none" strokeLinecap="round" />
      <ellipse cx="146" cy="205" rx="12" ry="7" fill={P.light} opacity="0.5" />
      <ellipse cx="254" cy="205" rx="12" ry="7" fill={P.light} opacity="0.5" />
      <ellipse cx="200" cy="244" rx="70" ry="10" fill={P.black} opacity="0.25" />
    </Frame>
  ),

  fantasy: (P) => (
    <Frame P={P} id="fan" glow="70% 25%">
      <defs>
        <radialGradient id="fan-moon" cx="50%" cy="50%" r="50%">
          <stop offset="0" stopColor={P.light} stopOpacity="0.6" />
          <stop offset="1" stopColor={P.light} stopOpacity="0" />
        </radialGradient>
        <linearGradient id="fan-fog" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={P.vivid} stopOpacity="0" />
          <stop offset="1" stopColor={P.vivid} stopOpacity="0.35" />
        </linearGradient>
      </defs>
      <Stars P={P} seed={3} />
      <circle cx="285" cy="95" r="90" fill="url(#fan-moon)" />
      <circle cx="285" cy="95" r="38" fill={P.light} />
      <circle cx="272" cy="86" r="8" fill={P.vivid} opacity="0.35" />
      <polygon points="0,260 70,170 130,230 200,140 280,240 340,180 400,230 400,400 0,400" fill={P.mid} />
      {/* castelo */}
      <g fill={P.black}>
        <rect x="160" y="170" width="80" height="140" />
        <rect x="140" y="140" width="28" height="170" />
        <rect x="232" y="130" width="28" height="180" />
        <polygon points="140,140 154,104 168,140" />
        <polygon points="232,130 246,88 260,130" />
        <rect x="188" y="120" width="24" height="60" />
        <polygon points="186,120 200,80 214,120" />
      </g>
      <g fill={P.vivid}>
        <rect x="150" y="160" width="7" height="12" rx="3" />
        <rect x="243" y="150" width="7" height="12" rx="3" />
        <rect x="196" y="140" width="8" height="14" rx="4" />
        <rect x="176" y="210" width="10" height="16" rx="5" />
        <rect x="214" y="210" width="10" height="16" rx="5" />
      </g>
      <polygon points="0,320 90,270 170,310 260,265 340,300 400,280 400,400 0,400" fill={P.deep} />
      <rect y="240" width="400" height="160" fill="url(#fan-fog)" />
      <polygon points="0,360 120,325 230,355 330,330 400,345 400,400 0,400" fill={P.black} />
      {/* dragão ao longe */}
      <path d="M70 120 q14 -10 26 0 q8 -14 20 -4 q-10 2 -14 10 q-14 8 -32 -6z" fill={P.black} opacity="0.9" />
    </Frame>
  ),

  environment: (P) => (
    <Frame P={P} id="env" glow="50% 55%">
      <defs>
        <linearGradient id="env-floor" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={P.vivid} stopOpacity="0.5" />
          <stop offset="1" stopColor={P.vivid} stopOpacity="0" />
        </linearGradient>
        <radialGradient id="env-orb" cx="40%" cy="35%" r="60%">
          <stop offset="0" stopColor={P.white} />
          <stop offset="0.4" stopColor={P.light} />
          <stop offset="1" stopColor={P.brand} />
        </radialGradient>
      </defs>
      <g stroke="url(#env-floor)" strokeWidth="1">
        {Array.from({ length: 15 }).map((_, i) => (
          <line key={`v${i}`} x1="200" y1="220" x2={-300 + i * 71} y2="400" />
        ))}
        {[230, 245, 265, 292, 330, 380].map((y) => (
          <line key={y} x1="0" y1={y} x2="400" y2={y} />
        ))}
      </g>
      <rect y="218" width="400" height="3" fill={P.light} opacity="0.6" />
      {[
        { x: 90, y: 250, s: 46 },
        { x: 290, y: 270, s: 58 },
        { x: 250, y: 150, s: 30 },
        { x: 120, y: 130, s: 24 },
      ].map(({ x, y, s }) => (
        <g key={`${x}${y}`}>
          <polygon points={`${x},${y} ${x + s},${y - s / 2} ${x + 2 * s},${y} ${x + s},${y + s / 2}`} fill={P.light} />
          <polygon points={`${x},${y} ${x + s},${y + s / 2} ${x + s},${y + 1.6 * s} ${x},${y + 1.1 * s}`} fill={P.brand} />
          <polygon points={`${x + s},${y + s / 2} ${x + 2 * s},${y} ${x + 2 * s},${y + 1.1 * s} ${x + s},${y + 1.6 * s}`} fill={P.deep} />
        </g>
      ))}
      <circle cx="200" cy="170" r="40" fill="url(#env-orb)" />
      <circle cx="200" cy="170" r="70" fill={P.vivid} opacity="0.15" />
      <ellipse cx="200" cy="300" rx="60" ry="8" fill={P.vivid} opacity="0.3" />
    </Frame>
  ),

  city: (P) => (
    <Frame P={P} id="city" glow="50% 70%">
      <defs>
        <linearGradient id="city-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={P.black} />
          <stop offset="0.7" stopColor={P.strong} />
          <stop offset="1" stopColor={P.vivid} />
        </linearGradient>
      </defs>
      <rect width="400" height="300" fill="url(#city-sky)" />
      <Stars P={P} seed={5} n={18} h={140} />
      {[
        [10, 170, 50], [60, 120, 40], [100, 190, 36], [136, 80, 50], [186, 150, 30], [216, 60, 44],
        [260, 140, 40], [300, 100, 48], [348, 160, 52],
      ].map(([x, y, w], i) => (
        <g key={x}>
          <rect x={x} y={y} width={w} height={400 - y} fill={i % 2 ? P.black2 : P.black} />
          {Array.from({ length: 10 }).map((_, j) => (
            <rect key={j} x={x + 6 + (j % 3) * ((w - 12) / 3)} y={y + 12 + Math.floor(j / 3) * 22} width="5" height="8"
              fill={j % 4 === 0 ? P.light : P.brand} opacity={j % 3 === 0 ? 0.9 : 0.4} />
          ))}
        </g>
      ))}
      <rect y="300" width="400" height="100" fill={P.black} />
      <g stroke={P.light} strokeWidth="2" strokeLinecap="round">
        <line x1="40" y1="250" x2="110" y2="240" opacity="0.7" />
        <line x1="250" y1="200" x2="330" y2="188" opacity="0.5" />
      </g>
      <rect y="300" width="400" height="2" fill={P.vivid} />
      <g opacity="0.35">
        <rect x="136" y="304" width="50" height="60" fill={P.vivid} />
        <rect x="216" y="304" width="44" height="80" fill={P.vivid} />
      </g>
    </Frame>
  ),

  robot: (P) => (
    <Frame P={P} id="rob" glow="50% 40%">
      <defs>
        <linearGradient id="rob-visor" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={P.light} />
          <stop offset="0.5" stopColor={P.brand} />
          <stop offset="1" stopColor={P.black} />
        </linearGradient>
        <radialGradient id="rob-helm" cx="35%" cy="30%" r="75%">
          <stop offset="0" stopColor={P.white} />
          <stop offset="0.35" stopColor={P.pale} />
          <stop offset="1" stopColor={P.strong} />
        </radialGradient>
      </defs>
      <Stars P={P} seed={7} n={30} h={400} />
      <path d="M90 400 Q100 290 200 280 Q300 290 310 400 Z" fill="url(#rob-helm)" />
      <circle cx="200" cy="180" r="110" fill="url(#rob-helm)" />
      <rect x="112" y="128" width="176" height="110" rx="55" fill="url(#rob-visor)" stroke={P.black} strokeWidth="6" />
      <path d="M135 160 Q170 138 215 150" stroke={P.white} strokeWidth="6" strokeLinecap="round" opacity="0.6" fill="none" />
      <circle cx="245" cy="205" r="10" fill={P.white} opacity="0.25" />
      <rect x="180" y="320" width="40" height="22" rx="6" fill={P.vivid} />
      <circle cx="200" cy="80" r="6" fill={P.vivid} />
    </Frame>
  ),

  story: (P) => (
    <Frame P={P} id="sto" glow="50% 50%">
      {[
        [30, 40, "fantasy"], [210, 40, "char"], [30, 210, "city"], [210, 210, "env"],
      ].map(([x, y, k], i) => (
        <g key={i}>
          <rect x={x as number} y={y as number} width="160" height="150" rx="14" fill={P.black} stroke={P.brand} strokeOpacity="0.7" />
          <rect x={(x as number) + 8} y={(y as number) + 8} width="144" height="98" rx="8" fill={i % 2 ? P.deep : P.mid} />
          {k === "fantasy" && <circle cx={(x as number) + 110} cy={(y as number) + 40} r="16" fill={P.light} />}
          {k === "fantasy" && <polygon points={`${(x as number) + 8},${(y as number) + 106} ${(x as number) + 60},${(y as number) + 50} ${(x as number) + 100},${(y as number) + 90} ${(x as number) + 152},${(y as number) + 60} ${(x as number) + 152},${(y as number) + 106}`} fill={P.brand} />}
          {k === "char" && <circle cx={(x as number) + 80} cy={(y as number) + 56} r="28" fill={P.vivid} />}
          {k === "char" && <circle cx={(x as number) + 72} cy={(y as number) + 52} r="6" fill={P.white} />}
          {k === "char" && <circle cx={(x as number) + 90} cy={(y as number) + 52} r="6" fill={P.white} />}
          {k === "city" && [0, 1, 2, 3, 4].map((j) => <rect key={j} x={(x as number) + 18 + j * 26} y={(y as number) + 40 + (j % 2) * 20} width="20" height={66 - (j % 2) * 20} fill={P.brand} opacity={0.5 + j * 0.1} />)}
          {k === "env" && <polygon points={`${(x as number) + 50},${(y as number) + 60} ${(x as number) + 80},${(y as number) + 44} ${(x as number) + 110},${(y as number) + 60} ${(x as number) + 80},${(y as number) + 76}`} fill={P.light} />}
          {k === "env" && <polygon points={`${(x as number) + 50},${(y as number) + 60} ${(x as number) + 80},${(y as number) + 76} ${(x as number) + 80},${(y as number) + 100} ${(x as number) + 50},${(y as number) + 84}`} fill={P.brand} />}
          <rect x={(x as number) + 10} y={(y as number) + 116} width="100" height="7" rx="3" fill={P.gray} opacity="0.6" />
          <rect x={(x as number) + 10} y={(y as number) + 130} width="70" height="7" rx="3" fill={P.gray} opacity="0.3" />
          <text x={(x as number) + 146} y={(y as number) + 140} textAnchor="end" fontFamily="system-ui" fontSize="12" fontWeight="700" fill={P.light}>
            {`0${i + 1}`}
          </text>
        </g>
      ))}
    </Frame>
  ),

  creative: (P) => (
    <Frame P={P} id="cre" glow="50% 50%">
      <defs>
        <linearGradient id="cre-r1" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor={P.brand} stopOpacity="0" />
          <stop offset="0.5" stopColor={P.vivid} />
          <stop offset="1" stopColor={P.light} stopOpacity="0" />
        </linearGradient>
        <radialGradient id="cre-orb" cx="38%" cy="32%" r="65%">
          <stop offset="0" stopColor={P.white} />
          <stop offset="0.3" stopColor={P.light} />
          <stop offset="0.75" stopColor={P.brand} />
          <stop offset="1" stopColor={P.deep} />
        </radialGradient>
      </defs>
      <Stars P={P} seed={2} n={36} h={400} />
      {[0, 1, 2, 3, 4].map((i) => (
        <path key={i} d={`M-20 ${150 + i * 26} C 100 ${60 + i * 30}, 260 ${330 - i * 20}, 420 ${200 + i * 12}`}
          stroke="url(#cre-r1)" strokeWidth={14 - i * 2} fill="none" opacity={0.75 - i * 0.12} strokeLinecap="round" />
      ))}
      <circle cx="200" cy="200" r="100" fill={P.vivid} opacity="0.12" />
      <circle cx="200" cy="200" r="62" fill="url(#cre-orb)" />
      <ellipse cx="200" cy="200" rx="108" ry="22" fill="none" stroke={P.light} strokeOpacity="0.6" strokeWidth="2" transform="rotate(-18 200 200)" />
      <circle cx="300" cy="168" r="6" fill={P.light} />
      <circle cx="98" cy="232" r="4" fill={P.white} />
    </Frame>
  ),

  editor: (P) => (
    <Frame P={P} id="edi" glow="50% 30%">
      <rect x="20" y="24" width="360" height="352" rx="18" fill={P.black} stroke={P.brand} strokeOpacity="0.5" />
      <g fill={P.gray} opacity="0.5">
        <circle cx="40" cy="44" r="5" /><circle cx="56" cy="44" r="5" /><circle cx="72" cy="44" r="5" />
      </g>
      {/* prévias verticais */}
      {[46, 160, 274].map((x, i) => (
        <g key={x}>
          <rect x={x} y="66" width="80" height="142" rx="10" fill={i === 1 ? P.brand : P.deep} stroke={i === 1 ? P.light : "none"} strokeWidth="2" />
          <circle cx={x + 40} cy="122" r="18" fill={i === 1 ? P.light : P.brand} />
          <path d={`M${x + 18} 166 Q${x + 40} 140 ${x + 62} 166`} fill={i === 1 ? P.light : P.brand} />
          <rect x={x + 10} y="180" width="60" height="14" rx="4" fill={P.black} opacity="0.7" />
          <text x={x + 40} y="190" textAnchor="middle" fontFamily="system-ui" fontSize="8" fontWeight="800" fill={P.white}>
            {["MOMENTO 1", "MOMENTO 2", "MOMENTO 3"][i]}
          </text>
        </g>
      ))}
      {/* timeline */}
      <rect x="40" y="232" width="320" height="120" rx="12" fill={P.black2} />
      {[0, 1, 2].map((r) => (
        <g key={r}>
          <rect x="52" y={248 + r * 32} width="296" height="22" rx="6" fill={P.deep} />
          {[
            [56, 70], [134, 54], [196, 90], [294, 50],
          ].map(([x, w], j) => (
            <rect key={j} x={x + r * 6} y={250 + r * 32} width={w - 8} height="18" rx="5"
              fill={r === 0 ? P.vivid : r === 1 ? P.brand : P.light} opacity={j === 2 ? 1 : 0.55} />
          ))}
        </g>
      ))}
      <rect x="230" y="238" width="3" height="110" fill={P.white} />
      <polygon points="224,236 239,236 231.5,246" fill={P.white} />
    </Frame>
  ),

  creature: (P) => (
    <Frame P={P} id="crea" glow="50% 60%">
      <defs>
        <radialGradient id="crea-body" cx="40%" cy="30%" r="75%">
          <stop offset="0" stopColor={P.light} />
          <stop offset="0.5" stopColor={P.brand} />
          <stop offset="1" stopColor={P.deep} />
        </radialGradient>
      </defs>
      <Stars P={P} seed={9} n={20} h={200} />
      {/* árvore mágica */}
      <path d="M40 400 Q60 250 30 160" stroke={P.black} strokeWidth="26" fill="none" />
      <circle cx="40" cy="140" r="60" fill={P.mid} />
      <circle cx="360" cy="120" r="70" fill={P.mid} />
      <g fill={P.light}>
        {[[60, 120], [20, 160], [340, 90], [380, 140], [330, 160]].map(([x, y]) => <circle key={`${x}${y}`} cx={x} cy={y} r="4" opacity="0.8" />)}
      </g>
      <ellipse cx="200" cy="350" rx="140" ry="22" fill={P.black} />
      <path d="M120 330 Q110 230 200 220 Q290 230 280 330 Q200 360 120 330Z" fill="url(#crea-body)" />
      <path d="M140 232 L120 170 L172 222Z" fill={P.brand} />
      <path d="M260 232 L280 170 L228 222Z" fill={P.brand} />
      <ellipse cx="172" cy="268" rx="16" ry="20" fill={P.white} />
      <ellipse cx="228" cy="268" rx="16" ry="20" fill={P.white} />
      <circle cx="175" cy="272" r="9" fill={P.black} />
      <circle cx="231" cy="272" r="9" fill={P.black} />
      <circle cx="178" cy="267" r="3" fill={P.white} />
      <circle cx="234" cy="267" r="3" fill={P.white} />
      <path d="M190 300 Q200 308 210 300" stroke={P.black} strokeWidth="4" fill="none" strokeLinecap="round" />
      <g fill={P.light} opacity="0.85">
        <circle cx="110" cy="210" r="3" /><circle cx="300" cy="200" r="2.5" /><circle cx="260" cy="170" r="2" /><circle cx="150" cy="180" r="2" />
      </g>
    </Frame>
  ),
};

export function Art({ variant, className, label }: { variant: ArtVariant; className?: string; label?: string }) {
  return (
    <svg
      viewBox="0 0 400 400"
      preserveAspectRatio="xMidYMid slice"
      className={cn("h-full w-full", className)}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      {scenes[variant](TONES[variant])}
    </svg>
  );
}
