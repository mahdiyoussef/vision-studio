import { app, BrowserWindow, dialog, ipcMain, shell } from 'electron';
import { existsSync } from 'node:fs';
import { basename, isAbsolute, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { DesktopPreferences } from './desktop-preferences';
import { LocalJsonStore } from './local-json-store';
import { BackendManager, SESSION_HEADER } from './backend-manager';

type LaunchStatus = { phase: 'starting' | 'failed'; message: string };
const recoveryPath = join(app.getAppPath(), 'startup/startup.html');
const recoveryUrl = pathToFileURL(recoveryPath).href;
const displayName = 'Vision Studio';
const originalProfile = app.getPath('userData');
const dataOverride = app.commandLine.getSwitchValue('user-data-dir');
app.setName(displayName);
if (isAbsolute(dataOverride)) {
  app.setPath('userData', dataOverride);
} else if (app.isPackaged) {
  const appData = app.getPath('appData');
  const profile = join(appData, displayName);
  const candidates = [profile, originalProfile, join(appData, '@vision-studio', 'desktop'), join(appData, 'CV Studio')];
  app.setPath('userData', candidates.find((directory) => existsSync(join(directory, 'vision_studio.db'))) ?? profile);
} else {
  app.setPath('userData', originalProfile);
}

let mainWindow: BrowserWindow | null = null;
let backend: BackendManager | undefined;
let drafts: LocalJsonStore | undefined;
let preferences: LocalJsonStore | undefined;
let desktopPreferences: DesktopPreferences | undefined;
let exportDirectory: string | null = null;
let attempt: Promise<void> | undefined;
let status: LaunchStatus = { phase: 'starting', message: 'Starting the local backend…' };
let backendOrigin: string | undefined;
let sessionToken: string | undefined;
let shuttingDown = false;

async function showFailure(message: string) {
  backendOrigin = sessionToken = undefined;
  status = { phase: 'failed', message };
  if (!shuttingDown && mainWindow && !mainWindow.isDestroyed()) {
    await mainWindow.loadFile(recoveryPath);
  }
}

function startup(window: BrowserWindow): Promise<void> {
  if (!attempt) {
    status = { phase: 'starting', message: 'Starting the local backend…' };
    attempt = (async () => {
      try {
        if (!backend) throw new Error('The packaged backend was not configured.');
        const { origin, token } = await backend.start();
        if (shuttingDown || window.isDestroyed() || mainWindow !== window) return;
        backendOrigin = origin;
        sessionToken = token;
        await window.loadURL(origin);
      } catch (error) {
        await backend?.stop();
        await showFailure(error instanceof Error ? error.message : `Could not start ${displayName}.`);
      }
    })().finally(() => { attempt = undefined; });
  }
  return attempt;
}

async function createWindow() {
  const window = new BrowserWindow({
    width: 1360,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    title: displayName,
    backgroundColor: '#191918',
    webPreferences: {
      preload: join(__dirname, 'preload.js'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      partition: 'visionstudio-window',
      additionalArguments: app.isPackaged ? ['--visionstudio-packaged'] : [],
    },
  });
  mainWindow = window;
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.on('closed', () => { if (mainWindow === window) mainWindow = null; });

  if (!app.isPackaged) {
    const target = new URL(process.env.ELECTRON_START_URL || 'http://127.0.0.1:5173');
    if (target.protocol !== 'http:' || !['localhost', '127.0.0.1', '[::1]'].includes(target.hostname)) {
      throw new Error('The development renderer must use a loopback HTTP URL.');
    }
    await window.loadURL(target.href);
    return;
  }

  window.webContents.on('will-navigate', (event, url) => {
    if (url !== recoveryUrl && new URL(url).origin !== backendOrigin) event.preventDefault();
  });
  window.webContents.session.webRequest.onBeforeSendHeaders(
    { urls: ['http://127.0.0.1/*', 'ws://127.0.0.1/*'] },
    (request, callback) => {
      const url = new URL(request.url);
      const httpOrigin = url.origin.replace(/^ws:/, 'http:');
      const headers = { ...request.requestHeaders };
      for (const key of Object.keys(headers)) {
        if (key.toLowerCase() === SESSION_HEADER.toLowerCase()) delete headers[key];
      }
      if (httpOrigin === backendOrigin && sessionToken && request.webContentsId === window.webContents.id) {
        headers[SESSION_HEADER] = sessionToken;
      }
      callback({ requestHeaders: headers });
    },
  );
  const session = window.webContents.session;
  const setDownloadFolder = (_event: Electron.Event, item: Electron.DownloadItem, contents: Electron.WebContents) => {
    if (contents === window.webContents && exportDirectory) {
      item.setSaveDialogOptions({ defaultPath: join(exportDirectory, basename(item.getFilename())) });
    }
  };
  session.on('will-download', setDownloadFolder);
  window.on('closed', () => session.removeListener('will-download', setDownloadFolder));
  await window.loadFile(recoveryPath);
  if (attempt) await attempt;
  if (!window.isDestroyed()) await startup(window);
}

function authorizeRecovery(event: Electron.IpcMainInvokeEvent) {
  if (event.sender !== mainWindow?.webContents || event.senderFrame?.url !== recoveryUrl ||
      event.senderFrame.parent !== null) {
    throw new Error('Recovery controls are only available on the local startup screen.');
  }
}

function authorizeRenderer(event: Electron.IpcMainInvokeEvent) {
  const frame = event.senderFrame;
  if (!backendOrigin || event.sender !== mainWindow?.webContents || !frame ||
      frame.parent !== null || new URL(frame.url).origin !== backendOrigin) {
    throw new Error('Local documents are only available to the local workspace.');
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow?.isMinimized()) mainWindow.restore();
    mainWindow?.focus();
  });
  app.whenReady().then(async () => {
    if (app.isPackaged) {
      const dataDir = app.getPath('userData');
      const imageKey = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
      const draftStore = new LocalJsonStore(join(dataDir, 'annotation-drafts'), imageKey);
      const preferenceStore = new LocalJsonStore(dataDir, /^labeling-shortcuts$/, 32 * 1024);
      preferences = preferenceStore;
      ipcMain.handle('desktop:read-labeling-shortcuts', (event) => {
        authorizeRenderer(event);
        return preferenceStore.read('labeling-shortcuts');
      });
      ipcMain.handle('desktop:write-labeling-shortcuts', (event, contents) => {
        authorizeRenderer(event);
        return preferenceStore.write('labeling-shortcuts', contents);
      });
      drafts = draftStore;
      ipcMain.handle('desktop:read-annotation-draft', (event, mediaId) => {
        authorizeRenderer(event);
        return draftStore.read(mediaId);
      });
      ipcMain.handle('desktop:write-annotation-draft', (event, mediaId, contents) => {
        authorizeRenderer(event);
        return draftStore.write(mediaId, contents);
      });
      const localSettings = new DesktopPreferences(dataDir);
      desktopPreferences = localSettings;
      try {
        exportDirectory = await localSettings.readExportDirectory();
      } catch (error) {
        console.error(error);
      }
      ipcMain.handle('desktop:read-training-device', (event) => {
        authorizeRenderer(event);
        return localSettings.readDevice();
      });
      ipcMain.handle('desktop:write-training-device', (event, device) => {
        authorizeRenderer(event);
        return localSettings.writeDevice(device);
      });
      ipcMain.handle('desktop:read-export-directory', (event) => {
        authorizeRenderer(event);
        return localSettings.readExportDirectory();
      });
      ipcMain.handle('desktop:choose-export-directory', async (event) => {
        authorizeRenderer(event);
        if (!mainWindow) throw new Error('No workspace is open.');
        const selection = await dialog.showOpenDialog(mainWindow, {
          title: 'Choose the default export folder',
          properties: ['openDirectory', 'createDirectory'],
          defaultPath: exportDirectory ?? app.getPath('downloads'),
        });
        if (selection.canceled) return exportDirectory;
        const directory = selection.filePaths[0];
        await localSettings.writeExportDirectory(directory);
        exportDirectory = directory;
        return directory;
      });
      ipcMain.handle('desktop:reset-export-directory', async (event) => {
        authorizeRenderer(event);
        await localSettings.writeExportDirectory(null);
        exportDirectory = null;
      });
      ipcMain.handle('desktop:open-workspace-data', (event) => {
        authorizeRenderer(event);
        return shell.openPath(dataDir);
      });
      const cvatLinks = new LocalJsonStore(join(dataDir, 'cvat-links'), imageKey, 4096);
      ipcMain.handle('desktop:read-cvat-link', (event, projectId) => {
        authorizeRenderer(event);
        return cvatLinks.read(projectId);
      });
      ipcMain.handle('desktop:write-cvat-link', (event, projectId, contents) => {
        authorizeRenderer(event);
        return cvatLinks.write(projectId, contents);
      });
      ipcMain.handle('desktop:open-cvat-job', (event, url: string) => {
        authorizeRenderer(event);
        const target = new URL(url);
        const local = ['localhost', '[::1]'].includes(target.hostname) || /^127(?:\.\d{1,3}){3}$/.test(target.hostname);
        if ((target.protocol !== 'https:' && !(target.protocol === 'http:' && local)) ||
            target.username || target.password || target.search || target.hash ||
            !/\/tasks\/[1-9]\d*\/jobs\/[1-9]\d*$/.test(target.pathname)) {
          throw new Error('Invalid CVAT job URL.');
        }
        return shell.openExternal(target.href);
      });
      const executable = process.platform === 'win32' ? 'visionstudio-api.exe' : 'visionstudio-api';
      backend = new BackendManager({
        executable: join(process.resourcesPath, 'backend', executable),
        args: ['--renderer', join(process.resourcesPath, 'renderer')],
        dataDir,
        onExit: (message) => { void showFailure(message).catch(console.error); },
      });
      ipcMain.handle('desktop:startup-status', (event) => {
        authorizeRecovery(event);
        return status;
      });
      ipcMain.handle('desktop:retry', (event) => {
        authorizeRecovery(event);
        if (mainWindow) void startup(mainWindow).catch(console.error);
      });
      ipcMain.handle('desktop:open-data-folder', (event) => {
        authorizeRecovery(event);
        return shell.openPath(dataDir);
      });
    }
    app.on('activate', () => {
      if (!mainWindow) void createWindow().catch(console.error);
    });
    await createWindow();
  }).catch(console.error);
}

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('before-quit', (event) => {
  if (!backend || shuttingDown) return;
  event.preventDefault();
  shuttingDown = true;
  void Promise.allSettled([backend.stop(), drafts?.flush(), preferences?.flush(), desktopPreferences?.flush()]).finally(() => app.quit());
});
