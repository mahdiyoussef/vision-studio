import { useState } from 'react';
import { importRaster, previewRaster, type RasterInput, type RasterMetadata } from '@/features/geoai/api/geoApi';
import { Button } from '@/shared/components/ui/button';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/shared/components/ui/dialog';

export function RasterMetadataDetails({ metadata }: { metadata: RasterMetadata }) {
  return (
    <dl className="geo-raster-data">
      <div><dt>Source CRS</dt><dd>{metadata.crs}</dd></div>
      <div><dt>Source dimensions</dt><dd>{metadata.original_dimensions.join(' × ')}</dd></div>
      <div><dt>Source pixel size</dt><dd>{metadata.pixel_size.map((value) => value.toPrecision(6)).join(' × ')}</dd></div>
      <div><dt>Georeference</dt><dd>{metadata.georeference === 'world_file' ? 'World file' : 'Embedded affine'}{metadata.rotated && ' · Rotated'}</dd></div>
      <div><dt>Nodata</dt><dd>{metadata.nodata.map((value) => value ?? 'Unset').join(' / ')}</dd></div>
      <div><dt>Display CRS</dt><dd>{metadata.display_crs}</dd></div>
      <div><dt>Source affine</dt><dd className="break-all">{metadata.affine.join(', ')}</dd></div>
      <div><dt>Display affine</dt><dd className="break-all">{metadata.display_affine.join(', ')}</dd></div>
      {metadata.stac && <>
        <div><dt>Catalog item</dt><dd>{metadata.stac.item_id}</dd></div>
        <div><dt>Collection</dt><dd>{metadata.stac.collection}</dd></div>
        <div><dt>Asset</dt><dd>{metadata.stac.asset}</dd></div>
        <div><dt>License</dt><dd>{metadata.stac.license ?? 'Unspecified'}</dd></div>
        <div><dt>Acquired</dt><dd>{metadata.stac.datetime ?? 'Unknown'}</dd></div>
        <div><dt>Retrieved</dt><dd>{new Date(metadata.stac.retrieved_at).toLocaleString()}</dd></div>
      </>}
    </dl>
  );
}

export function RasterImportDialog({ projectId, onClose, onImported }: {
  projectId: string;
  onClose: () => void;
  onImported: (mediaId: string) => void;
}) {
  const [file, setFile] = useState<File>();
  const [worldFile, setWorld] = useState<File>();
  const [epsg, setEpsg] = useState('');
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof previewRaster>>>();
  const [phase, setPhase] = useState<'preview' | 'import'>();
  const [error, setError] = useState('');

  const clearPreview = () => { setPreview(undefined); setError(''); };

  async function run(operation: 'preview' | 'import') {
    if (!file || phase) return;
    const input: RasterInput = { file, worldFile, epsg: epsg.trim() || undefined };
    setPhase(operation);
    setError('');
    try {
      if (operation === 'preview') setPreview(await previewRaster(projectId, input));
      else onImported((await importRaster(projectId, input)).media_id);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The raster could not be processed.');
    } finally {
      setPhase(undefined);
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !phase) onClose(); }}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogTitle>Import georeferenced raster</DialogTitle>
        <DialogDescription>Preview a GeoTIFF or pair an image with its world file and EPSG code.</DialogDescription>
        <fieldset className="grid gap-3" disabled={!!phase}>
          <label className="geo-field">Raster image
            <input type="file" accept=".tif,.tiff,.png,.jpg,.jpeg" onChange={(event) => { setFile(event.target.files?.[0]); clearPreview(); }} />
          </label>
          <label className="geo-field">World file (optional)
            <input type="file" accept=".wld,.tfw,.tfwx,.pgw,.jgw,.jpgw,.pngw" onChange={(event) => { setWorld(event.target.files?.[0]); clearPreview(); }} />
          </label>
          <label className="geo-field">Source CRS code
            <input className="geo-input" maxLength={32} placeholder="EPSG:32629" value={epsg} onChange={(event) => { setEpsg(event.target.value); clearPreview(); }} />
          </label>
        </fieldset>
        {error && <p role="alert" className="geo-error">{error}</p>}
        {phase && <p role="status" className="text-sm text-slate-300">{phase === 'preview' ? 'Preparing WGS84 preview…' : 'Importing reprojected image…'}</p>}
        {preview && (
          <div className="geo-raster-preview">
            <img src={`data:image/png;base64,${preview.preview_png}`} alt="North-up raster preview in WGS84" />
            <div>
              <RasterMetadataDetails metadata={preview.metadata} />
              <p className="mt-2 text-xs text-slate-300">
                Extent W {preview.bounds.west.toFixed(6)} · S {preview.bounds.south.toFixed(6)} · E {preview.bounds.east.toFixed(6)} · N {preview.bounds.north.toFixed(6)}
              </p>
            </div>
          </div>
        )}
        <div className="geo-actions">
          <Button variant="outline" disabled={!file || !!phase} onClick={() => void run('preview')}>Preview raster</Button>
          <Button disabled={!preview || !!phase} onClick={() => void run('import')}>Import reprojected image</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
