import { useEffect, useState } from "react";

function getApiBase(): string {
  const stored = localStorage.getItem("trendora_api_base");
  const base = stored || (import.meta.env.VITE_API_BASE_URL as string | undefined) || "http://127.0.0.1:8000";
  return base.replace(/\/$/, "");
}

type Health = {
  status: string;
  service: string;
  version: string;
  environment: string;
  contact_email: string;
};

type User = {
  id: string;
  email: string;
  display_name: string;
  role: string;
};

type AutomationPolicy = {
  user_id: string;
  mode: "manual" | "assisted" | "autonomous";
  allowed_platforms: string[];
  allowed_topics: string[];
  restricted_topics: string[];
  daily_publish_limit: number;
  max_resource_units: number;
  emergency_stop: boolean;
};

type Trend = {
  id: string;
  source: string;
  topic: string;
  category: string | null;
  measured_data: Record<string, unknown>;
  confidence_estimate: number | null;
  opportunity_score_estimate: number | null;
  observed_at: string;
};

type Task = {
  id: string;
  task_type: string;
  status: string;
  attempts: number;
  created_at: string;
};

type PlatformAccount = {
  id: string;
  platform: "facebook" | "youtube";
  display_name: string;
  status: string;
  authorized_scopes: string[];
};

type PublishingJob = {
  id: string;
  platform: string;
  status: string;
  payload: Record<string, unknown>;
  external_post_id?: string | null;
  scheduled_at: string | null;
  created_at: string;
};

type MediaAsset = {
  id: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  provenance: string;
  rights_status: string;
  rights_note: string | null;
  created_at: string;
};

type RenderJob = {
  id: string;
  source_media_asset_id: string;
  output_media_asset_id: string | null;
  profile: string;
  status: string;
  progress: number;
  attempts: number;
  max_duration_seconds: number;
  max_output_bytes: number;
  output_size_bytes: number | null;
  output_duration_seconds: number | null;
  error: { error?: string; detail?: string } | null;
  created_at: string;
};

type GeneratedContent = {
  script: {
    id: string;
    topic: string;
    language: string;
    hook: string;
    narration: string;
    duration_seconds: number;
    fact_check_status: string;
    copyright_status: string;
  };
  storyboard: {
    scenes: Array<{
      start_seconds: number;
      end_seconds: number;
      visual_description: string;
      on_screen_text: string;
    }>;
  };
  model: string;
};

type AnalyticsSnapshot = {
  id: string;
  platform: string;
  external_post_id: string;
  metrics: Record<string, number>;
  source: string;
  observed_at: string;
};

type AnalyticsInsights = {
  posts_with_metrics: number;
  total_views: number;
  average_engagement_rate: number | null;
  platforms: Record<string, { posts: number; total_views: number; views_reported: number }>;
  top_posts: Array<{ platform: string; external_post_id: string; metrics: Record<string, number>; engagement_rate: number | null }>;
};

type AudienceInsights = {
  script_count: number;
  languages: Array<{ language: string; script_count: number; measured_views: number }>;
  snapshot_observation_hours_utc: Array<{ hour_utc: number; snapshots: number }>;
  notes: string;
};

type StockResult = {
  id: string;
  page_url: string;
  download_url: string;
  width: number;
  height: number;
  duration_seconds: number | null;
};

type MemoryEntry = {
  id: string;
  category: string;
  content: string;
  origin: string;
  is_verified_user_preference: boolean;
  created_at: string;
};

type DashboardCounts = {
  published: number;
  trends: number;
  runningTasks: number;
  channels: number;
};

const navigation = [
  { label: "Home", icon: "⌂", group: "Workspace", display: "Home" },
  { label: "Overview", icon: "◫", group: "Workspace", display: "Overview" },
  { label: "Trend intelligence", icon: "⌁", group: "Workspace", display: "Trends" },
  { label: "Content studio", icon: "✳", group: "Workspace", display: "Create" },
  { label: "Video library", icon: "▣", group: "Workspace", display: "My Videos" },
  { label: "Publishing calendar", icon: "▦", group: "Workspace", display: "Publish" },
  { label: "Agent monitor", icon: "◎", group: "Workspace", display: "Agents" },
  { label: "Analytics", icon: "▥", group: "Workspace", display: "Analytics" },
  { label: "Audience intelligence", icon: "◎", group: "Workspace", display: "Audience" },
  { label: "AI memory", icon: "◈", group: "Workspace", display: "Memory" },
  { label: "Email center", icon: "✉", group: "Manage", display: "Email" },
  { label: "Connections", icon: "⤳", group: "Manage", display: "Connections" },
  { label: "Security Center", icon: "⛨", group: "Manage", display: "Security" },
  { label: "Settings", icon: "⚙", group: "Manage", display: "Settings" },
  { label: "About TRENDORA AI", icon: "✦", group: "Manage", display: "About" },
];

