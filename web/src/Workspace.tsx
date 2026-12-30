import { useEffect, useRef, useState, type ReactNode } from "react";
import { LangSwitch, useI18n } from "./locale";
import { Link, useRouter } from "./router";

const paths = {
  upTrend: "M2 18l7-7 4 4L22 6M16 6h6v6",
  downTrend: "M2 6l7 7 4-4 9 9m-6 0h6v-6",
  range: "M3 5h18M3 19h18M3 14l4-5 5 6 5-6 4 5",
  swing: "M2 12h4l3-9 5 18 4-13 2 4h2",
  layers: "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  analyze: "M3 3v17h18M7 14l4-5 4 3 6-8M16 4h5v5",
  case: "M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M4 6h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2M2 11q10 5 20 0M12 12v3",
  replay: "M4 8V3M4 8h5M4 8a9 9 0 1 1-.7 6M10 9l5 3-5 3z",
  guide: "M12 6q-5-3-10-1v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
  heart: "M20 5a5.3 5.3 0 0 0-8 1 5.3 5.3 0 0 0-8-1C-2 11 7 17 12 21c5-4 14-10 8-16Z",
  mail: "M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M2 6l10 7L22 6",
  moon: "M20.7 14.4A9 9 0 0 1 9.6 3.3 9 9 0 1 0 20.7 14.4Z",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  right: "M9 5l7 7-7 7",
  back: "M15 5l-7 7 7 7",
  close: "M6 6l12 12M6 18 18 6",
  menu: "M3 6h18M3 12h18M3 18h18",
  settings:
    "M3 6h4m4 0h10M3 18h10m4 0h4M3 12h11m4 0h3 M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M17 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  reset: "M4 8V3M4 8h5M4 8a9 9 0 1 1-.7 6",
  edit: "M14 5l5 5M4 15 16 3a2 2 0 0 1 3 0l2 2a2 2 0 0 1 0 3L9 20l-6 1z",
  chart: "M2 14h20M5 21l9-15h7M8 3v1m0 4v1m0 9v1",
  shield: "M12 2L3.5 5v6q.5 7 8.5 11 8-4 8.5-11V5zM8 12l3 3 5-6",
  play: "M8 5v14l11-7z",
  plus: "M5 12h14M12 5v14",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 7.8v.3",
  put: "M2 19 13 6h9M2 13h2m5 0h2m4 0h2m4 0h1",
  call: "M2 19 16 6h6M2 5v15h20",
  stop: "M6 6h12v12H6z",
};
export function Icon({ name, size = 20 }: { name: keyof typeof paths; size?: number }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  );
}

export function BrandMark() {
  return (
    <svg viewBox="0 0 48 42" width="43" height="38" aria-hidden>
      <path fill="#518aff" d="M1 36 20 3l8 14-5 8-3-6-10 17z" />
      <path fill="#c2e7ff" d="M15 36 31 9l16 27H36l-5-10-6 10z" />
      <path fill="#366bff" d="M31 9l16 27H36l-5-10z" />
    </svg>
  );
}

export function Wordmark() {
  const { lang } = useI18n();
  return (
    <Link to="/" className="wordmark">
      <BrandMark />
      <span>
        {lang === "zh" ? "摩根大山" : "Morgan Dashan"}
        <small>OPTION DESK</small>
      </span>
    </Link>
  );
}

// Contours are drawn in the sidebar's own coordinate system, independent of market data.
function Ridge() {
  return (
    <svg className="ridge" viewBox="0 0 240 230" preserveAspectRatio="none" aria-hidden>
      {Array.from({ length: 46 }, (_, n) => {
        const t = n / 45;
        const line = Array.from({ length: 81 }, (_, i) => {
          const x = i * 3,
            peak = (p: number, w: number, h: number) => h * Math.exp(-(((x - p) / w) ** 2));
          const y =
            126 +
            t * 109 -
            peak(174 - 160 * t, 41 + t * 22, 84 - 16 * t) -
            peak(214 + 25 * t, 28, 26) -
            peak(31 + 205 * t, 48, 31 - 19 * t) +
            4 * Math.sin(x / 12 + 6 * t) +
            1.8 * Math.sin(x / 6 - t * 10);
          return (i ? "L" : "M") + x + " " + y.toFixed(1);
        }).join("");
        return (
          <path key={n} d={line} fill="none" stroke="#5086ff" strokeWidth=".85" opacity={0.6 - t * 0.56} />
        );
      })}
    </svg>
  );
}

