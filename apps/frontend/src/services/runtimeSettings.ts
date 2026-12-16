import { apiFetch, readApiJson } from '@/services/apiClient';

const deviceKey = 'visionstudio.training-device';

function validDevice(device: string): boolean {
  return /^(auto|cpu|cuda:(0|[1-9][0-9]{0,2}))$/.test(device);
}

export async function readTrainingDevice(): Promise<string> {
  const device = localStorage.getItem(deviceKey) ?? 'auto';
  if (!validDevice(device)) throw new Error('The saved training device is invalid. Choose a new default.');
  return device;
}

export async function writeTrainingDevice(device: string): Promise<void> {
  if (!validDevice(device)) throw new Error('Select a valid training device.');
  localStorage.setItem(deviceKey, device);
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
