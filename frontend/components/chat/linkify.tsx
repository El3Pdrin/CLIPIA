import * as React from "react";

const URL_RE = /(https?:\/\/[^\s<>"']+)/gi;

/** Converte URLs em links seguros, sem HTML bruto (React escapa todo o texto). */
export function Linkify({ text }: { text: string }) {
  const parts = text.split(URL_RE);
  return (
    <>
      {parts.map((p, i) =>
        i % 2 === 1 ? (
          <a key={i} href={p} target="_blank" rel="noopener noreferrer nofollow ugc" className="break-all text-brand-light underline-offset-2 hover:underline">
            {p}
          </a>
        ) : (
          <React.Fragment key={i}>{p}</React.Fragment>
        ),
      )}
    </>
  );
}