export function Modal({
  title,
  close,
  children,
  variant = "",
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  variant?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const { lang } = useI18n();
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={`ui-modal ${variant}`}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div>
        <button
          className="tool modal-x"
          type="button"
          aria-label={lang === "zh" ? "关闭" : "Close"}
          onClick={close}
        >
          <Icon name="close" />
        </button>
        {children}
      </div>
    </dialog>
  );
}

function Clock() {
  const { lang } = useI18n();
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const timeZone = "America/New_York";
  return (
    <time className="et-clock" dateTime={now.toISOString()}>
      <Icon name="clock" size={16} />
      {lang === "zh" ? "美东时间" : "New York"}
      <b>{now.toLocaleTimeString("en-GB", { timeZone, hour12: false })}</b>
      <span>
        {now.toLocaleDateString(lang === "zh" ? "zh-CN" : "en-US", {
          timeZone,
          month: "short",
          day: "numeric",
          weekday: "short",
        })}
      </span>
    </time>
  );
}

export function Toolbar() {
  const { lang } = useI18n();
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === "dark");
  const themeLabel = dark
    ? lang === "zh"
      ? "浅色模式"
      : "Light mode"
    : lang === "zh"
      ? "深色模式"
      : "Dark mode";
  function toggleTheme() {
    const theme = dark ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    setDark(!dark);
    try {
      localStorage.setItem("option-desk:theme", theme);
    } catch {
      /* Session only. */
    }
  }
  return (
    <div className="toolbar">
      <Clock />
      <button type="button" className="tool" onClick={toggleTheme} title={themeLabel} aria-label={themeLabel}>
        <Icon name={dark ? "sun" : "moon"} size={18} />
      </button>
      <LangSwitch />
    </div>
  );
}

export function Navigation({
  onPay,
  onContact,
  general,
}: {
  general: boolean;
  onPay?(): void;
  onContact?(): void;
}) {
  const { path } = useRouter();
  const { lang, t } = useI18n();
  const zh = lang === "zh";
  const [more, setMore] = useState(false);
  const items = [
    ["/", "analyze", general ? (zh ? "轮式策略" : "Wheel") : zh ? "策略分析" : "Analyze"],
    ...(general ? [["/general", "layers", zh ? "通用策略" : "Strategies"] as const] : []),
    ["/positions", "case", zh ? "持仓管理" : "Positions"],
    ["/replay", "replay", zh ? "案例回放" : "Replays"],
  ] as const;
  const extra = (
    <>
      <Link to="/about" className={path === "/about" ? "active" : ""} onClick={() => setMore(false)}>
        <Icon name="guide" />
        {t("footer.about")}
      </Link>
      {onContact && (
        <button
          onClick={() => {
            setMore(false);
            onContact();
          }}
        >
          <Icon name="mail" />
          {zh ? "联系作者" : "Contact"}
        </button>
      )}
      {onPay && (
        <button
          onClick={() => {
            setMore(false);
            onPay();
          }}
        >
          <Icon name="heart" />
          {zh ? "支持项目" : "Support"}
        </button>
      )}
    </>
  );
  return (
    <>
      <aside className="rail">
        <Wordmark />
        <div className="rail-caption">{zh ? "工作台" : "WORKSPACE"}</div>
        <nav className={general ? "nav-list with-general" : "nav-list"} aria-label={zh ? "主导航" : "Main"}>
          {items.map(([to, name, label]) => {
            const selected = to === "/" ? ["/", "/put", "/call"].includes(path) : path.startsWith(to);
            return (
              <Link key={to} to={to} className={selected ? "active" : ""}>
                <Icon name={name} />
                {label}
              </Link>
            );
          })}
          <button className="phone-more" onClick={() => setMore(true)}>
            <Icon name="menu" />
            {zh ? "更多" : "More"}
          </button>
        </nav>
        <Ridge />
        <div className="rail-tail nav-list">{extra}</div>
      </aside>
      {more && (
        <Modal title={zh ? "更多" : "More"} close={() => setMore(false)}>
          <div className="nav-list phone-menu">
            {extra}
            <Link to="/privacy" onClick={() => setMore(false)}>
              <Icon name="shield" />
              {t("footer.privacy")}
            </Link>
          </div>
        </Modal>
      )}
    </>
  );
}
