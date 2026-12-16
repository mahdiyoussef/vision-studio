import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import type { GeoJsonObject } from 'geojson';
import type { GeoReference } from '@/features/geoai/api/geoApi';
import { footprint, type GeoFeature } from '../lib/geoProjection';
import 'leaflet/dist/leaflet.css';

interface GeoMapProps {
  references: GeoReference[];
  selected?: GeoReference;
  imageUrl?: string;
  imageName?: string;
  features: GeoFeature[];
  onSelect: (id: string) => void;
  onFeatureSelect?: (mediaId: string, annotationId?: string) => void;
}

const colors = {
  footprint: '#deba83',
  annotation: '#76e0c2',
  prediction: '#ffd084',
};

function leafletBounds(reference: GeoReference): L.LatLngBoundsExpression {
  return [[reference.south, reference.west], [reference.north, reference.east]];
}

export function GeoMap({ references, selected, imageUrl, imageName, features, onSelect, onFeatureSelect }: GeoMapProps) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map>();
  const data = useRef<L.LayerGroup>();
  const [basemapError, setBasemapError] = useState(false);
  const [failedImage, setFailedImage] = useState<string>();

  useEffect(() => {
    if (!container.current) return;
    const view = L.map(container.current, {
      crs: L.CRS.EPSG4326, zoomControl: true, scrollWheelZoom: false,
      minZoom: 0, maxZoom: 24, maxBounds: [[-90, -180], [90, 180]], maxBoundsViscosity: 1,
      zoomAnimation: false, keyboard: true,
    }).setView([24, 0], 1);
    map.current = view;
    L.control.scale({ imperial: false }).addTo(view);
    view.attributionControl.addAttribution('Land by Natural Earth');
    view.createPane('land').style.zIndex = '220';
    view.createPane('imagery').style.zIndex = '350';
    data.current = L.layerGroup().addTo(view);
    const abort = new AbortController();
    fetch(`${import.meta.env.BASE_URL}geo/ne_110m_land.geojson`, { signal: abort.signal })
      .then((response) => {
        if (!response.ok) throw new Error('Basemap unavailable');
        return response.json() as Promise<GeoJsonObject>;
      })
      .then((land) => {
        if (abort.signal.aborted) return;
        L.geoJSON(land, {
          pane: 'land', interactive: false,
          style: { color: '#646a5d', weight: 0.8, fillColor: '#333b34', fillOpacity: 1 },
        }).addTo(view);
      })
      .catch(() => { if (!abort.signal.aborted) setBasemapError(true); });
    const resize = new ResizeObserver(() => view.invalidateSize({ pan: false }));
    resize.observe(container.current);
    return () => {
      abort.abort();
      resize.disconnect();
      view.remove();
      map.current = undefined;
      data.current = undefined;
    };
  }, []);

  useEffect(() => {
    const layers = data.current;
    if (!layers) return;
    layers.clearLayers();
    if (selected && imageUrl) {
      L.imageOverlay(imageUrl, leafletBounds(selected), { alt: imageName, pane: 'imagery' })
        .on('load', () => setFailedImage((current) => current === imageUrl ? undefined : current))
        .on('error', () => setFailedImage(imageUrl))
        .addTo(layers);
    }
    L.geoJSON(references.map(footprint), {
      style: (feature) => ({
        color: colors.footprint, dashArray: '5 4', weight: 2,
        fillOpacity: feature?.id === selected?.media_id ? 0 : 0.15,
      }),
      onEachFeature: (feature, layer) => layer.on('click', () => onSelect(feature.properties.media_id)),
    }).addTo(layers);
    L.geoJSON(features, {
      style: (feature) => ({
        color: feature?.properties.layer === 'prediction' ? colors.prediction : colors.annotation,
        weight: 2, fillOpacity: 0.14,
        dashArray: feature?.properties.layer === 'prediction' ? '4 3' : undefined,
      }),
      pointToLayer: (_, point) => L.circleMarker(point, { radius: 4, fillOpacity: 0.9 }),
      onEachFeature: (feature, layer) => {
        layer.on('click', () => {
          if (onFeatureSelect) {
            onFeatureSelect(feature.properties.media_id, feature.properties.annotation_id);
          }
        });
        const label = document.createElement('span');
        const { layer: kind, shape, label: name, confidence, execution_mode: mode } = feature.properties;
        label.textContent = kind === 'prediction'
          ? `${mode === 'demo' ? 'Demo prediction' : 'Prediction'} · ${name} · ${Math.round(confidence * 100)}%`
          : `${name ?? 'Annotation'} · ${shape}`;
        layer.bindTooltip(label);
      },
    }).addTo(layers);
  }, [references, selected, imageUrl, imageName, features, onSelect, onFeatureSelect]);

  useEffect(() => {
    if (selected) map.current?.fitBounds(leafletBounds(selected), { padding: [38, 38], maxZoom: 22 });
  }, [selected]);

  return (
    <>
      <div className="geo-map" ref={container} tabIndex={0} role="region" aria-label="GeoAI map" aria-describedby="geo-map-keys" />
      <div className="geo-map-footer">
        <span id="geo-map-keys">Focus the map. Use arrow keys to pan and + or − to zoom.</span>
        {selected && <button type="button" className="geo-fit" onClick={() => {
          map.current?.fitBounds(leafletBounds(selected), { padding: [38, 38], maxZoom: 22 });
        }}>Fit selected image</button>}
      </div>
      {basemapError && <p className="geo-error" role="alert">The offline coastline layer could not load. Image and vector layers are still available.</p>}
      {imageUrl && failedImage === imageUrl && <p className="geo-error" role="alert">The image could not load. Check the source image in Labeling.</p>}
    </>
  );
}
