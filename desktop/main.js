"use strict";
const { app, BrowserWindow, dialog, ipcMain, protocol } = require("electron");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const path = require("node:path");
const fs = require("node:fs/promises");

const home = "tlsim://workbench/";
let backend;
let win;
let quitting = false;
let lastFolder;

// A stable origin keeps preferences across launches even when the Python port changes.
protocol.registerSchemesAsPrivileged([{
  scheme: "tlsim",
  privileges: { standard: true, secure: true, supportFetchAPI: true }
}]);

function startServer() {
  return new Promise((resolve, reject) => {
    const root = path.join(process.resourcesPath, "backend");
    backend = spawn(path.join(root, "python.exe"), ["-I", "-B", "-X", "utf8", "backend.py"], {
      cwd: root, windowsHide: true, stdio: ["pipe", "pipe", "pipe"]
    });
    let errors = "";
    backend.stderr.setEncoding("utf8").on("data", data => { errors = (errors + data).slice(-1500); });
    const timer = setTimeout(() => reject(new Error("本地服务启动超时")), 15000);
    backend.once("error", reject);
    backend.once("exit", code => {
      clearTimeout(timer);
      if (quitting) return;
      const error = new Error(errors || "本地服务已停止，退出码 " + code);
      if (win) fail(error);
      else reject(error);
    });
    createInterface({ input: backend.stdout }).once("line", line => {
      clearTimeout(timer);
      if (!/^\d{1,5}$/.test(line)) return reject(new Error("无法读取本地服务端口"));
      resolve("http://127.0.0.1:" + line);
    });
  });
}

function fail(error) {
  if (quitting) return;
  quitting = true;
  dialog.showErrorBox("TL仿真工坊", error.message);
  app.quit();
}

async function saveExport(event, name, bytes) {
  if (event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame ||
      !event.senderFrame.url.startsWith(home) || typeof name !== "string" ||
      !(bytes instanceof Uint8Array) || bytes.length > 16 * 1024 * 1024) {
    throw new Error("无效的导出请求");
  }
  const ext = path.extname(name).slice(1).toLowerCase();
  if (!["bin", "coe"].includes(ext)) throw new Error("不支持的导出格式");
  const suggested = path.basename(name).replace(/[<>:"|?*]/g, "_");
  const result = await dialog.showSaveDialog(win, {
    title: ext === "coe" ? "导出 COE 文件" : "保存仿真镜像",
    defaultPath: path.join(lastFolder || app.getPath("downloads"), suggested),
    filters: [{ name: ext === "coe" ? "COE 初始化文件" : "BIN 仿真镜像", extensions: [ext] }],
    properties: ["showOverwriteConfirmation"]
  });
  if (result.canceled || !result.filePath) return null;
  const target = result.filePath;
  if (path.extname(target).toLowerCase() !== "." + ext) {
    throw new Error("请使用 ." + ext + " 文件扩展名");
  }
  await fs.writeFile(target, bytes);
  lastFolder = path.dirname(target);
  return { name: path.basename(target), path: target };
}

async function openWorkbench() {
  const base = await startServer();
  protocol.handle("tlsim", async request => {
    const url = new URL(request.url);
    if (url.host !== "workbench" || !["GET", "POST"].includes(request.method)) {
      return new Response(null, { status: 403 });
    }
    const options = { method: request.method };
    if (request.method === "POST") options.body = await request.arrayBuffer();
    const response = await fetch(base + url.pathname + url.search, options);
    const headers = new Headers(response.headers);
    headers.set("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'");
    return new Response(response.body, { status: response.status, headers });
  });
  ipcMain.handle("save-export", saveExport);
  win = new BrowserWindow({
    title: "TL仿真工坊", width: 1360, height: 920, minWidth: 760, minHeight: 540,
    backgroundColor: "#0a0e14", autoHideMenuBar: true, show: false,
    icon: path.join(__dirname, "workbench.ico"),
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true, sandbox: true, nodeIntegration: false
    }
  });
  win.removeMenu();
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", event => event.preventDefault());
  win.once("ready-to-show", () => win.show());
  await win.loadURL(home);
}

app.on("before-quit", () => {
  quitting = true;
  backend?.stdin.end();
});
app.on("window-all-closed", () => app.quit());
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => {
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.show();
    win.focus();
  });
  app.whenReady().then(openWorkbench).catch(fail);
}
