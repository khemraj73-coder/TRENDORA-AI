const { app, BrowserWindow, shell } = require("electron");
const { spawn } = require("child_process");
const http = require("http");
const path = require("path");

const PORT = process.env.TRENDORA_PORT || "8000";
const BASE_URL = `http://127.0.0.1:${PORT}`;

let backendProcess = null;
let mainWindow = null;

function backendExecutable() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "backend", "TRENDORA-AI.exe");
  }
  return path.join(__dirname, "..", "dist", "TRENDORA-AI", "TRENDORA-AI.exe");
}

function startBackend() {
  const exe = backendExecutable();
  backendProcess = spawn(exe, [], {
    env: { ...process.env, TRENDORA_NO_BROWSER: "1", TRENDORA_PORT: PORT },
    windowsHide: true,
    stdio: "ignore",
  });
  backendProcess.on("error", (error) => {
    console.error("Backend failed to start:", error);
  });
}

function waitForHealth(timeoutMs = 90000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const attempt = () => {
      const request = http.get(`${BASE_URL}/api/v1/health`, (response) => {
        response.resume();
        if (response.statusCode === 200) {
          resolve();
        } else if (Date.now() > deadline) {
          reject(new Error("Backend health check timed out"));
        } else {
          setTimeout(attempt, 700);
        }
      });
      request.on("error", () => {
        if (Date.now() > deadline) {
          reject(new Error("Backend health check timed out"));
        } else {
          setTimeout(attempt, 700);
        }
      });
      request.setTimeout(3000, () => request.destroy());
    };
    attempt();
  });
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 980,
    minHeight: 640,
    title: "TRENDORA AI",
    icon: path.join(__dirname, "..", "icon.ico"),
    autoHideMenuBar: true,
    backgroundColor: "#080d16",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(BASE_URL)) {
      return { action: "allow" };
    }
    shell.openExternal(url);
    return { action: "deny" };
  });

  mainWindow.loadURL(BASE_URL);
  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    startBackend();
    try {
      await waitForHealth();
    } catch (error) {
      console.error("Backend did not become ready:", error);
    }
    createWindow();
  });

  app.on("before-quit", () => {
    if (backendProcess) {
      backendProcess.kill();
      backendProcess = null;
    }
  });

  app.on("window-all-closed", () => {
    app.quit();
  });
}
