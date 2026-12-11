import { useEffect, useState } from "react";

type Health = {
  status: string;
  service: string;
  version: string;
  environment: string;
  contact_email: string;
};

const navigation = [
  { label: "Overview", icon: "◫", group: "Workspace" },
  { label: "Trend intelligence", icon: "⌁", group: "Workspace" },
  { label: "Content studio", icon: "✳", group: "Workspace" },
  { label: "Publishing calendar", icon: "▦", group: "Workspace" },
  { label: "Agent monitor", icon: "◎", group: "Workspace" },
  { label: "Analytics", icon: "▥", group: "Workspace" },
  { label: "Connections", icon: "⤳", group: "Manage" },
  { label: "Settings", icon: "⚙", group: "Manage" },
];

const comingSoon: Record<string, string> = {
  "Trend intelligence": "Connect an approved trend source to see sourced opportunities here.",
  "Content studio": "Script planning and original video production are not implemented yet.",
  "Publishing calendar": "Your calendar will appear after a publishing workflow is configured.",
  "Agent monitor": "Agent orchestration is not running yet. No background work is being simulated.",
  Analytics: "Connect a social account to see metrics. Unavailable data will never be shown as zero.",
  Connections: "Official Facebook and YouTube authorization flows are not implemented yet.",
  Settings: "Account, brand, and permission settings will be available in a later milestone.",
};

function BrandMark({ small = false }: { small?: boolean }) {
  return (
    <svg
      className={small ? "brand-mark brand-mark-small" : "brand-mark"}
      viewBox="0 0 48 48"
      fill="none"
      aria-hidden="true"
    >
      <path d="m8 31 10-11 8 7 14-16" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M8 31v8m10-19-3-7m11 14 7 7m14-25V5" stroke="currentColor" strokeOpacity=".5" strokeWidth="1.7" strokeLinecap="round" />
      <circle cx="8" cy="31" r="3.2" fill="#51E1C1" />
      <circle cx="18" cy="20" r="3.2" fill="#80CEFF" />
      <circle cx="26" cy="27" r="3.2" fill="#51E1C1" />
      <circle cx="40" cy="11" r="3.2" fill="#80CEFF" />
    </svg>
  );
}

