import { contextBridge, ipcRenderer } from 'electron';

contextBridge.exposeInMainWorld('electronAPI', {
  platform: process.platform,
  pingBackend: () => ipcRenderer.invoke('ping-backend'),
});
