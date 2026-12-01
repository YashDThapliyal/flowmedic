// A small Verilog highlighter for one-line contexts (diff rows): keywords, numbers, comments.
import type { ReactNode } from "react";

const KW = new Set(("always always_ff always_comb assign begin case casez casex default else end endcase endfunction endgenerate endmodule " +
  "for function generate if initial input inout integer localparam module negedge output parameter posedge reg signed wire logic").split(" "));
const TOKEN = /(\/\/.*$)|(\d+'[sS]?[bBhHdDoO][0-9a-fA-F_xXzZ?]+|\b\d+\b)|([A-Za-z_$][\w$]*)/g;

export function highlightVerilog(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  TOKEN.lastIndex = 0;
  while ((m = TOKEN.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1]) out.push(<span key={m.index} style={{ color: "var(--fm-com)" }}>{m[1]}</span>);
    else if (m[2]) out.push(<span key={m.index} style={{ color: "var(--fm-num)" }}>{m[2]}</span>);
    else if (KW.has(m[3])) out.push(<span key={m.index} style={{ color: "var(--fm-kw)" }}>{m[3]}</span>);
    else out.push(m[3]);
    last = TOKEN.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}
