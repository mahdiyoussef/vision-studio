import { useEffect, useState } from 'react';
import { Cpu, HardDrive } from 'lucide-react';
import type { Project } from '@vision-studio/shared-types';
import { Button } from '@/shared/components/ui/button';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { CvatTaskPanel } from '@/features/settings/components/CvatTaskPanel';
import { ProjectMaintenance } from '@/features/settings/components/ProjectMaintenance';
import { fetchRuntimeDiagnostics, readTrainingDevice, writeTrainingDevice, type RuntimeDiagnostics } from '@/services/runtimeSettings';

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
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    void readTrainingDevice().then((savedDevice) => {
      if (active) setDevice(savedDevice);
    }).catch(() => {
      if (active) setError('The saved training device could not be loaded. Select a device and save again.');
    });
    return () => { active = false; };
  }, []);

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
