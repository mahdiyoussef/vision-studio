import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import type { Annotation, MediaAsset, Project } from '@vision-studio/shared-types';
import { Download, MapPin } from 'lucide-react';
import { deleteGeoReference, fetchGeoReferences, saveGeoReference, type GeoBounds, type GeoReference } from '@/features/geoai/api/geoApi';
import { fetchMediaAnnotations, fetchProjectMedia, getMediaFileUrl } from '@/features/media/api/mediaApi';
import { fetchModels, inferStoredMedia, type InferenceResult, type ModelVersion } from '@/services/studioApi';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { GeoMap } from '@/features/geoai/components/GeoMap';
import { RasterImportDialog, RasterMetadataDetails } from '@/features/geoai/components/RasterImportDialog';
import { StacSearchDialog } from '@/features/geoai/components/StacSearchDialog';
import { imageFeatureCollection, projectImageFeatures, type GeoFeature } from '@/features/geoai/components/geoProjection';
import './geoAi.css';

const boundsFields = [
  { key: 'west', min: -180, max: 180 },
  { key: 'south', min: -90, max: 90 },
  { key: 'east', min: -180, max: 180 },
  { key: 'north', min: -90, max: 90 },
] as const;

type ProjectLayers = { media: MediaAsset[]; references: GeoReference[]; models: ModelVersion[] };
const emptyLayers: ProjectLayers = { media: [], references: [], models: [] };
const noFeatures: GeoFeature[] = [];

function boundsText(reference?: GeoReference) {
  return {
    west: String(reference?.west ?? ''),
    south: String(reference?.south ?? ''),
    east: String(reference?.east ?? ''),
    north: String(reference?.north ?? ''),
  };
}

function message(cause: unknown, fallback: string) {
  return cause instanceof Error ? cause.message : fallback;
}

