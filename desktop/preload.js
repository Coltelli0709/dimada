const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("tlsimDesktop", {
  save: (name, bytes) => ipcRenderer.invoke("save-export", name, bytes)
});
