import { useEffect, useState } from 'react';
import { Cpu, FolderOpen, HardDrive } from 'lucide-react';
import type { Project } from '@vision-studio/shared-types';
import { Button } from '@/components/ui/button';
import { WorkspaceHeading } from '@/components/WorkspaceHeading';
import { CvatTaskPanel } from '@/components/settings/CvatTaskPanel';
import { ProjectMaintenance } from '@/components/settings/ProjectMaintenance';
import { desktopBridge, fetchRuntimeDiagnostics, readTrainingDevice, writeTrainingDevice, type RuntimeDiagnostics } from '@/api/desktopSettings';

interface Props {
  project: Project | null;
  onProjectChange: (project: Project) => void;
  onTrainingDeviceChange: (device: string) => void;
  onOpenImage?: (id: string) => void;
}

export function SettingsView({ project, onProjectChange, onTrainingDeviceChange, onOpenImage }: Props) {
  const [runtime, setRuntime] = useState<RuntimeDiagnostics>();
  const [runtimeError, setRuntimeError] = useState('');
  const [diagnosticRefresh, setDiagnosticRefresh] = useState(0);
  const [device, setDevice] = useState('auto');
  const [directory, setDirectory] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const bridge = desktopBridge();

  useEffect(() => {
    let active = true;
    void Promise.allSettled([readTrainingDevice(), bridge?.readExportDirectory()]).then(([savedDevice, savedPath]) => {
      if (!active) return;
      if (savedDevice.status === 'fulfilled') setDevice(savedDevice.value);
      else setError('The saved training device could not be loaded. Select a device and save again.');
      if (savedPath.status === 'fulfilled') setDirectory(savedPath.value ?? null);
      else setError('The saved export folder could not be loaded.');
    });
    return () => { active = false; };
  }, [bridge]);

  useEffect(() => {
    const controller = new AbortController();
    setRuntimeError('');
    fetchRuntimeDiagnostics(controller.signal).then(setRuntime).catch(() => {
      if (!controller.signal.aborted) setRuntimeError('Could not load backend diagnostics.');
    });
    return () => controller.abort();
  }, [diagnosticRefresh]);

  const save = async (operation: () => Promise<string>) => {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      setNotice(await operation());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save the setting.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="workspace-page">
      <WorkspaceHeading title="Settings" description="Manage the local runtime, workspace storage, label classes, and CVAT connections." />
      <div className="settings-grid">
        <div className="space-y-4">
          <section aria-labelledby="runtime-settings-title" className="panel space-y-4">
            <div className="flex items-center justify-between gap-3">
              <h2 id="runtime-settings-title" className="panel-title flex items-center gap-2"><Cpu size={16} aria-hidden="true" /> Backend runtime</h2>
              <Button size="sm" variant="ghost" onClick={() => setDiagnosticRefresh((value) => value + 1)}>Refresh diagnostics</Button>
            </div>
            {runtimeError && <p role="alert" className="text-xs text-rose-300">{runtimeError}</p>}
            {runtime ? (
              <dl className="runtime-details">
                <div className="flex justify-between gap-2"><dt>Python</dt><dd>{runtime.python_version} · {runtime.os} {runtime.architecture}</dd></div>
                {Object.entries(runtime.packages).map(([name, version]) => (
                  <div key={name} className="flex justify-between gap-2"><dt>{name}</dt><dd>{version ?? 'Unavailable'}</dd></div>
                ))}
                <div className="flex justify-between gap-2"><dt>CUDA</dt><dd>{runtime.cuda_devices.map((gpu) => gpu.name).join(', ') || (runtime.accelerator_error ? 'Probe failed' : 'No device detected')}</dd></div>
              </dl>
            ) : !runtimeError && <p role="status" className="text-xs text-slate-400">Checking the runtime…</p>}
            <form onSubmit={(event) => {
              event.preventDefault();
              void save(async () => {
                await writeTrainingDevice(device);
                onTrainingDeviceChange(device);
                return 'Training device saved.';
              });
            }} className="space-y-2 border-t border-slate-800 pt-3">
              <label className="block text-xs text-slate-300">Default training device
                <select className="ml-2 rounded border border-slate-700 bg-slate-950 p-2" value={device} onChange={(event) => setDevice(event.target.value)} disabled={busy}>
                  <option value="auto">Automatic</option>
                  <option value="cpu">CPU</option>
                  {runtime?.cuda_devices.map((gpu) => <option key={gpu.index} value={`cuda:${gpu.index}`}>{gpu.name} (CUDA {gpu.index})</option>)}
                  {device.startsWith('cuda:') && !runtime?.cuda_devices.some((gpu) => `cuda:${gpu.index}` === device) && (
                    <option value={device}>{device.toUpperCase()} · Saved device unavailable</option>
                  )}
                </select>
              </label>
              <p className="text-xs text-slate-400">Used in the YAML of new training runs.</p>
              <Button size="sm" variant="outline" type="submit" disabled={busy}>Save device preference</Button>
            </form>
          </section>

          <section aria-labelledby="storage-settings-title" className="panel space-y-3">
            <h2 id="storage-settings-title" className="panel-title flex items-center gap-2"><HardDrive size={16} aria-hidden="true" /> Workspace storage</h2>
            {runtime && (
              <div className="space-y-1 text-xs text-slate-300">
                <p className="break-all font-mono">{runtime.data_directory}</p>
                <p>{(runtime.free_bytes / 1024 ** 3).toFixed(1)} GiB free on the data volume</p>
              </div>
            )}
            {bridge && (
              <div className="space-y-3">
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => void save(async () => {
                  const message = await bridge.openWorkspaceData();
                  if (message) throw new Error(message);
                  return 'Workspace folder opened.';
                })}><FolderOpen size={14} className="mr-2" aria-hidden /> Open workspace folder</Button>
                <div className="space-y-1 border-t border-slate-800 pt-3 text-xs">
                  <p className="font-medium">Default export folder</p>
                  <p className="break-all text-slate-300">{directory ?? 'System default'}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => void save(async () => {
                    const next = await bridge.chooseExportDirectory();
                    setDirectory(next);
                    return next === directory ? '' : 'Export folder saved.';
                  })}>Choose export folder</Button>
                  {directory && <Button size="sm" variant="ghost" disabled={busy} onClick={() => void save(async () => {
                    await bridge.resetExportDirectory();
                    setDirectory(null);
                    return 'System export folder restored.';
                  })}>Use system default</Button>}
                </div>
              </div>
            )}
          </section>
          {notice && <p role="status" className="text-xs text-emerald-300">{notice}</p>}
          {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
        </div>
        {project
          ? <div className="space-y-4" key={project.id}>
            <ProjectMaintenance project={project} onChange={onProjectChange} />
            {onOpenImage && <CvatTaskPanel project={project} onOpenImage={onOpenImage} />}
          </div>
          : <p className="rounded-lg border border-slate-800 bg-slate-900 p-5 text-sm text-slate-300">Open a project to manage its details and labels.</p>}
      </div>
    </div>
  );
}
