import { useEffect, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import toast, { Toaster } from "react-hot-toast";
import { chat } from "./api";

/* ---------- helpers ---------- */
function extractTables(resp) {
  if (Array.isArray(resp?.tables) && resp.tables.length) return resp.tables;
  if (Array.isArray(resp?.expected_tables) && resp.expected_tables.length)
    return resp.expected_tables;
  const sql = resp?.sql_executed || "";
  const matches = [...sql.matchAll(/\b(?:from|join)\s+([A-Za-z0-9_]+\.[A-Za-z0-9_]+)/gi)].map(
    (m) => m[1]
  );
  return [...new Set(matches)];
}

// pull next-actions if backend sends them; otherwise keep a good default
function extractNextActions(resp, fallback) {
  if (Array.isArray(resp?.next_actions) && resp.next_actions.length) {
    return resp.next_actions.slice(0, 6);
  }
  return fallback;
}

function Spinner({ className = "size-4" }) {
  return (
    <svg className={`animate-spin ${className}`} viewBox="0 0 24 24" aria-hidden="true">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-90" fill="currentColor" d="M4 12a8 8 0 018-8v4A4 4 0 008 12H4z" />
    </svg>
  );
}

export default function App() {
  const [prompt, setPrompt] = useState("List the first 5 consumers with their ID and type.");
  const [loading, setLoading] = useState(false);
  const [answer, setAnswer] = useState("");
  const [tables, setTables] = useState([]);
  const [error, setError] = useState("");

  // ✅ Next Best Action – dynamic
  const [nextActions, setNextActions] = useState([]);
  const defaultNextActions = [
    "Export results as CSV",
    "Open consumer in CRM",
    "Create follow-up query",
  ];

  const trimmed = useMemo(() => prompt.trim(), [prompt]);

  useEffect(() => {
    document.title = "RAG — Smart Meter (New UI)";
    // eslint-disable-next-line no-console
    console.log("UI THEME v2 mounted");
  }, []);

  async function onSubmit(e) {
    e?.preventDefault();
    if (!trimmed || loading) return;

    setLoading(true);
    setAnswer("");
    setTables([]);
    setNextActions([]);
    setError("");

    try {
      const resp = await chat(trimmed);
      setAnswer(resp?.answer ?? "No answer returned.");
      setTables(extractTables(resp));
      setNextActions(extractNextActions(resp, defaultNextActions));
    } catch (err) {
      const msg = err?.message || "Request failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  }

  const copy = async () => {
    try {
      if (!answer) return;
      await navigator.clipboard.writeText(answer);
      toast.success("Copied");
    } catch {
      toast.error("Copy failed");
    }
  };

  return (
    <main className="min-h-dvh relative">
      <Toaster position="top-right" />

      {/* big background blobs */}
      <div aria-hidden className="pointer-events-none fixed inset-0 -z-10">
        <div className="absolute -top-24 -left-24 h-[44rem] w-[44rem] rounded-full bg-gradient-to-br from-emerald-500/25 via-sky-500/10 to-fuchsia-500/25 blur-3xl" />
        <div className="absolute bottom-[-10rem] right-[-8rem] h-[38rem] w-[38rem] rounded-full bg-gradient-to-tl from-fuchsia-500/25 via-sky-500/10 to-emerald-500/25 blur-3xl" />
      </div>

      {/* Header */}
      <header className="border-b border-white/10 bg-gradient-to-r from-cyan-700 via-sky-700 to-fuchsia-700">
        <div className="max-w-6xl mx-auto px-4 py-10 flex items-end justify-between">
          <div>
            <h1 className="text-4xl md:text-6xl font-extrabold tracking-tight text-white">
              RAG Smart Meter <span className="text-brand-200">Support</span>
            </h1>
            <p className="text-white/80 mt-2">
              Ask a question. Get a concise answer with data and expected tables.
            </p>
          </div>
        </div>
      </header>

      <section className="max-w-6xl mx-auto px-4 py-8 grid gap-6 md:grid-cols-[430px_1fr]">
        {/* Prompt Card */}
        <div className="rounded-2xl border border-white/10 bg-white/[0.06] backdrop-blur-xl p-4 md:sticky md:top-6 h-fit shadow-xl ring-1 ring-white/10">
          <h2 id="prompt-label" className="font-semibold mb-3 text-white">
            Prompt
          </h2>
          <form onSubmit={onSubmit} className="grid gap-3">
            <textarea
              aria-labelledby="prompt-label"
              id="prompt"
              rows={5}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  onSubmit(e);
                }
              }}
              className="w-full rounded-xl bg-neutral-900/80 border border-white/10 p-3 text-white placeholder-white/40 focus:outline-none focus:ring-2 focus:ring-cyan-400"
              placeholder="Ask about consumers, payments, or usage…"
            />
            <div className="flex items-center gap-2">
              <button
                type="submit"
                disabled={loading || !trimmed}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald-500 to-sky-500 hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed px-4 py-2 font-semibold text-white transition focus:outline-none focus:ring-2 focus:ring-emerald-300"
              >
                {loading && <Spinner className="size-4" />}
                {loading ? "Running…" : "Send"}
              </button>
              <span className="text-xs text-white/70">
                Tip: keep prompts specific, e.g. “Show the last 10 payments over 1000 in the past 30
                days”.
              </span>
            </div>
          </form>
        </div>

        {/* Right column */}
        <div className="grid gap-6">
          {/* Direct Answer */}
          <div className="rounded-2xl border border-white/10 bg-white/[0.06] backdrop-blur-xl p-4 shadow-xl ring-1 ring-white/10">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-white">Direct Answer</h3>
              <button
                onClick={copy}
                disabled={!answer}
                className="text-sm px-3 py-1 rounded-lg border border-white/15 text-white hover:bg-white/10 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-sky-400"
              >
                Copy
              </button>
            </div>

            {error && (
              <div
                role="alert"
                className="mt-3 rounded-xl border border-red-400/30 bg-red-500/15 px-3 py-2 text-red-200"
              >
                {error}
              </div>
            )}

            <section
              aria-live="polite"
              aria-busy={loading ? "true" : "false"}
              className="mt-3"
            >
              {loading ? (
                <div className="h-28 animate-pulse rounded-xl bg-white/10" />
              ) : answer ? (
                <div className="prose prose-invert max-w-none">
                  <ReactMarkdown>{answer}</ReactMarkdown>
                </div>
              ) : (
                <p className="text-white/70">No answer yet. Submit a prompt.</p>
              )}
            </section>
          </div>

          {/* Expected Tables */}
          <div className="rounded-2xl border border-white/10 bg-white/[0.06] backdrop-blur-xl p-4 shadow-xl ring-1 ring-white/10">
            <h3 className="font-semibold mb-2 text-white">Expected Tables</h3>
            {loading ? (
              <div className="h-10 animate-pulse rounded-xl bg-white/10" />
            ) : tables.length ? (
              <ul className="flex flex-wrap gap-2">
                {tables.map((t) => (
                  <li
                    key={t}
                    className="px-3 py-1 rounded-full bg-emerald-500/15 text-emerald-200 border border-emerald-400/30 text-sm"
                  >
                    {t}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-white/70">None detected.</p>
            )}
          </div>

          {/* Next Best Action — dynamic */}
          <div className="rounded-2xl border border-white/10 bg-white/[0.06] backdrop-blur-xl p-4 shadow-xl ring-1 ring-white/10">
            <h3 className="font-semibold mb-2 text-white">Next Best Action</h3>
            {loading ? (
              <div className="h-16 animate-pulse rounded-xl bg-white/10" />
            ) : nextActions.length ? (
              <ul className="list-disc pl-5 space-y-1 text-white/90">
                {nextActions.map((item, i) => (
                  <li key={`${item}-${i}`}>{item}</li>
                ))}
              </ul>
            ) : (
              <p className="text-white/70">None suggested.</p>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
