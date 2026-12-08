import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  Database,
  RefreshCw,
  Table2,
  Sparkles,
  AlertCircle,
  CheckCircle2,
  BarChart3,
  History,
  TrendingUp,
} from "lucide-react";

import "./style.css";

//const API = "http://127.0.0.1:8000";
const API = "/ai-api";

async function getJson(path) {
  const response = await fetch(`${API}${path}`);
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(
      typeof detail === "string"
        ? detail
        : detail?.message ||
          JSON.stringify(detail) ||
          `HTTP ${response.status}`,
    );
  }
  return data;
}

export default function AiAssistant() {
  const [health, setHealth] = useState(null);
  const [db, setDb] = useState(null);
  const [lotteries, setLotteries] = useState([]);
  const [selected, setSelected] = useState("bc49");
  const [lastN, setLastN] = useState(100);
  const [draws, setDraws] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [temperature, setTemperature] = useState(null);
  const [distribution, setDistribution] = useState(null);
  const [relationships, setRelationships] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [chatMessages, setChatMessages] = useState([]);
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState("");

  async function loadBase() {
    const [h, d, c] = await Promise.all([
      getJson("/api/health"),
      getJson("/api/database/test"),
      getJson("/api/lotteries/catalog"),
    ]);
    setHealth(h);
    setDb(d);
    setLotteries(c.lotteries || []);
    if (c.lotteries?.length && !c.lotteries.some((x) => x.key === selected))
      setSelected(c.lotteries[0].key);
  }

  async function loadAnalysis(key = selected, n = lastN) {
    const [
      drawData,
      analyticsData,
      tempData,
      distributionData,
      relationshipData,
    ] = await Promise.all([
      getJson(`/api/lotteries/${key}/draws?limit=10`),
      getJson(`/api/lotteries/${key}/analytics?last_n=${n}`),
      getJson(`/api/lotteries/${key}/temperature?last_n=${n}`),
      getJson(`/api/lotteries/${key}/distribution?last_n=${n}`),
      getJson(`/api/lotteries/${key}/relationships?last_n=${n}&top_k=10`),
    ]);
    setDraws(drawData.draws || []);
    setAnalytics(analyticsData);
    setTemperature(tempData.analysis);
    setDistribution(distributionData.analysis);
    setRelationships(relationshipData.analysis);
  }

  async function refresh() {
    setBusy(true);
    setError("");
    try {
      await loadBase();
      await loadAnalysis();
    } catch (e) {
      setError(
        `${e.message}. Check the FastAPI terminal for the SQL Server error.`,
      );
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    refresh();
  }, []);
  useEffect(() => {
    if (!lotteries.length) return;
    let cancelled = false;
    setBusy(true);
    setError("");
    Promise.all([
      getJson(`/api/lotteries/${selected}/draws?limit=20`),
      getJson(`/api/lotteries/${selected}/analytics?last_n=${lastN}`),
      getJson(`/api/lotteries/${selected}/temperature?last_n=${lastN}`),
      getJson(`/api/lotteries/${selected}/distribution?last_n=${lastN}`),
      getJson(
        `/api/lotteries/${selected}/relationships?last_n=${lastN}&top_k=10`,
      ),
    ])
      .then(([d, a, t, dist, rel]) => {
        if (!cancelled) {
          setDraws(d.draws || []);
          setAnalytics(a);
          setTemperature(t.analysis);
          setDistribution(dist.analysis);
          setRelationships(rel.analysis);
        }
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selected, lastN, lotteries.length]);

  async function sendChat(event) {
    event?.preventDefault();
    const question = chatInput.trim();
    if (!question || chatBusy) return;
    const priorMessages = chatMessages
      .slice(-8)
      .map(({ role, content }) => ({ role, content }));
    setChatMessages((current) => [
      ...current,
      { role: "user", content: question },
    ]);
    setChatInput("");
    setChatError("");
    setChatBusy(true);
    try {
      const response = await fetch(`${API}/api/assistant/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: question,
          history: priorMessages,
          lottery_key: selected,
          last_n: lastN,
        }),
      });
      const data = await response.json();
      if (!response.ok) {
        const detail = data.detail;
        throw new Error(
          typeof detail === "string"
            ? detail
            : detail?.message ||
              JSON.stringify(detail) ||
              `HTTP ${response.status}`,
        );
      }
      setChatMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: data.answer,
          verification: data.verification || null,
        },
      ]);
    } catch (e) {
      setChatError(e.message || "The assistant request failed.");
    } finally {
      setChatBusy(false);
    }
  }

  const maxFrequency = useMemo(
    () => Math.max(1, ...(analytics?.frequency || []).map((x) => x.count)),
    [analytics],
  );
  const fmtDate = (value) =>
    value ? new Date(value).toLocaleDateString() : "—";

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <div className="logo">
            <Sparkles size={22} />
          </div>
          <div>
            <strong>LottoTry AI</strong>
            <span>Lottery intelligence workspace</span>
          </div>
        </div>
        <button className="refresh" onClick={refresh} disabled={busy}>
          <RefreshCw size={16} className={busy ? "spin" : ""} /> Refresh
        </button>
      </header>
      <main>
        <section className="welcome">
          <div>
            <div className="eyebrow">YOUR PERSONAL LOTTERY DATA ANALYST</div>
            <h1>Historical Lottery Analytics</h1>
            <p>
              Explore real draw history and descriptive statistics from your
              LottoTry SQL Server.
            </p>
          </div>
          <div className="welcome-icon">
            <Sparkles size={34} />
          </div>
        </section>
        {error && (
          <div className="alert">
            <AlertCircle size={18} />
            <span>{error}</span>
          </div>
        )}
        <section className="cards">
          <div className="card">
            <div className="card-head">
              <span>Backend API</span>
              <Activity size={19} />
            </div>
            <div className="status">
              {health ? (
                <>
                  <CheckCircle2 className="good" /> Online
                </>
              ) : (
                <>
                  <AlertCircle className="bad" /> Not connected
                </>
              )}
            </div>
            <small>FastAPI · localhost:8000</small>
          </div>
          <div className="card">
            <div className="card-head">
              <span>SQL Server</span>
              <Database size={19} />
            </div>
            <div className="status">
              {db?.connected ? (
                <>
                  <CheckCircle2 className="good" /> Connected
                </>
              ) : (
                <>
                  <AlertCircle className="bad" /> Not connected
                </>
              )}
            </div>
            <small>
              {db
                ? `${db.server} · ${db.database}`
                : "Waiting for database connection"}
            </small>
          </div>
          <div className="card">
            <div className="card-head">
              <span>Historical tables</span>
              <Table2 size={19} />
            </div>
            <div className="metric">{lotteries.length}</div>
            <small>Supported historical draw sources</small>
          </div>
        </section>

        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>Choose a lottery</h2>
              <p>Select a historical draw table to analyze.</p>
            </div>
            <span className="pill">SQL Server · Read only</span>
          </div>
          <div className="controls">
            <label>
              Lottery
              <select
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
              >
                {lotteries.map((x) => (
                  <option value={x.key} key={x.key}>
                    {x.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Analyze most recent draws
              <select
                value={lastN}
                onChange={(e) => setLastN(Number(e.target.value))}
              >
                <option value="10">10 draws</option>
                <option value="20">20 draws</option>
                <option value="50">50 draws</option>
                <option value="100">100 draws</option>
                <option value="250">250 draws</option>
                <option value="500">500 draws</option>
                <option value="1000">1,000 draws</option>
                <option value="5000">Up to 5,000 draws</option>
              </select>
            </label>
          </div>
        </section>

        <section className="cards">
          <div className="card">
            <div className="card-head">
              <span>Draws analyzed</span>
              <History size={19} />
            </div>
            <div className="metric">{analytics?.draws_analyzed ?? "—"}</div>
            <small>Requested window: latest {lastN}</small>
          </div>
          <div className="card">
            <div className="card-head">
              <span>Unique main numbers</span>
              <BarChart3 size={19} />
            </div>
            <div className="metric">
              {analytics?.unique_main_numbers_seen ?? "—"}
            </div>
            <small>Distinct values observed in selected draws</small>
          </div>
          <div className="card">
            <div className="card-head">
              <span>Consecutive-pair draw rate</span>
              <TrendingUp size={19} />
            </div>
            <div className="metric">
              {analytics?.consecutive_pair_draw_rate == null
                ? "—"
                : `${(analytics.consecutive_pair_draw_rate * 100).toFixed(1)}%`}
            </div>
            <small>Draws containing at least one consecutive pair</small>
          </div>
        </section>

        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>Main-number frequency</h2>
              <p>
                Counts in the selected recent draw window; bonus numbers are
                excluded.
              </p>
            </div>
            <span className="pill">
              {analytics?.main_number_observations ?? 0} observations
            </span>
          </div>
          {analytics?.frequency?.length ? (
            <div className="frequency-grid">
              {analytics.frequency.map((item) => (
                <div className="frequency-row" key={item.number}>
                  <strong>{item.number}</strong>
                  <div className="bar-track">
                    <div
                      className="bar-fill"
                      style={{ width: `${(item.count / maxFrequency) * 100}%` }}
                    />
                  </div>
                  <span>{item.count}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty">
              {busy
                ? "Analyzing historical draws…"
                : "No historical draw rows found."}
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>Recent historical draws</h2>
              <p>Latest 20 records from the selected lottery table.</p>
            </div>
            <span className="pill">{draws.length} rows</span>
          </div>
          {draws.length ? (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Draw #</th>
                    <th>Date</th>
                    <th>Main numbers</th>
                    <th>Bonus / extra</th>
                  </tr>
                </thead>
                <tbody>
                  {draws.map((d) => (
                    <tr key={`${d.draw_number}-${d.draw_date}`}>
                      <td>{d.draw_number}</td>
                      <td>{fmtDate(d.draw_date)}</td>
                      <td>
                        <div className="balls">
                          {d.numbers.map((n, i) => (
                            <span className="ball" key={`${n}-${i}`}>
                              {n}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td>{d.bonus_number ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty">No draws available for this lottery.</div>
          )}
        </section>

        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>Descriptive statistics</h2>
              <p>
                Additional summaries calculated from the same historical window.
              </p>
            </div>
          </div>
          <div className="stats-grid">
            <div className="stat-box">
              <span>Average odd numbers / draw</span>
              <strong>{analytics?.average_odd_numbers_per_draw ?? "—"}</strong>
            </div>
            <div className="stat-box">
              <span>Average low numbers / draw*</span>
              <strong>{analytics?.average_low_numbers_per_draw ?? "—"}</strong>
            </div>
            <div className="stat-box">
              <span>Draws with consecutive pair</span>
              <strong>
                {analytics?.draws_with_at_least_one_consecutive_pair ?? "—"}
              </strong>
            </div>
            <div className="stat-box">
              <span>Bonus values observed</span>
              <strong>{analytics?.bonus_frequency?.length ?? "—"}</strong>
            </div>
          </div>
          <p className="footnote">
            * “Low” is currently a descriptive per-draw midpoint split, not an
            official lottery low/high rule. Historical statistics do not predict
            future independent draws.
          </p>
        </section>
        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>Number temperature</h2>
              <p>
                Frequency-based labels across the full valid number range. Bonus
                numbers are excluded.
              </p>
            </div>
            <span className="pill">Independently verified</span>
          </div>
          {temperature ? (
            <>
              <div className="stats-grid">
                {["hot", "warm", "neutral", "cold"].map((kind) => (
                  <div className="stat-box" key={kind}>
                    <span>{kind.toUpperCase()} numbers</span>
                    <strong>
                      {temperature.temperature_counts?.[kind] ?? 0}
                    </strong>
                  </div>
                ))}
              </div>
              <div className="temperature-list">
                {temperature.numbers?.map((item) => (
                  <span
                    className={`temperature-chip ${item.temperature}`}
                    key={item.number}
                  >
                    {item.number} <b>{item.appearances}</b>
                  </span>
                ))}
              </div>
              <p className="footnote">
                Temperature compares each number with its expected appearances,
                adjusted for the number pool that applied on each draw date. Hot
                = standardized deviation of at least 1; warm = above expected
                but below 1; neutral = at/below expected with at least one
                appearance; cold = zero appearances. Descriptive only, not
                predictive.
              </p>
            </>
          ) : (
            <div className="empty">Loading temperature analysis…</div>
          )}
        </section>

        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>Number distribution</h2>
              <p>Odd/even, low/high, number bands and consecutive pairs.</p>
            </div>
            <span className="pill">Independently verified</span>
          </div>
          {distribution ? (
            <>
              <div className="stats-grid">
                {Object.entries(distribution.totals || {}).map(
                  ([label, value]) => (
                    <div className="stat-box" key={label}>
                      <span>{label.toUpperCase()} observations</span>
                      <strong>{value}</strong>
                    </div>
                  ),
                )}
              </div>
              <div className="distribution-grid">
                {distribution.number_band_counts?.map((b) => (
                  <div className="distribution-row" key={b.range}>
                    <span>{b.range}</span>
                    <div className="bar-track">
                      <div
                        className="bar-fill"
                        style={{
                          width: `${(b.count /
                            Math.max(
                              1,
                              ...distribution.number_band_counts.map(
                                (x) => x.count,
                              ),
                            )) *
                            100}%`,
                        }}
                      />
                    </div>
                    <b>{b.count}</b>
                  </div>
                ))}
              </div>
              <p className="footnote">
                Low/high uses each draw's applicable historical number-pool
                midpoint. Number bands are consecutive groups of 10. Draws with
                consecutive pairs: {distribution.draws_with_consecutive_pairs}{" "}
                of {distribution.draws_analyzed}.
              </p>
            </>
          ) : (
            <div className="empty">Loading distribution analysis…</div>
          )}
        </section>

        <section className="panel">
          <div className="panel-title">
            <div>
              <h2>Number relationships</h2>
              <p>
                Main-number pairs and triples appearing together in the same
                draw.
              </p>
            </div>
            <span className="pill">Independently verified</span>
          </div>
          {relationships ? (
            <div className="relationship-grid">
              <div>
                <h3>Most frequent pairs</h3>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Pair</th>
                        <th>Draws</th>
                        <th>Rate</th>
                      </tr>
                    </thead>
                    <tbody>
                      {relationships.top_pairs?.map((x) => (
                        <tr key={x.numbers.join("-")}>
                          <td>{x.numbers.join(" + ")}</td>
                          <td>{x.count}</td>
                          <td>{(x.draw_rate * 100).toFixed(1)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              <div>
                <h3>Most frequent triples</h3>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Triple</th>
                        <th>Draws</th>
                        <th>Rate</th>
                      </tr>
                    </thead>
                    <tbody>
                      {relationships.top_triples?.map((x) => (
                        <tr key={x.numbers.join("-")}>
                          <td>{x.numbers.join(" + ")}</td>
                          <td>{x.count}</td>
                          <td>{(x.draw_rate * 100).toFixed(1)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          ) : (
            <div className="empty">Loading number relationships…</div>
          )}
          <p className="footnote">
            Co-occurrence is a historical count only. A pair or triple appearing
            together more often does not make it more likely to appear in a
            future independent draw.
          </p>
        </section>

        <section className="panel ai-panel">
          <div className="panel-title">
            <div>
              <h2>
                <Sparkles
                  size={18}
                  style={{ verticalAlign: "-3px", marginRight: 7 }}
                />
                Ask LottoTry AI
              </h2>
              <p>
                Ask questions about the historical data in your SQL Server
                database.
              </p>
            </div>
            <span className="pill">DeepSeek · Verified analytics</span>
          </div>
          <div className="chat-context">
            Context:{" "}
            <strong>
              {lotteries.find((x) => x.key === selected)?.name || selected}
            </strong>{" "}
            · latest <strong>{Number(lastN).toLocaleString()}</strong> draws
          </div>
          <div className="chat-messages" aria-live="polite">
            {!chatMessages.length && (
              <div className="chat-empty">
                Try: “Analyze the most frequent main numbers in the selected
                draw window.”
              </div>
            )}
            {chatMessages.map((item, index) => (
              <div
                className={`chat-message ${item.role}`}
                key={`${item.role}-${index}`}
              >
                <span className="chat-role">
                  {item.role === "user" ? "YOU" : "LOTTOTRY AI"}
                </span>
                <div className="chat-bubble">{item.content}</div>
                {item.role === "assistant" && item.verification && (
                  <div className="chat-verification">
                    <CheckCircle2 size={14} /> {item.verification.status}:{" "}
                    {item.verification.message}
                  </div>
                )}
              </div>
            ))}
            {chatBusy && (
              <div className="chat-thinking">
                LottoTry AI is checking your historical data…
              </div>
            )}
          </div>
          {chatError && <div className="chat-error">{chatError}</div>}
          <form className="chat-form" onSubmit={sendChat}>
            <textarea
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder="Ask about historical frequencies, draw patterns, or compare lotteries…"
              rows={2}
              maxLength={4000}
            />
            <button type="submit" disabled={chatBusy || !chatInput.trim()}>
              {chatBusy ? "Thinking…" : "Ask AI"}
            </button>
          </form>
          <p className="footnote">
            The assistant retrieves read-only historical data through approved
            backend functions. Historical patterns do not predict future
            independent lottery draws. DeepSeek API usage may incur charges
            under your DeepSeek account.
          </p>
        </section>
        <footer>
          Phase 3.3 · Verified advanced historical analytics + AI assistant{" "}
          <span>Read-only database access</span>
        </footer>
      </main>
    </div>
  );
}
