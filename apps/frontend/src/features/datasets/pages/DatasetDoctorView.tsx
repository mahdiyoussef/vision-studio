import { useEffect, useState } from 'react';
import { advanceDatasetDoctorScan, fetchDatasetDoctor, fetchFrozenManifest, mergeCaptureGroups, resetDatasetDoctorScan, type DoctorImage, type DoctorReport } from '@/features/datasets/api/datasetDoctorApi';
import { getMediaThumbnailUrl } from '@/features/media/api/mediaApi';
import { createDatasetVersion } from '@/services/studioApi';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { Button } from '@/shared/components/ui/button';
import { downloadJson } from '@/shared/lib/downloadJson';
import './dataset-doctor.css';

interface Props {
  projectId?: string;
  onOpenProjects: () => void;
  onOpenImage: (id: string) => void;
}

const reasonNames = { visual: 'Visually similar', group: 'Shared capture group', exact: 'Identical image bytes' };
const splitNames = { train: 'Training', val: 'Validation', holdout: 'Reserved holdout' };

function ImageComparison({ image, onOpenImage }: { image: DoctorImage; onOpenImage: Props['onOpenImage'] }) {
  const [unavailable, setUnavailable] = useState(false);
  return (
    <figure className="doctor-image">
      {unavailable ? <div className="doctor-thumbnail">Preview unavailable</div> : (
        <img className="doctor-thumbnail" src={getMediaThumbnailUrl(image.id)} alt={`Preview of ${image.filename}`}
          loading="lazy" onError={() => setUnavailable(true)} />
      )}
      <figcaption>
        <button className="doctor-link" type="button" onClick={() => onOpenImage(image.id)}>{image.filename}</button>
        <span>{image.split ? splitNames[image.split] : 'Outside latest snapshot'}</span>
        <span>{image.capture_group ?? 'No capture group'}</span>
      </figcaption>
    </figure>
  );
}

