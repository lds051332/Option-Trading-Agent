import type { ReactNode } from "react";
import { Link } from "./router";
import { AdSlot } from "./Ads";
import { INFO_PAGES, type InfoPageId } from "./infoContent";
import { useI18n } from "./locale";

const LINK_RE = /\[([^\]]+)\]\(([^)\s]+)\)/g;

function richText(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(LINK_RE)) {
    const [whole, label, href] = match;
    const at = match.index ?? 0;
    if (at > last) out.push(text.slice(last, at));
    out.push(
      href.startsWith("/") ? (
        <Link key={at} to={href} className="info-link">
          {label}
        </Link>
      ) : (
        <a
          key={at}
          href={href}
          className="info-link"
          {...(href.startsWith("http") ? { target: "_blank", rel: "noopener noreferrer" } : {})}
        >
          {label}
        </a>
      ),
    );
    last = at + whole.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function InfoPage({ page }: { page: InfoPageId }) {
  const { lang } = useI18n();
  const doc = INFO_PAGES[page][lang];
  return (
    <div className="article-wrap">
      <div className="page-heading">
        <h1>{doc.title}</h1>
      </div>
      <article className="info-doc">
        {doc.updated ? <p className="info-updated">{doc.updated}</p> : null}
        <p className="info-lead">{richText(doc.lead)}</p>
        {doc.sections.map((section) => (
          <section key={section.heading} className="info-section">
            <h2>{section.heading}</h2>
            {section.body.map((paragraph) => (
              <p key={paragraph}>{richText(paragraph)}</p>
            ))}
          </section>
        ))}
      </article>
      {page === "about" ? <AdSlot className="mt-10" /> : null}
    </div>
  );
}
