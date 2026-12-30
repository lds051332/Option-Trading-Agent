import { useEffect, useState } from "react";
import { fetchDemos, type DemoSummary } from "./api";
import { useI18n } from "./locale";
import { Link } from "./router";
import { Icon } from "./Workspace";

function Illustration({ scenario }: { scenario: string }) {
  const event = scenario === "hard-gate",
    search = scenario === "invented-contract";
  return (
    <svg
      aria-hidden
      viewBox="0 0 108 92"
      className="case-art"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <ellipse cx="56" cy="78" rx="38" ry="5" stroke="none" fill="currentColor" opacity={0.11} />
      <path d="M16 26v8m-4-4h8M88 11v8m-4-4h8M97 55v4m-2-2h4" />
      {event ? (
        <g transform="rotate(-10 53 43)">
          <rect x="28" y="20" width="58" height="53" rx="9" fill="currentColor" opacity=".3" />
          <rect x="23" y="16" width="58" height="53" rx="8" fill="var(--art-paper)" />
          <path d="M23 32V24Q23 16 31 16H73Q81 16 81 24V32Z" fill="currentColor" />
          <path d="M37 11v11m29-11v11" strokeWidth="4" />
          {[34, 46, 58, 70].map((x) => (
            <path key={x} d={`M${x} 43h2m-2 10h2`} strokeWidth="5" opacity=".45" />
          ))}
          <circle cx="73" cy="62" r="15" fill="currentColor" />
          <path d="M73 54v9m0 6v.2" stroke="white" strokeWidth="3" />
        </g>
      ) : search ? (
        <g>
          <rect
            x="27"
            y="20"
            width="48"
            height="57"
            rx="6"
            fill="currentColor"
            opacity=".23"
            transform="rotate(-10 50 42)"
          />
          <g transform="rotate(7 50 42)">
            <rect x="26" y="12" width="47" height="58" rx="6" fill="var(--art-paper)" />
            <path d="M36 25h26m-26 9h18m-18 9h13m-13 9h8" strokeWidth="3" />
          </g>
          <circle cx="66" cy="49" r="17" fill="var(--art-paper)" strokeWidth="4" />
          <path d="M79 62l12 12" strokeWidth="8" />
          <path d="M56 49l6-4 4 7 8-8" strokeWidth="3" />
        </g>
      ) : (
        <g>
          <path
            d="M57 12q15 10 31 11v19q-1 24-31 36Q28 65 28 42V23q17-2 29-11Z"
            fill="currentColor"
            opacity=".24"
          />
          <path d="M51 7q15 10 31 11v19q-1 24-31 36Q22 60 22 37V18q17-2 29-11Z" fill="var(--art-paper)" />
          <path
            d="M51 15q10 7 23 9v13q-1 19-23 28Q30 55 30 37V24q10-2 21-9Z"
            fill="currentColor"
            opacity=".18"
          />
          <path d="M37 39l10 10 18-20" strokeWidth="5" />
        </g>
      )}
    </svg>
  );
}

export function CaseLibrary({ full = false }: { full?: boolean }) {
  const { lang, t } = useI18n();
  const zh = lang === "zh";
  const [cases, setCases] = useState<DemoSummary[]>([]);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let alive = true;
    fetchDemos()
      .then((data) => {
        if (alive) setCases(data);
      })
      .catch(() => {
        if (alive) setError(true);
      });
    return () => {
      alive = false;
    };
  }, [lang, retry]);
  const titles: Record<string, string> = zh
    ? {
        "hard-gate": "财报窗口拦截",
        "invented-contract": "合约真实性核查",
        "reduce-risk": "市场风险降档",
      }
    : {
        "hard-gate": "Earnings conflict",
        "invented-contract": "Invalid strike",
        "reduce-risk": "Reducing exposure",
      };
  const copy: Record<string, string> = zh
    ? {
        "hard-gate": "到期前有财报，为什么跳过？",
        "invented-contract": "如何识别不存在的行权价？",
        "reduce-risk": "行情转弱，如何降低风险？",
      }
    : {
        "hard-gate": "See how earnings can block a trade.",
        "invented-contract": "Check a strike against the chain.",
        "reduce-risk": "See when the rules favor a lower delta.",
      };
  return (
    <section className={full ? "library full" : "library"}>
      {!full && (
        <div className="library-bar">
          <h2>{zh ? "风控案例回放" : "Risk replays"}</h2>
          <Link to="/replay">
            {zh ? "查看全部" : "All replays"} <Icon name="right" size={14} />
          </Link>
        </div>
      )}
      {error ? (
        <button
          className="muted-btn"
          onClick={() => {
            setError(false);
            setRetry((r) => r + 1);
          }}
        >
          {t("replay.loadFailed")} · {t("common.retry")}
        </button>
      ) : cases.length === 0 ? (
        <p role="status">{t("replay.loading")}</p>
      ) : null}
      <div className="case-grid">
        {cases.map((c) => (
          <Link key={c.id} to={"/replay/" + c.id} className={"case-item " + c.id}>
            <Illustration scenario={c.id} />
            <div>
              <h3>{titles[c.id] ?? c.title}</h3>
              <p>{full ? c.summary : (copy[c.id] ?? c.summary)}</p>
              <span>
                <Icon name="play" size={15} />
                {zh ? "播放案例" : "Play replay"}
              </span>
            </div>
          </Link>
        ))}
      </div>
    </section>
  );
}