const comingSoon: Record<string, string> = {
  "Agent monitor": "Agent orchestration is not running yet. No background work is being simulated.",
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
  const [active, setActive] = useState("Home");
  const [health, setHealth] = useState<Health | null>(null);
  const [apiError, setApiError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [authToken, setAuthToken] = useState<string | null>(() => sessionStorage.getItem("trendora_token"));
  const [theme, setTheme] = useState<string>(() => localStorage.getItem("trendora_theme") || "dark");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("trendora_theme", theme);
  }, [theme]);
  const [user, setUser] = useState<User | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [policy, setPolicy] = useState<AutomationPolicy | null>(null);
  const [policyMessage, setPolicyMessage] = useState("");
  const [trends, setTrends] = useState<Trend[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [accounts, setAccounts] = useState<PlatformAccount[]>([]);
  const [publishingJobs, setPublishingJobs] = useState<PublishingJob[]>([]);
  const [mediaAssets, setMediaAssets] = useState<MediaAsset[]>([]);
  const [renderJobs, setRenderJobs] = useState<RenderJob[]>([]);
  const [renderBusyId, setRenderBusyId] = useState("");
  const [videoFile, setVideoFile] = useState<File | null>(null);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [selectedYoutubeAccount, setSelectedYoutubeAccount] = useState("");
  const [publishTitle, setPublishTitle] = useState("");
  const [publishMessage, setPublishMessage] = useState("");
  const [strategyTitle, setStrategyTitle] = useState("");
  const [strategyObjective, setStrategyObjective] = useState("");
  const [strategyId, setStrategyId] = useState("");
  const [scriptTopic, setScriptTopic] = useState("");
  const [scriptLanguage, setScriptLanguage] = useState("en");
  const [scriptDuration, setScriptDuration] = useState(45);
  const [generatedContent, setGeneratedContent] = useState<GeneratedContent | null>(null);
  const [analyticsSnapshots, setAnalyticsSnapshots] = useState<AnalyticsSnapshot[]>([]);
  const [memories, setMemories] = useState<MemoryEntry[]>([]);
  const [memoryCategory, setMemoryCategory] = useState("preference");
  const [memoryContent, setMemoryContent] = useState("");
  const [emailMessage, setEmailMessage] = useState("");
  const [commandInstruction, setCommandInstruction] = useState("");
  const [commandResult, setCommandResult] = useState<{ summary: string; model: string; tasks: Array<{ id: string; title: string; task_type: string; status: string }> } | null>(null);
  const [commandBusy, setCommandBusy] = useState(false);
  const [voiceEngine, setVoiceEngine] = useState("auto");
  const [voiceName, setVoiceName] = useState("");
  const [referenceAssetId, setReferenceAssetId] = useState("");
  const [renderVoiceoverId, setRenderVoiceoverId] = useState("");
  const [analyticsInsights, setAnalyticsInsights] = useState<AnalyticsInsights | null>(null);
  const [audienceInsights, setAudienceInsights] = useState<AudienceInsights | null>(null);
  const [googleKeywords, setGoogleKeywords] = useState("");
  const [stockQuery, setStockQuery] = useState("");
  const [stockResults, setStockResults] = useState<StockResult[]>([]);
  const [stockBusyId, setStockBusyId] = useState("");
  const [apiBaseInput, setApiBaseInput] = useState(() => localStorage.getItem("trendora_api_base") || "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [imagePrompt, setImagePrompt] = useState("");
  const [imageBusy, setImageBusy] = useState(false);
  const [trendMessage, setTrendMessage] = useState("");
  const [pageError, setPageError] = useState("");
  const [dashboardCounts, setDashboardCounts] = useState<DashboardCounts | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const apiBase = getApiBase().replace(/\/$/, "");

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

  useEffect(() => {
    if (!authToken) return;
    const apiBase = getApiBase().replace(/\/$/, "");
    fetch(`${apiBase}/api/v1/auth/me`, {
      headers: { Authorization: `Bearer ${authToken}` },
    })
      .then(async (response) => {
        if (!response.ok) throw new Error("Session expired. Please sign in again.");
        setUser(await response.json() as User);
      })
      .catch(() => {
        sessionStorage.removeItem("trendora_token");
        setAuthToken(null);
        setUser(null);
      });
  }, [authToken]);

  useEffect(() => {
    if (!authToken) return;
    const apiBase = getApiBase().replace(/\/$/, "");
    const headers = { Authorization: `Bearer ${authToken}` };
    setPageError("");
    if (active === "Settings") {
      fetch(`${apiBase}/api/v1/automation/policy`, { headers })
        .then(async (response) => {
          if (!response.ok) throw new Error("Could not load automation settings.");
          setPolicy(await response.json() as AutomationPolicy);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "Trend intelligence") {
      fetch(`${apiBase}/api/v1/trends`, { headers })
        .then(async (response) => {
          if (!response.ok) throw new Error("Could not load trend records.");
          setTrends(await response.json() as Trend[]);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "Agent monitor") {
      fetch(`${apiBase}/api/v1/tasks`, { headers })
        .then(async (response) => {
          if (!response.ok) throw new Error("Could not load agent tasks.");
          setTasks(await response.json() as Task[]);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "Connections") {
      fetch(`${apiBase}/api/v1/platform-accounts`, { headers })
        .then(async (response) => {
          if (!response.ok) throw new Error("Could not load connected accounts.");
          setAccounts(await response.json() as PlatformAccount[]);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "Analytics") {
      Promise.all([
        fetch(`${apiBase}/api/v1/analytics`, { headers }),
        fetch(`${apiBase}/api/v1/analytics/insights`, { headers }),
      ])
        .then(async ([snapshotsResponse, insightsResponse]) => {
          if (!snapshotsResponse.ok || !insightsResponse.ok) throw new Error("Could not load analytics.");
          setAnalyticsSnapshots(await snapshotsResponse.json() as AnalyticsSnapshot[]);
          setAnalyticsInsights(await insightsResponse.json() as AnalyticsInsights);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "Audience intelligence") {
      fetch(`${apiBase}/api/v1/audience/insights`, { headers })
        .then(async (response) => {
          if (!response.ok) throw new Error("Could not load audience insights.");
          setAudienceInsights(await response.json() as AudienceInsights);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "AI memory") {
      fetch(`${apiBase}/api/v1/memory`, { headers })
        .then(async (response) => {
          if (!response.ok) throw new Error("Could not load AI memory.");
          setMemories(await response.json() as MemoryEntry[]);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "Publishing calendar") {
      fetch(`${apiBase}/api/v1/publishing/jobs`, { headers })
        .then(async (response) => {
          if (!response.ok) throw new Error("Could not load publishing jobs.");
          setPublishingJobs(await response.json() as PublishingJob[]);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "Video library") {
      Promise.all([
        fetch(`${apiBase}/api/v1/media-assets`, { headers }),
        fetch(`${apiBase}/api/v1/platform-accounts`, { headers }),
        fetch(`${apiBase}/api/v1/render-jobs`, { headers }),
      ])
        .then(async ([assetsResponse, accountsResponse, rendersResponse]) => {
          if (!assetsResponse.ok || !accountsResponse.ok || !rendersResponse.ok) throw new Error("Could not load video assets, render jobs and connected channels.");
          setMediaAssets(await assetsResponse.json() as MediaAsset[]);
          setAccounts(await accountsResponse.json() as PlatformAccount[]);
          setRenderJobs(await rendersResponse.json() as RenderJob[]);
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
    if (active === "Overview") {
      Promise.all([
        fetch(`${apiBase}/api/v1/trends?limit=200`, { headers }),
        fetch(`${apiBase}/api/v1/tasks?limit=200`, { headers }),
        fetch(`${apiBase}/api/v1/platform-accounts`, { headers }),
        fetch(`${apiBase}/api/v1/publishing/jobs?limit=200`, { headers }),
      ])
        .then(async ([trendResponse, taskResponse, accountResponse, jobsResponse]) => {
          if ([trendResponse, taskResponse, accountResponse, jobsResponse].some((response) => !response.ok)) {
            throw new Error("Could not load workspace summary.");
          }
          const [trendData, taskData, accountData, jobData] = await Promise.all([
            trendResponse.json() as Promise<Trend[]>,
            taskResponse.json() as Promise<Task[]>,
            accountResponse.json() as Promise<PlatformAccount[]>,
            jobsResponse.json() as Promise<PublishingJob[]>,
          ]);
          setDashboardCounts({
            published: jobData.filter((job) => job.status === "succeeded").length,
            trends: trendData.length,
            runningTasks: taskData.filter((task) => task.status === "running").length,
            channels: accountData.filter((account) => account.status === "authorized" || account.status === "connected").length,
          });
        })
        .catch((error: unknown) => setPageError(error instanceof Error ? error.message : "Request failed."));
    }
  }, [active, authToken, refresh]);

  async function submitAuth(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthBusy(true);
    setAuthError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    try {
      const endpoint = authMode === "login" ? "login" : "register";
      const payload = authMode === "login"
        ? { email, password }
        : { email, password, display_name: displayName };
      const response = await fetch(`${apiBase}/api/v1/auth/${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await response.json() as { detail?: { error?: string }; access_token?: string; user?: User };
      if (!response.ok || !data.access_token || !data.user) {
        throw new Error(data.detail?.error?.replace(/_/g, " ") || "Authentication failed.");
      }
      sessionStorage.setItem("trendora_token", data.access_token);
      setAuthToken(data.access_token);
      setUser(data.user);
      setActive("Overview");
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Unable to connect to the API.");
    } finally {
      setAuthBusy(false);
    }
  }

  function signOut() {
    sessionStorage.removeItem("trendora_token");
    setAuthToken(null);
    setUser(null);
    setActive("Overview");
  }

  async function startOAuth(provider: "google" | "meta") {
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    try {
      const response = await fetch(`${apiBase}/api/v1/oauth/${provider}/start`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await response.json() as { authorization_url?: string; detail?: { error?: string } };
      if (!response.ok || !data.authorization_url) {
        throw new Error(data.detail?.error?.replace(/_/g, " ") || "Could not start authorization.");
      }
      window.location.assign(data.authorization_url);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Could not start authorization.");
    }
  }

  async function savePolicy(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!policy) return;
    setPolicyMessage("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/automation/policy`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({
        mode: policy.mode,
        allowed_platforms: policy.allowed_platforms,
        allowed_topics: policy.allowed_topics,
        restricted_topics: policy.restricted_topics,
        daily_publish_limit: policy.daily_publish_limit,
        max_resource_units: policy.max_resource_units,
        emergency_stop: policy.emergency_stop,
      }),
    });
    if (!response.ok) {
      setPageError("Could not save your automation policy.");
      return;
    }
    setPolicy(await response.json() as AutomationPolicy);
    setPolicyMessage("Your safety policy is saved.");
  }

  async function createStrategy(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user) return;
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/strategies`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({
        user_id: user.id,
        title: strategyTitle,
        objective: strategyObjective,
        languages: ["en"],
        categories: [],
        restrictions: [],
        publishing_frequency: 1,
      }),
    });
    if (!response.ok) {
      const error = await response.json() as { detail?: { error?: string } };
      setPageError(error.detail?.error?.replace(/_/g, " ") || "Could not create strategy.");
      return;
    }
    const strategy = await response.json() as { id: string };
    setStrategyId(strategy.id);
    setStrategyTitle("");
    setStrategyObjective("");
    setPolicyMessage("Strategy saved. You can now generate a script with the configured model.");
  }

  async function generateContentScript(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!strategyId) return;
    setPageError("");
    setGeneratedContent(null);
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/scripts/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({
        strategy_id: strategyId,
        topic: scriptTopic,
        language: scriptLanguage,
        duration_seconds: scriptDuration,
      }),
    });
    const data = await response.json() as GeneratedContent & { detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Script generation failed.");
      return;
    }
    setGeneratedContent(data);
  }

  async function uploadVideo(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!videoFile) return;
    setPageError("");
    setUploadBusy(true);
    const apiBase = getApiBase().replace(/\/$/, "");
    const formData = new FormData();
    formData.append("video", videoFile);
    try {
      const response = await fetch(`${apiBase}/api/v1/media-assets`, {
        method: "POST",
        headers: { Authorization: `Bearer ${authToken}` },
        body: formData,
      });
      const data = await response.json() as MediaAsset & { detail?: { error?: string } };
      if (!response.ok) throw new Error(data.detail?.error?.replace(/_/g, " ") || "Video upload failed.");
      setVideoFile(null);
      setRefresh((value) => value + 1);
      setActive("Video library");
      setMediaAssets((assets) => [data, ...assets]);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Video upload failed.");
    } finally {
      setUploadBusy(false);
    }
  }

  async function confirmVideoRights(assetId: string) {
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/media-assets/${assetId}/rights-confirmation`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({
        confirmed: true,
        license_note: "I confirm that I own this video or have permission to publish it.",
      }),
    });
    const data = await response.json() as MediaAsset & { detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Rights confirmation failed.");
      return;
    }
    setMediaAssets((assets) => assets.map((asset) => asset.id === assetId ? data : asset));
  }

  async function syncJobAnalytics(jobId: string) {
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/analytics/sync/${jobId}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${authToken}` },
    });
    const data = await response.json() as AnalyticsSnapshot & { detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Analytics sync failed.");
      return;
    }
    setAnalyticsSnapshots((items) => [data, ...items]);
    setPublishMessage("Latest measured metrics saved to Analytics.");
  }

  async function createMemoryEntry(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/memory`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({ category: memoryCategory, content: memoryContent }),
    });
    const data = await response.json() as MemoryEntry & { detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Could not save memory.");
      return;
    }
    setMemories((items) => [data, ...items]);
    setMemoryContent("");
  }

  async function deleteMemoryEntry(memoryId: string) {
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/memory/${memoryId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${authToken}` },
    });
    if (!response.ok) {
      setPageError("Could not delete memory entry.");
      return;
    }
    setMemories((items) => items.filter((item) => item.id !== memoryId));
  }

  async function exportMemories() {
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/memory/export`, {
      headers: { Authorization: `Bearer ${authToken}` },
    });
    if (!response.ok) {
      setPageError("Memory export failed.");
      return;
    }
    const blob = new Blob([JSON.stringify(await response.json(), null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "trendora-memory-export.json";
    link.click();
    URL.revokeObjectURL(url);
  }

  async function sendTestEmail() {
    setPageError("");
    setEmailMessage("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/email/test`, {
      method: "POST",
      headers: { Authorization: `Bearer ${authToken}` },
    });
    const data = await response.json() as { status?: string; recipient?: string; detail?: { error?: string } };
    if (!response.ok) {
      setEmailMessage(data.detail?.error?.replace(/_/g, " ") || "Email test failed.");
      return;
    }
    setEmailMessage(`Test email accepted by SMTP server for ${data.recipient ?? user?.email ?? "your account"}.`);
  }

  async function runScriptQualityCheck(scriptId: string, kind: "fact-check" | "copyright-check") {
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/scripts/${scriptId}/${kind}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${authToken}` },
    });
    const data = await response.json() as {
      fact_check_status?: string;
      copyright_status?: string;
      notes?: string[];
      detail?: { error?: string };
    };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Quality check failed.");
      return;
    }
    setGeneratedContent((current) => current ? {
      ...current,
      script: {
        ...current.script,
        fact_check_status: data.fact_check_status ?? current.script.fact_check_status,
        copyright_status: data.copyright_status ?? current.script.copyright_status,
      },
    } : current);
    setPolicyMessage(
      kind === "fact-check"
        ? `Fact check: ${data.fact_check_status ?? "complete"}${data.notes?.length ? ` — ${data.notes.join(" ")}` : ""}`
        : `Copyright/duplicate check: ${data.copyright_status ?? "complete"}. Flagged scripts cannot be published.`,
    );
  }

  async function generateVoiceover(scriptId: string) {
    setPageError("");
    setPolicyMessage("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/scripts/${scriptId}/voiceover`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({
        engine: voiceEngine,
        voice: voiceName,
        reference_media_asset_id: referenceAssetId || null,
      }),
    });
    const data = await response.json() as { original_filename?: string; detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Voiceover generation failed. Configure Piper and a voice model on the server.");
      return;
    }
    setPolicyMessage(`Voiceover ready: ${data.original_filename ?? "audio file"} (see Video library).`);
  }

  async function discoverGoogleTrendsList() {
    setPageError("");
    setTrendMessage("");
    const keywords = googleKeywords.split(",").map((value) => value.trim()).filter(Boolean).slice(0, 5);
    if (keywords.length === 0) {
      setPageError("Enter at least one keyword (comma-separated, up to 5).");
      return;
    }
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/trends/discover/google`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({ keywords, geo: "NP", timeframe: "now 1-d" }),
    });
    const data = await response.json() as { items_returned?: number; new_records?: number; detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Google Trends discovery failed. Install the optional google extra on the server.");
      return;
    }
    setTrendMessage(`Google Trends: ${data.items_returned ?? 0} keyword(s) measured, ${data.new_records ?? 0} new record(s).`);
    setRefresh((value) => value + 1);
  }

  async function searchStockVideos(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/stock/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({ query: stockQuery, per_page: 5 }),
    });
    const data = await response.json() as StockResult[] & { detail?: { error?: string } };
    if (!response.ok) {
      setPageError((data as { detail?: { error?: string } }).detail?.error?.replace(/_/g, " ") || "Stock search failed. Configure PEXELS_API_KEY on the server.");
      setStockResults([]);
      return;
    }
    setStockResults(data as StockResult[]);
  }

  async function downloadStockVideo(result: StockResult) {
    setPageError("");
    setStockBusyId(result.id);
    const apiBase = getApiBase().replace(/\/$/, "");
    try {
      const response = await fetch(`${apiBase}/api/v1/stock/download`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
        body: JSON.stringify({ url: result.download_url, title: stockQuery }),
      });
      const data = await response.json() as MediaAsset & { detail?: { error?: string } };
      if (!response.ok) throw new Error(data.detail?.error?.replace(/_/g, " ") || "Stock download failed.");
      setMediaAssets((assets) => [data, ...assets.filter((item) => item.id !== data.id)]);
      setPublishMessage(`Stock video saved to your library: ${data.original_filename} (Pexels License).`);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Stock download failed.");
    } finally {
      setStockBusyId("");
    }
  }

  async function sendWeeklyReport() {
    setPageError("");
    setEmailMessage("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/email/weekly-report`, {
      method: "POST",
      headers: { Authorization: `Bearer ${authToken}` },
    });
    const data = await response.json() as { recipient?: string; posts_with_metrics?: number; detail?: { error?: string } };
    if (!response.ok) {
      setEmailMessage(data.detail?.error?.replace(/_/g, " ") || "Weekly report failed.");
      return;
    }
    setEmailMessage(`Weekly report sent to ${data.recipient ?? user?.email ?? "your account"} (${data.posts_with_metrics ?? 0} measured posts).`);
  }

  async function changePassword(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPageError("");
    setEmailMessage("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/auth/password/change`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
    const data = await response.json() as { access_token?: string; detail?: { error?: string } };
    if (!response.ok) {
      setEmailMessage((data.detail?.error ?? "password change failed").replace(/_/g, " "));
      return;
    }
    if (data.access_token) {
      sessionStorage.setItem("trendora_token", data.access_token);
      setAuthToken(data.access_token);
    }
    setCurrentPassword("");
    setNewPassword("");
    setEmailMessage("Password changed. Other sessions were signed out.");
  }

  async function generateSceneImage(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPageError("");
    setImageBusy(true);
    const apiBase = getApiBase().replace(/\/$/, "");
    try {
      const response = await fetch(`${apiBase}/api/v1/images/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
        body: JSON.stringify({ prompt: imagePrompt, width: 1080, height: 1920 }),
      });
      const data = await response.json() as MediaAsset & { detail?: { error?: string } };
      if (!response.ok) throw new Error(data.detail?.error?.replace(/_/g, " ") || "Image generation failed.");
      setMediaAssets((assets) => [data, ...assets.filter((item) => item.id !== data.id)]);
      setPublishMessage(`AI image saved: ${data.original_filename}`);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Image generation failed.");
    } finally {
      setImageBusy(false);
    }
  }

  async function discoverFacebookTrends() {
    setPageError("");
    setTrendMessage("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const headers = { Authorization: `Bearer ${authToken}` };
    const accountsResponse = await fetch(`${apiBase}/api/v1/platform-accounts`, { headers });
    if (!accountsResponse.ok) {
      setPageError("Could not load connected accounts.");
      return;
    }
    const accounts = await accountsResponse.json() as PlatformAccount[];
    const page = accounts.find((account) => account.platform === "facebook" && account.status === "authorized");
    if (!page) {
      setPageError("Connect a Facebook Page first (Connections page), then discover its post signals.");
      return;
    }
    const response = await fetch(`${apiBase}/api/v1/trends/discover/facebook`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...headers },
      body: JSON.stringify({ account_id: page.id }),
    });
    const data = await response.json() as { items_returned?: number; new_records?: number; detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Facebook signal discovery failed.");
      return;
    }
    setTrendMessage(`Facebook Page signals: ${data.items_returned ?? 0} post(s), ${data.new_records ?? 0} new record(s).`);
    setRefresh((value) => value + 1);
  }

  async function runCommand(event: import("react").FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPageError("");
    setCommandBusy(true);
    const apiBase = getApiBase().replace(/\/$/, "");
    try {
      const response = await fetch(`${apiBase}/api/v1/command`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
        body: JSON.stringify({ instruction: commandInstruction }),
      });
      const data = await response.json() as { summary: string; model: string; tasks: Array<{ id: string; title: string; task_type: string; status: string }>; detail?: { error?: string } };
      if (!response.ok) throw new Error(data.detail?.error?.replace(/_/g, " ") || "Command planning failed. Is Ollama running?");
      setCommandResult(data);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Command planning failed.");
    } finally {
      setCommandBusy(false);
    }
  }

  async function createThumbnail(asset: MediaAsset) {
    setPageError("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/media-assets/${asset.id}/thumbnail`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({ title: publishTitle.trim(), profile: "shorts" }),
    });
    const data = await response.json() as MediaAsset & { detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Thumbnail generation failed.");
      return;
    }
    setMediaAssets((assets) => [data, ...assets.filter((item) => item.id !== data.id)]);
    setPublishMessage(`Thumbnail ready: ${data.original_filename}`);
  }

  async function renderMediaAsset(asset: MediaAsset) {
    if (renderBusyId) return;
    setPageError("");
    setPublishMessage("");
    setRenderBusyId(asset.id);
    const apiBase = getApiBase().replace(/\/$/, "");
    const headers = { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` };
    try {
      const createResponse = await fetch(`${apiBase}/api/v1/render-jobs`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          user_id: user?.id,
          media_asset_id: asset.id,
          profile: "reel-vertical",
          voiceover_media_asset_id: renderVoiceoverId || null,
          idempotency_key: `render:${asset.id}:${renderVoiceoverId || "none"}`,
        }),
      });
      const createData = await createResponse.json() as RenderJob & { detail?: { error?: string } };
      if (!createResponse.ok) throw new Error(createData.detail?.error?.replace(/_/g, " ") || "Could not create render job.");
      setRenderJobs((jobs) => [createData, ...jobs.filter((job) => job.id !== createData.id)]);

      const runResponse = await fetch(`${apiBase}/api/v1/render-jobs/${createData.id}/run`, {
        method: "POST",
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const runData = await runResponse.json() as RenderJob & { detail?: { error?: string } };
      if (!runResponse.ok) throw new Error(runData.detail?.error?.replace(/_/g, " ") || "Rendering failed.");
      setRenderJobs((jobs) => [runData, ...jobs.filter((job) => job.id !== runData.id)]);
      setPublishMessage(`Vertical MP4 ready (${runData.profile}, ${Math.round(runData.output_duration_seconds || 0)}s). Review it in the video library before publishing.`);

      const assetsResponse = await fetch(`${apiBase}/api/v1/media-assets`, { headers: { Authorization: `Bearer ${authToken}` } });
      if (assetsResponse.ok) setMediaAssets(await assetsResponse.json() as MediaAsset[]);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Rendering failed.");
      const jobsResponse = await fetch(`${apiBase}/api/v1/render-jobs`, { headers: { Authorization: `Bearer ${authToken}` } });
      if (jobsResponse.ok) setRenderJobs(await jobsResponse.json() as RenderJob[]);
    } finally {
      setRenderBusyId("");
    }
  }

  async function publishMediaAsset(asset: MediaAsset) {
    if (!selectedYoutubeAccount || !publishTitle.trim()) return;
    setPageError("");
    setPublishMessage("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const headers = { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` };
    try {
      const createResponse = await fetch(`${apiBase}/api/v1/publishing/jobs`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          user_id: user?.id,
          platform_account_id: selectedYoutubeAccount,
          platform: "youtube",
          payload: { video_asset_id: asset.id, title: publishTitle.trim(), privacy: "private" },
          idempotency_key: `youtube:${selectedYoutubeAccount}:${asset.id}`,
        }),
      });
      const createData = await createResponse.json() as PublishingJob & { detail?: { error?: string } };
      if (!createResponse.ok) throw new Error(createData.detail?.error?.replace(/_/g, " ") || "Could not create publishing job.");
      let job = createData;
      if (job.status === "succeeded") {
        setPublishMessage(`This video was already published: ${job.external_post_id || "YouTube post ID unavailable"}`);
        return;
      }
      if (job.status === "failed" || job.status === "cancelled") {
        throw new Error("This publishing job has already failed or been cancelled; verify its status before creating a new upload.");
      }
      if (job.status !== "queued") {
        const queueResponse = await fetch(`${apiBase}/api/v1/publishing/jobs/${job.id}/transition`, {
          method: "POST",
          headers,
          body: JSON.stringify({ status: "queued" }),
        });
        const queueData = await queueResponse.json() as PublishingJob & { detail?: { error?: string } };
        if (!queueResponse.ok) throw new Error(queueData.detail?.error?.replace(/_/g, " ") || "Could not approve this publishing job.");
        job = queueData;
      }
      const publishResponse = await fetch(`${apiBase}/api/v1/publishing/jobs/${job.id}/publish`, {
        method: "POST",
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const publishData = await publishResponse.json() as PublishingJob & { detail?: { error?: string } };
      if (!publishResponse.ok) throw new Error(publishData.detail?.error?.replace(/_/g, " ") || "YouTube upload failed.");
      setPublishMessage(`YouTube upload succeeded: ${publishData.external_post_id}`);
      setRefresh((value) => value + 1);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "YouTube upload failed.");
    }
  }

  async function emergencyStop() {
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/automation/emergency-stop`, {
      method: "POST",
      headers: { Authorization: `Bearer ${authToken}` },
    });
    if (!response.ok) {
      setPageError("Emergency stop could not be activated.");
      return;
    }
    setPolicy((current) => current ? { ...current, emergency_stop: true } : current);
    setPolicyMessage("Emergency stop is active. Pending publishing jobs were cancelled.");
  }

  async function disconnectAccount(accountId: string) {
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/platform-accounts/${accountId}/disconnect`, {
      method: "POST",
      headers: { Authorization: `Bearer ${authToken}` },
    });
    if (!response.ok) {
      setPageError("Account disconnection failed.");
      return;
    }
    setAccounts((current) => current.map((account) => account.id === accountId ? { ...account, status: "disconnected" } : account));
  }

  async function discoverYouTubeTrends() {
    setPageError("");
    setTrendMessage("");
    const apiBase = getApiBase().replace(/\/$/, "");
    const response = await fetch(`${apiBase}/api/v1/trends/discover/youtube?region_code=US`, {
      method: "POST",
      headers: { Authorization: `Bearer ${authToken}` },
    });
    const data = await response.json() as { items_returned?: number; detail?: { error?: string } };
    if (!response.ok) {
      setPageError(data.detail?.error?.replace(/_/g, " ") || "Trend discovery failed.");
      return;
    }
    setTrendMessage(`${data.items_returned ?? 0} items retrieved from the YouTube Data API.`);
    setRefresh((value) => value + 1);
  }

  const groups = [...new Set(navigation.map((item) => item.group))];

  if (!authToken || !user) {
    return (
      <main className="auth-shell">
        <section className="auth-card">
          <div className="auth-brand"><span className="brand-icon"><BrandMark /></span><span className="brand-name">TRENDORA<span>AI</span></span></div>
          <p className="eyebrow"><span className="eyebrow-line" /> YOUR VISION. OUR INTELLIGENCE.</p>
          <h1>{authMode === "login" ? "Welcome back" : "Create your workspace"}</h1>
          <p className="auth-subtitle">Sign in to manage your content workspace securely.</p>
          <form className="auth-form" onSubmit={submitAuth}>
            {authMode === "register" && <label>Your name<input autoComplete="name" required minLength={2} value={displayName} onChange={(event) => setDisplayName(event.target.value)} /></label>}
            <label>Email address<input type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
            <label>Password<input type="password" autoComplete={authMode === "login" ? "current-password" : "new-password"} required minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} /><small>Use at least 12 characters.</small></label>
            {authError && <p className="form-error" role="alert">{authError}</p>}
            <button type="submit" className="auth-submit" disabled={authBusy}>{authBusy ? "Please wait…" : authMode === "login" ? "Sign in" : "Create account"} <span>→</span></button>
          </form>
          <p className="auth-switch">{authMode === "login" ? "New to TRENDORA AI?" : "Already have an account?"} <button type="button" onClick={() => { setAuthMode(authMode === "login" ? "register" : "login"); setAuthError(""); }}>{authMode === "login" ? "Create an account" : "Sign in"}</button></p>
          <p className="auth-disclaimer">Your account is protected with server-side password hashing. Social connections require explicit authorization.</p>
        </section>
      </main>
    );
  }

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
                  <span>{item.display ?? item.label}</span>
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
            <span className="profile-avatar">{user.display_name.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase()}</span>
            <span className="profile-copy"><strong>{user.display_name}</strong><span>{user.role}</span></span>
          </button>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>{navigation.find((item) => item.label === active)?.display ?? active}</strong></div>
          <div className="topbar-actions">
            <span className={`api-indicator ${apiError ? "offline" : health ? "online" : ""}`}>
              <i />{apiError ? "API unavailable" : health ? "API connected" : "Connecting"}
            </span>
            <button type="button" className="icon-button" aria-label="Toggle light or dark theme" onClick={() => setTheme((value) => value === "light" ? "dark" : "light")}>{theme === "light" ? "☀" : "☾"}</button>
            <button type="button" className="icon-button" aria-label="Refresh API status" onClick={() => { setHealth(null); setRefresh((value) => value + 1); }}>↻</button>
            <button type="button" className="top-avatar top-avatar-button" aria-label="Sign out" onClick={signOut}>{user.display_name.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase()}</button>
          </div>
        </header>

        <div className="page-wrap">
          {active === "Overview" ? (
            <>
              <section className="welcome-row">
                <div>
                  <p className="eyebrow"><span className="eyebrow-line" /> YOUR VISION. OUR INTELLIGENCE.</p>
                  <h1>Good to see you, {user.display_name.split(" ")[0]} <span className="wave">✦</span></h1>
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
                  { label: "Published jobs", value: dashboardCounts ? String(dashboardCounts.published) : "—", note: "Verified completed publishing jobs", icon: "↗", color: "mint" },
                  { label: "Sourced trends", value: dashboardCounts ? String(dashboardCounts.trends) : "—", note: "Records from configured sources", icon: "⌁", color: "blue" },
                  { label: "Running tasks", value: dashboardCounts ? String(dashboardCounts.runningTasks) : "—", note: "Persisted agent task status", icon: "◎", color: "violet" },
                  { label: "Connected channels", value: dashboardCounts ? String(dashboardCounts.channels) : "—", note: "Authorized platform accounts", icon: "⤳", color: "amber" },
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
                  {pageError && <p className="form-error" role="alert">{pageError}</p>}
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
          ) : active === "Connections" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> WORKSPACE</p>
              <h1>{active}</h1>
              <div className="panel settings-panel">
                <h2>Official account connections</h2>
                <p>Authorize TRENDORA AI using each platform’s official OAuth flow. Tokens remain encrypted on the server.</p>
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                <div className="oauth-actions">
                  <button type="button" className="auth-submit" onClick={() => void startOAuth("meta")}>Connect Facebook Pages <span>→</span></button>
                  <button type="button" className="auth-submit secondary-action" onClick={() => void startOAuth("google")}>Connect YouTube channel <span>→</span></button>
                </div>
                <h3>Connected account status</h3>
                {accounts.length === 0 ? <p>No accounts are connected. Account status appears here after an authorized OAuth flow.</p> : (
                  <div className="data-list">{accounts.map((account) => <div className="data-row" key={account.id}><span>{account.display_name}<small>{account.platform} · {account.authorized_scopes.join(", ") || "No scopes listed"}</small></span><div className="account-actions"><strong>{account.status}</strong>{account.status !== "disconnected" && <button type="button" className="disconnect-button" onClick={() => void disconnectAccount(account.id)}>Disconnect</button>}</div></div>)}</div>
                )}
              </div>
            </section>
          ) : active === "Settings" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> PERMISSIONS</p>
              <h1>Automation & safety</h1>
              <div className="panel settings-panel">
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                {!policy ? <p>Loading permission settings…</p> : (
                  <form className="policy-form" onSubmit={savePolicy}>
                    <label>Operating mode<select value={policy.mode} onChange={(event) => setPolicy({ ...policy, mode: event.target.value as AutomationPolicy["mode"] })}><option value="manual">Manual — review every action</option><option value="assisted">Assisted — approve prepared content</option><option value="autonomous">Autonomous — within configured limits</option></select></label>
                    <label>Allowed platforms<select multiple value={policy.allowed_platforms} onChange={(event) => setPolicy({ ...policy, allowed_platforms: Array.from(event.target.selectedOptions, (option) => option.value) })}><option value="facebook">Facebook</option><option value="youtube">YouTube</option></select><small>Use Ctrl/Cmd to select more than one.</small></label>
                    <label>Allowed topic keywords<input value={policy.allowed_topics.join(", ")} onChange={(event) => setPolicy({ ...policy, allowed_topics: event.target.value.split(",").map((value) => value.trim()).filter(Boolean) })} placeholder="Optional; leave empty to allow any topic" /></label>
                    <label>Restricted topic keywords<input value={policy.restricted_topics.join(", ")} onChange={(event) => setPolicy({ ...policy, restricted_topics: event.target.value.split(",").map((value) => value.trim()).filter(Boolean) })} placeholder="Topics that must not be published" /></label>
                    <label>Daily publishing limit<input type="number" min="0" max="100" value={policy.daily_publish_limit} onChange={(event) => setPolicy({ ...policy, daily_publish_limit: Number(event.target.value) })} /></label>
                    <label>Resource budget units<input type="number" min="1" value={policy.max_resource_units} onChange={(event) => setPolicy({ ...policy, max_resource_units: Number(event.target.value) })} /></label>
                    <label className="checkbox-line"><input type="checkbox" checked={policy.emergency_stop} onChange={(event) => setPolicy({ ...policy, emergency_stop: event.target.checked })} /> Emergency stop is active</label>
                    <div className="policy-actions"><button type="submit" className="auth-submit">Save safety policy <span>→</span></button><button type="button" className="danger-action" onClick={() => void emergencyStop()}>Emergency stop now</button></div>
                    {policyMessage && <p className="success-message" role="status">{policyMessage}</p>}
                  </form>
                )}
              </div>
            </section>
          ) : active === "Trend intelligence" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> RESEARCH</p>
              <h1>Trend intelligence</h1>
              <div className="panel settings-panel">
                <p>Trend observations are separated from estimated opportunity scores. The YouTube Data API key must be configured on the backend before discovery.</p>
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                {trendMessage && <p className="success-message" role="status">{trendMessage}</p>}
                {trends.length === 0 ? <div className="inline-empty"><h2>No sourced trend records yet</h2><p>Connect an approved trend provider; the app does not invent trending topics.</p></div> : (
                  <div className="data-list">{trends.map((trend) => <div className="data-row" key={trend.id}><span>{trend.topic}<small>{trend.source} · observed {new Date(trend.observed_at).toLocaleString()}</small></span><strong>{trend.opportunity_score_estimate === null ? "Estimate unavailable" : `Estimated ${trend.opportunity_score_estimate.toFixed(0)}`}</strong></div>)}</div>
                )}
                <button type="button" className="auth-submit" onClick={() => void discoverYouTubeTrends()}>Discover via YouTube Data API <span>→</span></button>
                <label>Google Trends keywords (comma-separated, Nepal, last 24h)<input value={googleKeywords} onChange={(event) => setGoogleKeywords(event.target.value)} placeholder="e.g. AI technology, cricket" /></label>
                <button type="button" className="text-button" onClick={() => void discoverGoogleTrendsList()}>Measure Google Trends interest <span>→</span></button>
                <button type="button" className="text-button" onClick={() => void discoverFacebookTrends()}>Discover Facebook Page signals <span>→</span></button>
                <button type="button" className="text-button" onClick={() => setRefresh((value) => value + 1)}>Refresh records <span>↻</span></button>
              </div>
            </section>
          ) : active === "Agent monitor" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> OPERATIONS</p>
              <h1>Agent monitor</h1>
              <div className="panel settings-panel">
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                {tasks.length === 0 ? <div className="inline-empty"><h2>No agent tasks are queued</h2><p>Tasks are persisted and scoped to your account. No background agents are running until configured.</p></div> : (
                  <div className="data-list">{tasks.map((task) => <div className="data-row" key={task.id}><span>{task.task_type}<small>{task.id} · {new Date(task.created_at).toLocaleString()}</small></span><strong>{task.status} · attempt {task.attempts}</strong></div>)}</div>
                )}
                <button type="button" className="text-button" onClick={() => setRefresh((value) => value + 1)}>Refresh tasks <span>↻</span></button>
              </div>
            </section>
          ) : active === "Publishing calendar" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> PUBLISHING</p>
              <h1>Publishing calendar</h1>
              <div className="panel settings-panel">
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                {publishingJobs.length === 0 ? <div className="inline-empty"><h2>No publishing jobs</h2><p>Jobs only proceed within saved permissions, quotas, approval mode, and emergency-stop state.</p></div> : (
                  <div className="data-list">{publishingJobs.map((job) => <div className="data-row" key={job.id}><span>{String(job.payload.title || job.platform)}<small>{job.platform} · {job.scheduled_at ? new Date(job.scheduled_at).toLocaleString() : "Unscheduled"}</small></span><div className="account-actions"><strong>{job.status}</strong>{job.status === "succeeded" && <button type="button" className="publish-button" onClick={() => void syncJobAnalytics(job.id)}>Sync metrics</button>}</div></div>)}</div>
                )}
                <button type="button" className="text-button" onClick={() => setRefresh((value) => value + 1)}>Refresh jobs <span>↻</span></button>
              </div>
            </section>
          ) : active === "Video library" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> ORIGINAL MEDIA</p>
              <h1>Video library</h1>
              <div className="panel settings-panel">
                <h2>Upload finished MP4 videos</h2>
                <p>Uploads are stored privately and scoped to your account. Confirmed assets can be rendered into a bounded 1080×1920 MP4 (storyboard text is burned in as subtitles when a storyboard is linked). Voiceover/TTS and stock-footage sourcing are not implemented yet.</p>
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                <form className="policy-form" onSubmit={(event) => void uploadVideo(event)}>
                  <label>Select MP4 (maximum 250 MB)<input type="file" accept="video/mp4,.mp4" onChange={(event) => setVideoFile(event.target.files?.[0] ?? null)} required /></label>
                  <button type="submit" className="auth-submit" disabled={!videoFile || uploadBusy}>{uploadBusy ? "Uploading…" : "Upload video"} <span>↑</span></button>
                </form>
                <h3>Licensed stock visuals (Pexels)</h3>
                <p>Search free-to-use vertical stock footage and save it to your library as a render source. Requires a Pexels API key configured on the server.</p>
                <form className="policy-form" onSubmit={(event) => void searchStockVideos(event)}>
                  <label>Stock search<input required minLength={2} value={stockQuery} onChange={(event) => setStockQuery(event.target.value)} placeholder="e.g. ocean waves aerial" /></label>
                  <button type="submit" className="auth-submit">Search stock <span>→</span></button>
                </form>
                {stockResults.length > 0 && <div className="data-list">{stockResults.map((result) => <div className="data-row" key={result.id}><span>{stockQuery}<small>{result.width}×{result.height}{result.duration_seconds ? ` · ${result.duration_seconds}s` : ""} · Pexels License</small></span><button type="button" className="publish-button" disabled={stockBusyId === result.id} onClick={() => void downloadStockVideo(result)}>{stockBusyId === result.id ? "Saving…" : "Save to library"}</button></div>)}</div>}
                <h3>AI scene image (Pollinations)</h3>
                <p>Generate a vertical AI image from a prompt and save it to your library. Verify the service terms before commercial distribution.</p>
                <form className="policy-form" onSubmit={(event) => void generateSceneImage(event)}>
                  <label>Image prompt<input required minLength={3} value={imagePrompt} onChange={(event) => setImagePrompt(event.target.value)} placeholder="e.g. Himalayan village at sunrise, cinematic" /></label>
                  <button type="submit" className="auth-submit" disabled={imageBusy}>{imageBusy ? "Generating…" : "Generate image"} <span>✦</span></button>
                </form>
                <h3>Your uploaded videos</h3>
                <label>YouTube channel<select value={selectedYoutubeAccount} onChange={(event) => setSelectedYoutubeAccount(event.target.value)}><option value="">Select an authorized channel</option>{accounts.filter((account) => account.platform === "youtube" && account.status === "authorized").map((account) => <option value={account.id} key={account.id}>{account.display_name}</option>)}</select></label>
                <label>YouTube title<input maxLength={100} value={publishTitle} onChange={(event) => setPublishTitle(event.target.value)} /></label>
                {publishMessage && <p className="success-message" role="status">{publishMessage}</p>}
                {mediaAssets.length === 0 ? <p>No videos uploaded yet.</p> : <div className="data-list">{mediaAssets.map((asset) => <div className="data-row" key={asset.id}><span>{asset.original_filename}<small>{(asset.size_bytes / 1_000_000).toFixed(1)} MB · SHA-256 {asset.sha256.slice(0, 12)}…</small></span><div className="account-actions"><strong>{asset.rights_status.replace("_", " ")}</strong>{asset.rights_status === "unverified" ? <button type="button" className="disconnect-button" onClick={() => void confirmVideoRights(asset.id)}>Confirm rights</button> : <><button type="button" className="disconnect-button" disabled={renderBusyId === asset.id} onClick={() => void renderMediaAsset(asset)}>{renderBusyId === asset.id ? "Rendering…" : "Render vertical"}</button><button type="button" className="disconnect-button" onClick={() => void createThumbnail(asset)}>Thumbnail</button><button type="button" className="publish-button" disabled={!selectedYoutubeAccount || !publishTitle.trim()} onClick={() => void publishMediaAsset(asset)}>Publish privately</button></>}</div></div>)}</div>}
                <label>Voiceover for renders (optional)<select value={renderVoiceoverId} onChange={(event) => setRenderVoiceoverId(event.target.value)}><option value="">Keep source audio</option>{mediaAssets.filter((asset) => asset.provenance === "voiceover").map((asset) => <option value={asset.id} key={asset.id}>{asset.original_filename}</option>)}</select></label>
                <h3>Render jobs</h3>
                {renderJobs.length === 0 ? <p>No render jobs created yet.</p> : <div className="data-list">{renderJobs.map((job) => <div className="data-row" key={job.id}><span>{job.profile} · {job.status}<small>{job.error?.error || (job.output_duration_seconds ? `${job.output_duration_seconds.toFixed(1)}s · ${((job.output_size_bytes || 0) / 1_000_000).toFixed(1)} MB` : `attempt ${job.attempts} · limit ${job.max_duration_seconds}s`)}</small></span><strong>{job.progress}%</strong></div>)}</div>}
              </div>
            </section>
          ) : active === "Content studio" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> CONTENT</p>
              <h1>Content studio</h1>
              <div className="panel settings-panel">
                <h2>Create a content strategy</h2>
                <p>Save objectives and restrictions. Script generation requires a reachable, configured Ollama model.</p>
                <form className="policy-form" onSubmit={createStrategy}>
                  <label>Strategy name<input required minLength={2} value={strategyTitle} onChange={(event) => setStrategyTitle(event.target.value)} /></label>
                  <label>Content objective<textarea required minLength={2} rows={3} value={strategyObjective} onChange={(event) => setStrategyObjective(event.target.value)} /></label>
                  {pageError && <p className="form-error" role="alert">{pageError}</p>}
                  {policyMessage && <p className="success-message" role="status">{policyMessage}</p>}
                  <button type="submit" className="auth-submit">Save strategy <span>→</span></button>
                </form>
                {policyMessage && <p className="success-message" role="status">{policyMessage}</p>}
                {strategyId && <form className="policy-form script-form" onSubmit={generateContentScript}>
                  <h3>Generate a structured script</h3>
                  <label>Video topic<input required minLength={2} value={scriptTopic} onChange={(event) => setScriptTopic(event.target.value)} /></label>
                  <label>Language<select value={scriptLanguage} onChange={(event) => setScriptLanguage(event.target.value)}><option value="en">English</option><option value="ne">Nepali</option><option value="hi">Hindi</option></select></label>
                  <label>Target duration (seconds)<input type="number" min="10" max="180" value={scriptDuration} onChange={(event) => setScriptDuration(Number(event.target.value))} /></label>
                  {pageError && <p className="form-error" role="alert">{pageError}</p>}
                  <button type="submit" className="auth-submit">Generate with Ollama <span>✦</span></button>
                </form>}
                {generatedContent && <article className="generated-script">
                  <span className="coming-label">GENERATED BY {generatedContent.model}</span>
                  <h3>{generatedContent.script.topic}</h3>
                  <p><strong>Hook:</strong> {generatedContent.script.hook}</p>
                  <p>{generatedContent.script.narration}</p>
                  <p className="script-verification">Fact check: {generatedContent.script.fact_check_status} · Rights review: {generatedContent.script.copyright_status}</p>
                  <div className="policy-actions"><button type="button" className="disconnect-button" onClick={() => void runScriptQualityCheck(generatedContent.script.id, "fact-check")}>Run fact check</button><button type="button" className="disconnect-button" onClick={() => void runScriptQualityCheck(generatedContent.script.id, "copyright-check")}>Run duplicate check</button></div>
                  <div className="data-list">{generatedContent.storyboard.scenes.map((scene, index) => <div className="data-row" key={`${scene.start_seconds}-${index}`}><span>{scene.start_seconds}s–{scene.end_seconds}s · {scene.visual_description}<small>{scene.on_screen_text}</small></span></div>)}</div>
                  <label>Voice engine<select value={voiceEngine} onChange={(event) => setVoiceEngine(event.target.value)}><option value="auto">Auto — best available for the language</option><option value="kokoro">Kokoro — premium EN/HI voices</option><option value="chatterbox">Chatterbox — expressive + voice cloning</option><option value="piper">Piper — lightweight (incl. Nepali)</option></select><small>Premium engines must be installed on the server (optional extras). Nepali uses Piper.</small></label>
                  <label>Voice name (Kokoro, optional)<input value={voiceName} onChange={(event) => setVoiceName(event.target.value)} placeholder="e.g. af_heart, hf_alpha" /></label>
                  <label>Reference voice clip for cloning (optional)<select value={referenceAssetId} onChange={(event) => setReferenceAssetId(event.target.value)}><option value="">No cloning — use default voice</option>{mediaAssets.filter((asset) => asset.content_type.startsWith("audio") || asset.provenance === "voiceover").map((asset) => <option value={asset.id} key={asset.id}>{asset.original_filename}</option>)}</select></label>
                  <button type="button" className="auth-submit" onClick={() => void generateVoiceover(generatedContent.script.id)}>Generate voiceover <span>🎙</span></button>
                </article>}
              </div>
            </section>
          ) : active === "Home" ? (
            <section className="command-home">
              <p className="command-eyebrow">TRENDORA AI</p>
              <h1 className="command-title">आज के बनाउने?</h1>
              <p className="command-sub">आफ्नो goal भन्नुहोस् — TRENDORA ले plan बनाएर tasks चलाउँछ।<br />Tell TRENDORA your goal and it will plan the work for you.</p>
              {pageError && <p className="form-error" role="alert">{pageError}</p>}
              <form className="command-box" onSubmit={(event) => void runCommand(event)}>
                <textarea
                  required
                  minLength={2}
                  rows={3}
                  value={commandInstruction}
                  onChange={(event) => setCommandInstruction(event.target.value)}
                  placeholder="e.g. आजको trending topic मा एउटा Nepali tech video बनाउ..."
                  aria-label="Instruction for TRENDORA AI"
                />
                <div className="command-box-row">
                  <span className="command-hint">Ollama model प्रयोग हुन्छ · publishing तपाईंको permissions भित्र मात्र</span>
                  <button type="submit" className="command-run" disabled={commandBusy}>{commandBusy ? "Planning…" : "Run →"}</button>
                </div>
              </form>
              <div className="command-chips" aria-label="Quick actions">
                <button type="button" onClick={() => setCommandInstruction("आजको trending topic मा एउटा छोटो video बनाउ")}>🔥 Trending video</button>
                <button type="button" onClick={() => setCommandInstruction("Technology विषयमा 45 सेकेन्डको Nepali script लेख")}>✍️ Script लेख</button>
                <button type="button" onClick={() => setActive("Video library")}>🎬 मेरो Videos</button>
                <button type="button" onClick={() => setActive("Analytics")}>📊 Analytics हेर</button>
                <button type="button" onClick={() => setActive("Trend intelligence")}>📈 Trends हेर</button>
              </div>
              {commandResult && <div className="panel command-result">
                <p className="success-message" role="status">{commandResult.summary} <small>· model {commandResult.model}</small></p>
                <div className="data-list">{commandResult.tasks.map((task) => <div className="data-row" key={task.id}><span>{task.title}<small>{task.task_type}</small></span><strong>{task.status}</strong></div>)}</div>
                <button type="button" className="text-button" onClick={() => setActive("Agent monitor")}>Agents मा प्रगति हेर्नुहोस् <span>→</span></button>
              </div>}
            </section>
          ) : active === "Analytics" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> MEASURED PERFORMANCE</p>
              <h1>Analytics</h1>
              <div className="panel settings-panel">
                <h2>Provider-measured snapshots</h2>
                <p>Only values returned by the official platform APIs are shown. Metrics a provider does not return stay absent — they are never displayed as zero. Sync fresh metrics from a succeeded job in the Publishing calendar, or let the daily worker sync automatically.</p>
                {analyticsInsights && <p className="success-message" role="status">Total measured views: {analyticsInsights.total_views.toLocaleString()} · Average engagement rate: {analyticsInsights.average_engagement_rate === null ? "not enough measured data" : `${(analyticsInsights.average_engagement_rate * 100).toFixed(1)}%`} · {analyticsInsights.posts_with_metrics} measured post(s)</p>}
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                {publishMessage && <p className="success-message" role="status">{publishMessage}</p>}
                {analyticsSnapshots.length === 0 ? <p>No analytics snapshots yet. Publish a video, then sync its metrics.</p> : <div className="data-list">{analyticsSnapshots.map((snapshot) => <div className="data-row" key={snapshot.id}><span>{snapshot.platform} · {snapshot.external_post_id}<small>{snapshot.source} · {new Date(snapshot.observed_at).toLocaleString()}</small></span><strong>{Object.entries(snapshot.metrics).map(([name, value]) => `${name.replace("_", " ")}: ${value}`).join(" · ")}</strong></div>)}</div>}
              </div>
            </section>
          ) : active === "AI memory" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> PERSISTENT MEMORY</p>
              <h1>AI memory</h1>
              <div className="panel settings-panel">
                <h2>What TRENDORA AI remembers</h2>
                <p>Entries you save here are verified user preferences. You can edit, export, or delete any entry at any time.</p>
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                <form className="policy-form" onSubmit={(event) => void createMemoryEntry(event)}>
                  <label>Category<input value={memoryCategory} onChange={(event) => setMemoryCategory(event.target.value)} maxLength={80} /></label>
                  <label>Memory<textarea required minLength={1} rows={3} value={memoryContent} onChange={(event) => setMemoryContent(event.target.value)} placeholder="e.g. Post technology videos in Nepali at 10 AM and 7 PM" /></label>
                  <button type="submit" className="auth-submit">Save memory <span>→</span></button>
                </form>
                <button type="button" className="text-button" onClick={() => void exportMemories()}>Export memories (JSON) <span>↓</span></button>
                {memories.length === 0 ? <p>No memories saved yet.</p> : <div className="data-list">{memories.map((entry) => <div className="data-row" key={entry.id}><span>{entry.content}<small>{entry.category} · {entry.origin} · {entry.is_verified_user_preference ? "verified preference" : "unverified"}</small></span><button type="button" className="disconnect-button" onClick={() => void deleteMemoryEntry(entry.id)}>Delete</button></div>)}</div>}
              </div>
            </section>
          ) : active === "Email center" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> BRAND COMMUNICATION</p>
              <h1>Email center</h1>
              <div className="panel settings-panel">
                <h2>Publish notifications</h2>
                <p>When SMTP is configured on the server, TRENDORA AI sends branded publish success/failure notifications to your account email ({user?.email ?? "—"}). Official contact: khemraj73@gmail.com. A message is only reported as sent after the SMTP server accepts it.</p>
                {emailMessage && <p className="success-message" role="status">{emailMessage}</p>}
                <button type="button" className="auth-submit" onClick={() => void sendTestEmail()}>Send test email <span>→</span></button>
                <button type="button" className="text-button" onClick={() => void sendWeeklyReport()}>Send weekly performance report <span>→</span></button>
              </div>
            </section>
          ) : active === "Audience intelligence" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> YOUR AUDIENCE SIGNALS</p>
              <h1>Audience intelligence</h1>
              <div className="panel settings-panel">
                <h2>Language and timing patterns</h2>
                <p>Derived only from this account's scripts and provider-measured snapshots. No external audience data is inferred.</p>
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                {!audienceInsights ? <p>Loading audience insights…</p> : <div>
                  <p className="success-message" role="status">{audienceInsights.script_count} script(s) analysed</p>
                  {audienceInsights.languages.length === 0 ? <p>No scripts yet — generate one in the Content studio.</p> : <div className="data-list">{audienceInsights.languages.map((entry) => <div className="data-row" key={entry.language}><span>{entry.language}<small>{entry.script_count} script(s)</small></span><strong>{entry.measured_views.toLocaleString()} measured views</strong></div>)}</div>}
                  {audienceInsights.snapshot_observation_hours_utc.length > 0 && <div className="data-list">{audienceInsights.snapshot_observation_hours_utc.map((entry) => <div className="data-row" key={entry.hour_utc}><span>Hour {entry.hour_utc}:00 UTC<small>snapshot observations</small></span><strong>{entry.snapshots}</strong></div>)}</div>}
                  <p>{audienceInsights.notes}</p>
                </div>}
              </div>
            </section>
          ) : active === "Security Center" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> PROTECTION</p>
              <h1>Security Center</h1>
              <div className="panel settings-panel">
                <h2>Account and controls</h2>
                <p>Signed in as {user?.email ?? "—"} with role <strong>{user?.role ?? "owner"}</strong> (owner-only actions: automation policy, emergency stop, account disconnect). OAuth tokens are encrypted server-side and never sent to the browser. Sensitive actions are recorded in the audit log.</p>
                {pageError && <p className="form-error" role="alert">{pageError}</p>}
                {emailMessage && <p className="success-message" role="status">{emailMessage}</p>}
                <div className="policy-actions">
                  <button type="button" className="auth-submit" onClick={() => setActive("Settings")}>Open Automation &amp; Safety <span>→</span></button>
                  <button type="button" className="danger-action" onClick={() => void emergencyStop()}>Emergency stop now</button>
                </div>
                <form className="policy-form" onSubmit={(event) => void changePassword(event)}>
                  <h3>Change password</h3>
                  <label>Current password<input type="password" required minLength={12} value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} autoComplete="current-password" /></label>
                  <label>New password<input type="password" required minLength={12} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} autoComplete="new-password" /></label>
                  <button type="submit" className="auth-submit">Update password <span>→</span></button>
                  <small>Changing your password signs out all other sessions immediately.</small>
                </form>
                <form className="policy-form" onSubmit={(event) => { event.preventDefault(); if (apiBaseInput.trim()) { localStorage.setItem("trendora_api_base", apiBaseInput.trim().replace(/\/$/, "")); } else { localStorage.removeItem("trendora_api_base"); } window.location.reload(); }}>
                  <h3>App server URL (Android/iOS)</h3>
                  <label>Backend URL<input value={apiBaseInput} onChange={(event) => setApiBaseInput(event.target.value)} placeholder="https://your-server.example.com or http://192.168.1.10:8000" /></label>
                  <button type="submit" className="auth-submit">Save &amp; reload <span>→</span></button>
                  <small>Mobile apps installed from APK/IPA use this server. Leave empty on desktop/web to use the built-in default.</small>
                </form>
                <p>Password resets are also available via <code>POST /api/v1/auth/password-reset/request</code> (generic response, token emailed when SMTP is configured).</p>
              </div>
            </section>
          ) : active === "About TRENDORA AI" ? (
            <section className="section-placeholder">
              <p className="eyebrow"><span className="eyebrow-line" /> TRENDORA AI</p>
              <h1>About TRENDORA AI</h1>
              <div className="panel settings-panel">
                <h2>Your Vision. Our Intelligence.</h2>
                <p>TRENDORA AI is an autonomous AI social media operations platform: it discovers trends, writes original scripts, generates voiceovers, renders vertical videos, and publishes to Facebook Reels and YouTube Shorts within permissions you control — then measures performance and improves.</p>
                <p>Discover. Analyze. Create. Publish. Learn. Grow.</p>
                <p>Founder: Khemraj Bhattarai<br/>Contact: {health?.contact_email ?? "khemraj73@gmail.com"}<br/>Platforms: Facebook · YouTube<br/>Languages: Nepali · Hindi · English</p>
                <button type="button" className="text-button" onClick={() => setActive("Home")}>Open Home <span>→</span></button>
              </div>
            </section>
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