export function DatasetDoctorView({ projectId, onOpenProjects, onOpenImage }: Props) {
  const [report, setReport] = useState<DoctorReport>();
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<'all' | 'leakage'>('all');
  const [fullScanning, setFullScanning] = useState(false);

  useEffect(() => {
    if (!projectId) return;
    const abort = new AbortController();
    setLoading(true);
    fetchDatasetDoctor(projectId, abort.signal).then((value) => {
      if (!abort.signal.aborted) setReport(value);
    }).catch((cause: unknown) => {
      if (!abort.signal.aborted) setError(cause instanceof Error ? cause.message : 'Could not scan this dataset.');
    }).finally(() => {
      if (!abort.signal.aborted) setLoading(false);
    });
    return () => abort.abort();
  }, [projectId, refresh]);

  async function action(operation: () => Promise<void>) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await operation();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update the dataset.');
    } finally {
      setBusy(false);
    }
  }

  async function runFullScan() {
    if (!projectId || fullScanning) return;
    setFullScanning(true);
    setError('');
    setNotice('');
    try {
      let next = await resetDatasetDoctorScan(projectId);
      while (next.scan?.status !== 'completed') {
        next = await advanceDatasetDoctorScan(projectId);
        setReport(next);
      }
      setReport(next);
      setNotice(`Full scan completed across ${next.image_count} images.`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The full scan was interrupted. Retry to resume.');
    } finally {
      setFullScanning(false);
    }
  }

  const images = new Map(report?.images.map((image) => [image.id, image]));
  const pairs = report?.pairs.filter((pair) => filter === 'all' || pair.leakage) ?? [];

  return (
    <section className="workspace-page">
      <WorkspaceHeading title="Dataset doctor" description="Review missing labels and similar images before freezing a dataset split."
        actions={projectId && <Button variant="outline" disabled={busy || loading} onClick={() => {
          setError(''); setRefresh((value) => value + 1);
        }}>Refresh scan</Button>} />
      {!projectId && <Button onClick={onOpenProjects}>Open projects</Button>}
      {loading && <p role="status" className="doctor-status">Scanning project imagery…</p>}
      {projectId && <div className="mb-3 flex items-center gap-2">
        {fullScanning
          ? <Button size="sm" variant="outline" disabled>Scanning saved batches…</Button>
          : <Button size="sm" variant="outline" disabled={busy || loading} onClick={() => void runFullScan()}>Run full resumable scan</Button>}
        {report?.scan && <span role="status" className="text-xs text-slate-300">
          Saved scan: {report.scan.status === 'completed' ? 'complete' : `${report.scan.cursor} of ${report.scan.image_count} checked`}
        </span>}
      </div>}
      {notice && <p role="status" className="doctor-status">{notice}</p>}
      {error && <p role="alert" className="text-sm text-rose-300 mb-3">{error}</p>}
      {report && projectId && (
        <div className="doctor-layout">
          <div className="panel doctor-pairs">
            <div className="doctor-section-heading">
              <div>
                <h2 className="panel-title">Image pairs</h2>
                <p>{report.pair_count} candidates · {report.leakage_count} across splits · {report.scanned} of {report.image_count} images visually checked</p>
              </div>
              <label>Show <select className="recipe-select" value={filter} onChange={(event) => setFilter(event.target.value === 'leakage' ? 'leakage' : 'all')}>
                <option value="all">All candidates</option>
                <option value="leakage">Split leakage</option>
              </select></label>
            </div>
            {!pairs.length && <p className="doctor-status">No pairs matched this view.</p>}
            {report.pairs.length < report.pair_count && <p className="doctor-status">Showing the first {report.pairs.length} pairs. Cross-split candidates appear first.</p>}
            {pairs.map((pair) => {
              const first = images.get(pair.a);
              const second = images.get(pair.b);
              if (!first || !second) return null;
              const grouped = !!first.capture_group && first.capture_group.toLowerCase() === second.capture_group?.toLowerCase();
              return (
                <article className="doctor-pair" key={pair.a + pair.b}>
                  <p className={pair.leakage ? 'text-amber-300' : undefined}>
                    {pair.leakage && 'Across splits · '}{pair.reasons.map((reason) => reasonNames[reason]).join(' · ')}
                    {pair.distance !== null && ` · dHash distance ${pair.distance}`}
                  </p>
                  <div className="doctor-comparison">
                    <ImageComparison image={first} onOpenImage={onOpenImage} />
                    <ImageComparison image={second} onOpenImage={onOpenImage} />
                  </div>
                  {grouped ? <p className="text-slate-400">Grouped for the next snapshot.</p> : (
                    <Button size="sm" variant="outline" disabled={busy || loading}
                      aria-label={`Merge capture groups for ${first.filename} and ${second.filename}`}
                      onClick={() => void action(async () => {
                        const result = await mergeCaptureGroups(projectId, first, second);
                        setNotice(`Saved capture group ${result.capture_group} for ${result.image_count} images.`);
                        setRefresh((value) => value + 1);
                      })}>Merge capture groups</Button>
                  )}
                </article>
              );
            })}
          </div>
          <div className="doctor-sidebar">
            <section className="panel" aria-labelledby="doctor-split-title">
              <h2 id="doctor-split-title" className="panel-title">Split audit</h2>
              <p>{report.version ? `Dataset v${report.version.number}` : 'Create a dataset snapshot to audit split leakage.'}</p>
              <p>Capture group changes apply when you create a new snapshot. Training runs keep their original dataset versions.</p>
              <Button size="sm" disabled={busy || loading || !report.image_count} onClick={() => void action(async () => {
                const version = await createDatasetVersion(
                  projectId, 'Dataset doctor review', report.version?.train_ratio, report.version?.holdout_ratio,
                );
                setNotice(`Dataset v${version.version} is available for review and training.`);
                setRefresh((value) => value + 1);
              })}>Create snapshot</Button>
              {report.version && <Button size="sm" variant="outline" disabled={busy || loading} onClick={() => {
                const version = report.version!;
                void action(async () => downloadJson(await fetchFrozenManifest(version.id), `dataset-v${version.number}.json`));
              }}>Download manifest</Button>}
            </section>
            <section className="panel" aria-labelledby="doctor-missing-title">
              <h2 id="doctor-missing-title" className="panel-title">Missing labels ({report.missing_count})</h2>
              {report.missing.length ? <ul>{report.missing.map((id) => (
                <li key={id}><button className="doctor-link" type="button" onClick={() => onOpenImage(id)}>{images.get(id)?.filename ?? id}</button></li>
              ))}</ul> : <p>Every image has saved labels or was marked completed.</p>}
            </section>
            {!!report.class_counts.length && <section className="panel" aria-labelledby="doctor-class-title">
              <h2 id="doctor-class-title" className="panel-title">Class balance</h2>
              <dl>{report.class_counts.map(({ label, count }) => (
                <div key={label}><dt>{label}</dt><dd className={count === 0 ? 'text-amber-300' : undefined}>{count}</dd></div>
              ))}</dl>
            </section>}
          </div>
        </div>
      )}
    </section>
  );
}
