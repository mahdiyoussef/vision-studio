import { apiFetch, readApiJson } from './apiClient';

interface DesktopBridge {
  sameOriginApi?: boolean;
  readCvatLink(projectId: string): Promise<string | null>;
  writeCvatLink(projectId: string, value: string): Promise<void>;
  openCvatJob(url: string): Promise<void>;
  readTrainingDevice(): Promise<string>;
  writeTrainingDevice(device: string): Promise<void>;
  readExportDirectory(): Promise<string | null>;
  chooseExportDirectory(): Promise<string | null>;
  resetExportDirectory(): Promise<void>;
  openWorkspaceData(): Promise<string>;
}

export function desktopBridge(): DesktopBridge | undefined {
  const bridge = (window as Window & { electronAPI?: DesktopBridge }).electronAPI;
  return bridge?.sameOriginApi ? bridge : undefined;
}

const deviceKey = 'visionstudio.training-device';

function validDevice(device: string): boolean {
  return /^(auto|cpu|cuda:(0|[1-9][0-9]{0,2}))$/.test(device);
}

export async function readTrainingDevice(): Promise<string> {
  const bridge = desktopBridge();
  const device = bridge ? await bridge.readTrainingDevice() : localStorage.getItem(deviceKey) ?? 'auto';
  if (!validDevice(device)) throw new Error('The saved training device is invalid. Choose a new default.');
  return device;
}

export async function writeTrainingDevice(device: string): Promise<void> {
  if (!validDevice(device)) throw new Error('Select a valid training device.');
  const bridge = desktopBridge();
  if (bridge) await bridge.writeTrainingDevice(device);
  else localStorage.setItem(deviceKey, device);
}

export interface RuntimeDiagnostics {
  python_version: string;
  os: string;
  architecture: string;
  packages: Record<string, string | null>;
  cuda_devices: { index: number; name: string }[];
  accelerator_error: string | null;
  data_directory: string;
  free_bytes: number;
}

export async function fetchRuntimeDiagnostics(signal?: AbortSignal): Promise<RuntimeDiagnostics> {
  const response = await apiFetch(`/system/diagnostics`, { signal });
  return readApiJson(response);
}