export function GeoAiView({
  project,
  onOpenProject,
  onOpenFeature,
}: {
  project: Project | null;
  onOpenProject: () => void;
  onOpenFeature?: (mediaId: string, annotationId?: string) => void;
}) {
  const [layers, setLayers] = useState<ProjectLayers>();
  const [selectedId, setSelectedId] = useState('');
  const [loadError, setLoadError] = useState('');
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [importMode, setImportMode] = useState<'local' | 'catalog'>();
  const selectAfterImport = useRef<string>();
  const projectId = project?.id;

  useEffect(() => {
    if (!projectId) return;
    const abort = new AbortController();
    Promise.all([fetchProjectMedia(projectId), fetchGeoReferences(projectId, abort.signal), fetchModels(projectId)])
      .then(([media, references, models]) => {
        if (abort.signal.aborted) return;
        const images = media.filter((item) => (item.width ?? 0) > 0 && (item.height ?? 0) > 0);
        setLayers({ media: images, references, models });
        const imported = images.find((item) => item.id === selectAfterImport.current);
        selectAfterImport.current = undefined;
        setSelectedId(imported?.id ?? images.find((image) => references.some((reference) => reference.media_id === image.id))?.id
          ?? images[0]?.id ?? '');
      })
      .catch((cause) => {
        if (!abort.signal.aborted) setLoadError(message(cause, 'The project layers could not load.'));
      });
    return () => abort.abort();
  }, [projectId, loadAttempt]);

  const { media, references, models } = layers ?? emptyLayers;
  const image = media.find((item) => item.id === selectedId);

  function updateReference(mediaId: string, reference?: GeoReference) {
    setLayers((current) => current && {
      ...current,
      references: [...current.references.filter((item) => item.media_id !== mediaId), ...(reference ? [reference] : [])],
    });
  }

  function onRasterImported(id: string) {
    selectAfterImport.current = id;
    setImportMode(undefined);
    setLoadError('');
    setLoadAttempt((current) => current + 1);
  }

  return (
    <div className="workspace-page">
      <WorkspaceHeading title="GeoAI map" description="Place north-up images on the map and compare saved labels with model detections."
        actions={project && (
          <div className="geo-toolbar">
            <button type="button" className="geo-button" onClick={() => setImportMode('local')}>Import georeferenced raster</button>
            <button type="button" className="geo-button" onClick={() => setImportMode('catalog')}>Search imagery catalog</button>
            {image && <label className="geo-field geo-media-select">Project image
            <select className="geo-input" value={image.id} onChange={(event) => setSelectedId(event.target.value)}>
              {media.map((item) => <option key={item.id} value={item.id}>{item.filename}</option>)}
            </select>
            </label>}
          </div>
        )} />
      {project && importMode === 'local' && (
        <RasterImportDialog projectId={project.id} onClose={() => setImportMode(undefined)} onImported={onRasterImported} />
      )}
      {project && importMode === 'catalog' && (
        <StacSearchDialog projectId={project.id} initialBounds={references.find((reference) => reference.media_id === selectedId)}
          onClose={() => setImportMode(undefined)} onImported={onRasterImported} />
      )}
      {loadError && image && (
        <div className="panel mb-3">
          <p className="geo-error" role="alert">{loadError}</p>
          <button className="geo-button mt-2" onClick={() => {
            setLoadError('');
            setLoadAttempt((current) => current + 1);
          }}>Retry project load</button>
        </div>
      )}
      {project && image ? (
        <GeoImageWorkspace key={image.id} project={project} image={image} references={references} models={models}
          onSelect={setSelectedId} onReference={updateReference} onOpenFeature={onOpenFeature} />
      ) : (
        <div className="geo-layout">
          <div className="geo-map-card panel"><GeoMap references={references} features={noFeatures} onSelect={setSelectedId} /></div>
          <section className="panel geo-inspector" aria-label="Project imagery">
            <MapPin size={20} aria-hidden="true" />
            <h2 className="panel-title">Project imagery</h2>
            {loadError ? (
              <>
                <p className="geo-error" role="alert">{loadError}</p>
                <button className="geo-button" onClick={() => { setLoadError(''); setLoadAttempt((current) => current + 1); }}>Retry project load</button>
              </>
            ) : !project ? (
              <>
                <p>Open a project to place its images on the map.</p>
                <button className="geo-button" onClick={onOpenProject}>Open projects</button>
              </>
            ) : layers ? (
              <>
                <p>Import a decoded image in Labeling to get started.</p>
                <button className="geo-button" onClick={onOpenProject}>Open projects</button>
              </>
            ) : <p role="status">Loading project imagery…</p>}
          </section>
        </div>
      )}
    </div>
  );
}

interface ImageWorkspaceProps {
  project: Project;
  image: MediaAsset;
  references: GeoReference[];
  models: ModelVersion[];
  onSelect: (id: string) => void;
  onReference: (id: string, reference?: GeoReference) => void;
  onOpenFeature?: (mediaId: string, annotationId?: string) => void;
}

