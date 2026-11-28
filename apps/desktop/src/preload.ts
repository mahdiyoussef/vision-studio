import { contextBridge, ipcRenderer } from 'electron';

contextBridge.exposeInMainWorld('electronAPI', {
  platform: process.platform,
  sameOriginApi: process.argv.includes('--visionstudio-packaged'),
  readCvatLink: (projectId: string) => ipcRenderer.invoke('desktop:read-cvat-link', projectId),
  writeCvatLink: (projectId: string, value: string) => ipcRenderer.invoke('desktop:write-cvat-link', projectId, value),
  openCvatJob: (url: string) => ipcRenderer.invoke('desktop:open-cvat-job', url),
  readTrainingDevice: () => ipcRenderer.invoke('desktop:read-training-device'),
  writeTrainingDevice: (device: string) => ipcRenderer.invoke('desktop:write-training-device', device),
  readExportDirectory: () => ipcRenderer.invoke('desktop:read-export-directory'),
  chooseExportDirectory: () => ipcRenderer.invoke('desktop:choose-export-directory'),
  resetExportDirectory: () => ipcRenderer.invoke('desktop:reset-export-directory'),
  openWorkspaceData: () => ipcRenderer.invoke('desktop:open-workspace-data'),
  readLabelingShortcuts: () => ipcRenderer.invoke('desktop:read-labeling-shortcuts'),
  writeLabelingShortcuts: (value: string) => ipcRenderer.invoke('desktop:write-labeling-shortcuts', value),
  readAnnotationDraft: (mediaId: string) => ipcRenderer.invoke('desktop:read-annotation-draft', mediaId),
  writeAnnotationDraft: (mediaId: string, value: string | null) => ipcRenderer.invoke('desktop:write-annotation-draft', mediaId, value),
  startupStatus: () => ipcRenderer.invoke('desktop:startup-status'),
  retryStartup: () => ipcRenderer.invoke('desktop:retry'),
  openDataFolder: () => ipcRenderer.invoke('desktop:open-data-folder'),
});
