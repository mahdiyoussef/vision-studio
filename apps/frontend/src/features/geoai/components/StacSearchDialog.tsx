import { useState, type FormEvent } from 'react';
import { importStacRaster, previewStacRaster, searchStac, type GeoBounds, type StacItem, type StacSearch } from '@/features/geoai/api/geoApi';
import { Button } from '@/shared/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/shared/components/ui/dialog';
import { RasterMetadataDetails } from './RasterImportDialog';

const coordinates = [['west', -180, 180], ['south', -90, 90], ['east', -180, 180], ['north', -90, 90]] as const;

export function StacSearchDialog({ projectId, initialBounds, onClose, onImported }: {
  projectId: string;
  initialBounds?: GeoBounds;
  onClose: () => void;
  onImported: (id: string) => void;
}) {
  const [result, setResult] = useState<Awaited<ReturnType<typeof searchStac>>>();
  const [query, setQuery] = useState<StacSearch>();
  const [itemId, setItemId] = useState('');
  const [asset, setAsset] = useState('');
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof previewStacRaster>>>();
  const [busy, setBusy] = useState<'search' | 'preview' | 'import'>();
  const [error, setError] = useState('');
  const item = result?.items.find(({ id }) => id === itemId);

  const select = (next: StacItem | undefined) => {
    setItemId(next?.id ?? '');
    setAsset(next?.assets.find((entry) => entry.key === 'visual')?.key ?? next?.assets[0]?.key ?? '');
    setPreview(undefined);
    setError('');
  };

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const request: StacSearch = {
      collection: String(values.get('collection')).trim(),
      bounds: {
        west: Number(values.get('west')), south: Number(values.get('south')),
        east: Number(values.get('east')), north: Number(values.get('north')),
      },
      start: String(values.get('start')), end: String(values.get('end')), max_cloud: Number(values.get('max-cloud')),
    };
    setResult(undefined);
    select(undefined);
    setBusy('search');
    try {
      const found = await searchStac(projectId, request);
      setQuery(request);
      setResult(found);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The catalog search failed.');
    } finally {
      setBusy(undefined);
    }
  }

  async function readAsset(operation: 'preview' | 'import') {
    if (!item || !asset || !query || busy) return;
    const selection = { collection: item.collection, item_id: item.id, asset, bounds: query.bounds };
    setBusy(operation);
    setError('');
    try {
      if (operation === 'preview') setPreview(await previewStacRaster(projectId, selection));
      else onImported((await importStacRaster(projectId, selection)).media_id);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The cloud raster could not be read.');
    } finally {
      setBusy(undefined);
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose(); }}>
      <DialogContent className="max-w-3xl">
        <DialogTitle>Search satellite and aerial imagery</DialogTitle>
        <DialogDescription>Search the configured STAC catalog by collection, geographic extent, and capture date.</DialogDescription>
        <form onSubmit={search} onChange={() => { setResult(undefined); select(undefined); }} className="grid gap-3">
          <fieldset disabled={!!busy} className="grid gap-3">
            <label className="geo-field">Collection or sensor
              <input className="geo-input" name="collection" list="geo-stac-collections" defaultValue="sentinel-2-l2a" maxLength={200} required />
              <datalist id="geo-stac-collections"><option value="sentinel-2-l2a">Sentinel-2 Level 2A</option><option value="landsat-c2-l2">Landsat Collection 2 Level 2</option></datalist>
            </label>
            <div className="geo-stac-coordinates">
              {coordinates.map(([name, min, max]) => (
                <label className="geo-field geo-coordinate" key={name}>{name}
                  <input className="geo-input" type="number" name={name} defaultValue={initialBounds?.[name]} min={min} max={max} step="any" required />
                </label>
              ))}
            </div>
            <div className="geo-stac-dates">
              <label className="geo-field">Start date<input className="geo-input" type="date" name="start" required /></label>
              <label className="geo-field">End date<input className="geo-input" type="date" name="end" required /></label>
              <label className="geo-field">Max cloud cover (%)<input className="geo-input" type="number" name="max-cloud" min="0" max="100" defaultValue="25" required /></label>
            </div>
          </fieldset>
          <Button type="submit" className="justify-self-start" disabled={!!busy}>Search catalog</Button>
        </form>
        {result && <div className="panel geo-stac-results">
          <p role="status">{result.items.length} matching items{result.more && ' in the first page. Narrow the search for more specific results.'}</p>
          {result.items.length > 0 && <label className="geo-field">Catalog item
            <select className="geo-input" value={itemId} disabled={!!busy} onChange={(event) => select(result.items.find(({ id }) => id === event.target.value))}>
              <option value="">Choose an item</option>
              {result.items.map((entry) => <option key={entry.id} value={entry.id}>{entry.datetime?.slice(0, 10) ?? 'Date unknown'} · {entry.title ?? entry.id} · {entry.cloud === null ? 'Cloud cover unknown' : `${entry.cloud.toFixed(1)}% cloud`}</option>)}
            </select>
          </label>}
          {item && <>
            <p>{item.platform ?? 'Platform unspecified'} · License {item.license ?? 'unspecified'}</p>
            {item.assets.length ? <label className="geo-field">Cloud raster asset
              <select className="geo-input" value={asset} disabled={!!busy} onChange={(event) => { setAsset(event.target.value); setPreview(undefined); setError(''); }}>
                {item.assets.map((entry) => <option key={entry.key} value={entry.key}>{entry.title}</option>)}
              </select>
            </label> : <p>This item has no accessible cloud-optimized raster asset.</p>}
          </>}
          {item && !!item.assets.length && (
            <div className="geo-actions">
              <Button variant="outline" disabled={!!busy} onClick={() => void readAsset('preview')}>Preview selected window</Button>
              <Button disabled={!preview || !!busy} onClick={() => void readAsset('import')}>Import selected window</Button>
            </div>
          )}
          {preview && <div className="geo-raster-preview">
            <img src={`data:image/png;base64,${preview.preview_png}`} alt="Selected satellite raster window" />
            <RasterMetadataDetails metadata={preview.metadata} />
          </div>}
        </div>}
        {busy && <p role="status" className="text-sm text-slate-300">{busy === 'search' ? 'Searching the catalog…' : 'Reading the selected raster window…'}</p>}
        {error && <p role="alert" className="geo-error">{error}</p>}
      </DialogContent>
    </Dialog>
  );
}