function App() {
  const [active, setActive] = useState("Overview");
  const [health, setHealth] = useState<Health | null>(null);
  const [apiError, setApiError] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const apiBase = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

    fetch(`${apiBase}/api/v1/health`, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`API responded with ${response.status}`);
        return response.json() as Promise<Health>;
      })
      .then((data) => {
        setHealth(data);
        setApiError(false);
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setApiError(true);
      });

    return () => controller.abort();
  }, [refresh]);

  const groups = [...new Set(navigation.map((item) => item.group))];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand-lockup" href="#" onClick={(event) => { event.preventDefault(); setActive("Overview"); }}>
          <span className="brand-icon"><BrandMark /></span>
          <span className="brand-name">TRENDORA<span>AI</span></span>
        </a>
        <div className="workspace-switcher">
          <div className="workspace-avatar">T</div>
          <div className="workspace-copy"><strong>My workspace</strong><span>Free workspace</span></div>
        </div>
        <nav className="main-nav" aria-label="Main navigation">
          {groups.map((group) => (
            <div className="nav-group" key={group}>
              <p className="nav-heading">{group}</p>
              {navigation.filter((item) => item.group === group).map((item) => (
                <button
                  type="button"
                  key={item.label}
                  className={`nav-item ${active === item.label ? "active" : ""}`}
                  onClick={() => setActive(item.label)}
                  aria-current={active === item.label ? "page" : undefined}
                >
                  <span className="nav-icon">{item.icon}</span>
                  <span>{item.label}</span>
                  {item.label === "Agent monitor" && <span className="nav-count">0</span>}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="help-card">
            <span className="help-icon">✦</span>
            <div><strong>Built for thoughtful growth</strong><p>Discover. Create. Learn.</p></div>
          </div>
          <button type="button" className="profile-button" onClick={() => setActive("Settings")}>
            <span className="profile-avatar">KB</span>
            <span className="profile-copy"><strong>Khemraj Bhattarai</strong><span>Workspace owner</span></span>
          </button>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>{active}</strong></div>
          <div className="topbar-actions">
            <span className={`api-indicator ${apiError ? "offline" : health ? "online" : ""}`}>
              <i />{apiError ? "API unavailable" : health ? "API connected" : "Connecting"}
            </span>
            <button type="button" className="icon-button" aria-label="Refresh API status" onClick={() => { setHealth(null); setRefresh((value) => value + 1); }}>↻</button>
            <span className="top-avatar">KB</span>
          </div>
        </header>

        <div className="page-wrap">
          {active === "Overview" ? (
            <>
              <section className="welcome-row">
                <div>
                  <p className="eyebrow"><span className="eyebrow-line" /> YOUR VISION. OUR INTELLIGENCE.</p>
                  <h1>Good to see you, Khemraj <span className="wave">✦</span></h1>
                  <p className="welcome-subtitle">Your content command center is ready when you are.</p>
                </div>
                <div className="date-chip"><span className="calendar-glyph">▦</span> Your workspace</div>
              </section>

              <section className="onboarding-banner">
                <div className="banner-art" aria-hidden="true"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><BrandMark /></div>
                <div className="banner-copy">
                  <span className="banner-kicker">A NEW WAY TO GROW</span>
                  <h2>Discover. Analyze. Create. Publish. Learn. Grow.</h2>
                  <p>Build a smarter content workflow, one intentional step at a time.</p>
                </div>
                <button type="button" className="banner-button" onClick={() => setActive("Connections")}>Explore connections <span>→</span></button>
              </section>

              <section className="metrics-grid" aria-label="Workspace status">
                {[
                  { label: "Published videos", value: "—", note: "No publishing history yet", icon: "↗", color: "mint" },
                  { label: "Trend opportunities", value: "—", note: "No trend source connected", icon: "⌁", color: "blue" },
                  { label: "Active agents", value: "0", note: "Orchestration not configured", icon: "◎", color: "violet" },
                  { label: "Connected channels", value: "0", note: "Connect an authorized account", icon: "⤳", color: "amber" },
                ].map((metric) => (
                  <article className="metric-card" key={metric.label}>
                    <div className="metric-top"><span>{metric.label}</span><span className={`metric-icon ${metric.color}`}>{metric.icon}</span></div>
                    <strong className="metric-value">{metric.value}</strong>
                    <span className="metric-note">{metric.note}</span>
                  </article>
                ))}
              </section>

              <section className="lower-grid">
                <article className="panel activity-panel">
                  <div className="panel-heading">
                    <div><h2>Workspace activity</h2><p>Your platform at a glance</p></div>
                    <span className="muted-pill">Live status</span>
                  </div>
                  <div className="empty-activity">
                    <div className="empty-illustration"><span>⌁</span><i /><b /></div>
                    <h3>Your next big idea starts here</h3>
                    <p>Connect an account or trend source to start building an informed content strategy.</p>
                    <button type="button" className="text-button" onClick={() => setActive("Connections")}>Set up a connection <span>→</span></button>
                  </div>
                </article>
                <article className="panel system-panel">
                  <div className="panel-heading"><div><h2>System status</h2><p>Service availability</p></div><span className={`status-tag ${apiError ? "status-error" : !health ? "status-pending" : ""}`}><i />{apiError ? "Degraded" : health ? "Operational" : "Checking"}</span></div>
                  <div className="system-row"><span><i className={`status-dot ${apiError ? "dot-error" : ""}`} />Application API</span><strong>{apiError ? "Unavailable" : health ? "Connected" : "Checking…"}</strong></div>
                  <div className="system-row"><span><i className="status-dot dot-muted" />Social platforms</span><strong>Not connected</strong></div>
                  <div className="system-row"><span><i className="status-dot dot-muted" />AI providers</span><strong>Not configured</strong></div>
                  <div className="system-footnote">
                    {health ? `v${health.version} · ${health.environment}` : apiError ? "Check that the API is running, then refresh." : "Checking API connection…"}
                  </div>
                  <button type="button" className="panel-link" onClick={() => setRefresh((value) => value + 1)}>Refresh status <span>↻</span></button>
                </article>
              </section>
              <footer className="page-footer"><span>© 2026 TRENDORA AI</span><span>{health?.contact_email ?? "Your Vision. Our Intelligence."}</span></footer>
            </>
          ) : (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> WORKSPACE</p>
              <h1>{active}</h1>
              <div className="panel placeholder-panel">
                <div className="placeholder-symbol">{navigation.find((item) => item.label === active)?.icon ?? "✦"}</div>
                <span className="coming-label">NOT AVAILABLE YET</span>
                <h2>This part of TRENDORA AI is still being built.</h2>
                <p>{comingSoon[active] ?? "This feature will be available in a future milestone."}</p>
                <button type="button" className="text-button" onClick={() => setActive("Overview")}>Back to overview <span>→</span></button>
              </div>
            </section>
          )}
        </div>
      </main>
    </div>
  );
}

export default App;