function GeoImageWorkspace({
  project,
  image,
  references,
  models,
  onSelect,
  onReference,
  onOpenFeature,
}: ImageWorkspaceProps) {
  const placed = references.find((item) => item.media_id === image.id);
  const [bounds, setBounds] = useState(() => boundsText(placed));
  const [annotations, setAnnotations] = useState<Annotation[]>();
  const [annotationError, setAnnotationError] = useState('');
  const [annotationAttempt, setAnnotationAttempt] = useState(0);
  const [placementError, setPlacementError] = useState('');
  const [placementStatus, setPlacementStatus] = useState('');
  const [saving, setSaving] = useState(false);
  const [showImage, setShowImage] = useState(true);
  const [showLabels, setShowLabels] = useState(true);
  const [showPredictions, setShowPredictions] = useState(true);
  const [modelId, setModelId] = useState(models[0]?.id ?? '');
  const [result, setResult] = useState<InferenceResult>();
  const [running, setRunning] = useState(false);
  const [inferenceError, setInferenceError] = useState('');

  useEffect(() => {
    let active = true;
    fetchMediaAnnotations(image.id).then(({ annotations }) => {
      if (active) setAnnotations(annotations);
    }).catch((cause) => {
      if (active) setAnnotationError(message(cause, 'Could not load saved labels.'));
    });
    return () => { active = false; };
  }, [image.id, annotationAttempt]);

  const features = useMemo(() => placed
    ? projectImageFeatures(placed, image.width ?? 0, image.height ?? 0, annotations ?? [], project.classes, result)
    : [], [placed, image.width, image.height, annotations, project.classes, result]);
  const visible = useMemo(() => features.filter(({ properties }) =>
    properties.layer === 'annotation' ? showLabels : showPredictions,
  ), [features, showLabels, showPredictions]);
  const labelCount = features.filter(({ properties }) => properties.layer === 'annotation').length;
  const predictionCount = features.length - labelCount;

  async function placeImage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const coordinates: GeoBounds = {
      west: Number(bounds.west), south: Number(bounds.south), east: Number(bounds.east), north: Number(bounds.north),
    };
    setPlacementError('');
    setPlacementStatus('');
    setSaving(true);
    try {
      const saved = await saveGeoReference(project.id, image.id, coordinates);
      onReference(image.id, saved);
      setPlacementStatus('Image placement saved.');
    } catch (cause) {
      setPlacementError(message(cause, 'The image placement could not be saved.'));
    } finally {
      setSaving(false);
    }
  }

  async function removeImage() {
    setSaving(true);
    setPlacementError('');
    setPlacementStatus('');
    try {
      await deleteGeoReference(project.id, image.id);
      onReference(image.id);
      setBounds(boundsText());
      setPlacementStatus('Image placement removed.');
    } catch (cause) {
      setPlacementError(message(cause, 'The image placement could not be removed.'));
    } finally {
      setSaving(false);
    }
  }

  async function runInference() {
    setRunning(true);
    setInferenceError('');
    setResult(undefined);
    try {
      setResult(await inferStoredMedia(image.id, modelId, modelId === 'demo'));
      setShowPredictions(true);
    } catch (cause) {
      setInferenceError(message(cause, 'Inference failed. Try again.'));
    } finally {
      setRunning(false);
    }
  }

  function exportFeatures() {
    if (!placed) return;
    const blob = new Blob([JSON.stringify(imageFeatureCollection(placed, features), null, 2)], { type: 'application/geo+json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${image.filename.replace(/\.[^.]+$/, '')}.geojson`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  return (
    <div className="geo-layout">
      <div className="panel geo-map-card">
        <div className="geo-layer-bar" role="group" aria-label="Visible map layers">
          <label><input type="checkbox" checked={showImage} disabled={!placed} onChange={(event) => setShowImage(event.target.checked)} /> Imagery</label>
          <label><input type="checkbox" checked={showLabels} disabled={!placed} onChange={(event) => setShowLabels(event.target.checked)} />
            <span className="geo-key geo-label-key" aria-hidden="true" /> Saved labels {placed && annotations && `(${labelCount})`}
          </label>
          <label><input type="checkbox" checked={showPredictions} disabled={!placed || !result} onChange={(event) => setShowPredictions(event.target.checked)} />
            <span className="geo-key geo-prediction-key" aria-hidden="true" /> Predictions {result && `(${predictionCount})`}
          </label>
        </div>
        <GeoMap references={references} selected={placed} imageUrl={placed && showImage ? getMediaFileUrl(image.id) : undefined}
          imageName={image.filename} features={visible} onSelect={onSelect} onFeatureSelect={onOpenFeature} />
      </div>
      <div className="geo-inspector">
        <section className="panel geo-inspector" aria-labelledby="geo-placement-title">
          <h2 id="geo-placement-title" className="panel-title">Image placement</h2>
          <p>Enter the image edges in decimal degrees (WGS84). Use a north-up image aligned to these edges.</p>
          <form onSubmit={placeImage}>
            <div className="geo-bounds">
              {boundsFields.map(({ key, min, max }) => (
                <label className="geo-field geo-coordinate" key={key}>{key}
                  <input className="geo-input" type="number" name={key} step="any" min={min} max={max} required
                    value={bounds[key]} readOnly={saving}
                    onChange={(event) => setBounds({ ...bounds, [key]: event.target.value })} />
                </label>
              ))}
            </div>
            <div className="geo-actions">
              <button className="geo-button geo-primary" type="submit" aria-disabled={saving}>{saving ? 'Saving…' : 'Save placement'}</button>
              {placed && <button className="geo-button" type="button" onClick={removeImage} disabled={saving}>Remove placement</button>}
            </div>
          </form>
          {placementStatus && <p role="status">{placementStatus}</p>}
          {placementError && <p className="geo-error" role="alert">{placementError}</p>}
          {placed?.source_metadata && (
            <details className="geo-feature-list">
              <summary>Raster import metadata</summary>
              <RasterMetadataDetails metadata={placed.source_metadata} />
            </details>
          )}
        </section>
        <section className="panel geo-inspector" aria-labelledby="geo-inference-title">
          <h2 id="geo-inference-title" className="panel-title">GeoAI test</h2>
          <label className="geo-field">Detector
            <select className="geo-input" value={modelId} disabled={running} onChange={(event) => { setModelId(event.target.value); setResult(undefined); setInferenceError(''); }}>
              <option value="">Choose a detector</option>
              {models.map((model) => <option key={model.id} value={model.id}>Model v{model.version}{model.stage ? ` · ${model.stage}` : ''}</option>)}
              <option value="demo">Demo detector</option>
            </select>
          </label>
          {models.length === 0 && <p>Register a trained detector to test a real model. The demo uses generated detections.</p>}
          <div className="geo-actions">
            <button className="geo-button geo-primary" disabled={!placed || !modelId || running} onClick={runInference}>{running ? 'Running…' : 'Run detector'}</button>
            <button className="geo-button" disabled={!placed || !annotations || running} onClick={exportFeatures}><Download size={15} aria-hidden="true" /> Export GeoJSON</button>
          </div>
          {result && <p role="status">{result.execution_mode === 'demo' ? 'Demo' : 'Model'} · {predictionCount} mapped detections{result.detections.length > predictionCount && ` · ${result.detections.length - predictionCount} skipped outside the image`}</p>}
          {inferenceError && <p className="geo-error" role="alert">{inferenceError}</p>}
          {annotationError && <>
            <p className="geo-error" role="alert">{annotationError}</p>
            <button className="geo-button" onClick={() => { setAnnotationError(''); setAnnotationAttempt((value) => value + 1); }}>Retry saved labels</button>
          </>}
          {annotations && placed && annotations.length > labelCount && <p role="status">{annotations.length - labelCount} saved shapes could not be projected.</p>}
          {visible.length > 0 && (
            <details className="geo-feature-list">
              <summary>Visible features ({visible.length})</summary>
              <ul>
                {visible.map(({ id, properties, geometry }) => (
                  <li key={`${properties.layer}-${id}`}>
                    {properties.layer === 'annotation' ? 'Saved label' : properties.execution_mode === 'demo' ? 'Demo prediction' : 'Prediction'}
                    {' · '}{properties.label ?? 'Unlabeled'}{' · '}{properties.shape ?? geometry.type}
                    {properties.confidence !== undefined && ` · ${Math.round(properties.confidence * 100)}%`}
                    {onOpenFeature && properties.media_id && (
                      <button
                        type="button"
                        className="geo-button ml-2"
                        onClick={() => onOpenFeature(properties.media_id, properties.annotation_id)}
                      >
                        Open source
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      </div>
    </div>
  );
}
