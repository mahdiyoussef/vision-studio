import { useEffect, useRef } from 'react';
import type { TrainingMetricPoint } from '@/features/training/api/trainingApi';
import { Activity } from 'lucide-react';

interface LiveMetricChartProps {
  metrics: TrainingMetricPoint[];
  status: string;
}

const series = [
  { key: 'map50', name: 'mAP @ 0.50', color: '#a7e1cc' },
  { key: 'map50_95', name: 'mAP @ 0.50:0.95', color: '#9fbaff' },
] as const;

function formatMetric(value: number | undefined, percent = false) {
  if (value === undefined || !Number.isFinite(value)) return '—';
  return percent ? `${(value * 100).toFixed(1)}%` : value.toFixed(4);
}

function ValidationPlot({ metrics }: Pick<LiveMetricChartProps, 'metrics'>) {
  const element = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = element.current;
    if (!canvas || !window.ResizeObserver) return;
    const context = canvas.getContext('2d');
    if (!context) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width < 120 || height < 100) return;
      const density = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * density);
      canvas.height = Math.round(height * density);
      context.scale(density, density);

      const left = 42;
      const top = 16;
      const right = width - 16;
      const bottom = height - 32;
      const first = metrics[0].epoch;
      const last = metrics[metrics.length - 1].epoch;
      const x = (epoch: number) => first === last ? (left + right) / 2 : left + (epoch - first) / (last - first) * (right - left);
      const y = (value: number) => bottom - Math.max(0, Math.min(value, 1)) * (bottom - top);
      context.font = '11px "IBM Plex Mono", monospace';
      context.textBaseline = 'middle';
      context.strokeStyle = '#2b3a50';
      context.fillStyle = '#a8b8cf';
      context.lineWidth = 1;
      for (const value of [0, .25, .5, .75, 1]) {
        const line = y(value);
        context.beginPath();
        context.moveTo(left, line);
        context.lineTo(right, line);
        context.stroke();
        context.textAlign = 'right';
        context.fillText(`${value * 100}%`, left - 8, line);
      }

      context.textAlign = 'center';
      const ticks = width >= 440 ? 4 : 2;
      const epochs = [...new Set(Array.from({ length: ticks + 1 }, (_, index) => Math.round(first + (last - first) * index / ticks)))];
      for (const epoch of epochs) context.fillText(String(epoch), x(epoch), bottom + 14);

      for (const { key, color } of series) {
        context.strokeStyle = color;
        context.fillStyle = color;
        context.lineWidth = 1.7;
        context.lineJoin = 'round';
        context.beginPath();
        let active = false;
        let latest: TrainingMetricPoint | undefined;
        for (const metric of metrics) {
          const value = metric[key];
          if (!Number.isFinite(value)) {
            active = false;
            continue;
          }
          if (active) context.lineTo(x(metric.epoch), y(value));
          else context.moveTo(x(metric.epoch), y(value));
          active = true;
          latest = metric;
        }
        context.stroke();
        if (latest) {
          context.beginPath();
          context.arc(x(latest.epoch), y(latest[key]), 3, 0, 2 * Math.PI);
          context.fill();
        }
      }
    });
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [metrics]);

  return (
    <figure className="metric-figure">
      <figcaption className="metric-figure-heading">
        <span>Validation mAP by epoch</span>
        <ul aria-label="Chart series">
          {series.map(({ key, name, color }) => (
            <li key={key}><span style={{ backgroundColor: color }} aria-hidden="true" />{name}</li>
          ))}
        </ul>
      </figcaption>
      <canvas ref={element} aria-hidden="true" />
      <p className="sr-only">The epoch table below contains all values from this plot.</p>
    </figure>
  );
}

export function LiveMetricChart({ metrics, status }: LiveMetricChartProps) {
  const latest = metrics[metrics.length - 1];
  return (
    <div data-testid="live-metric-chart-container" className="space-y-4">
      {!latest ? (
        <div className="inspection-empty canvas-well">
          <Activity size={30} aria-hidden="true" />
          <p>{status === 'running' ? 'Waiting for the first epoch' : 'Metrics appear here after a training run begins.'}</p>
        </div>
      ) : (
        <>
          <dl className="metric-values">
            <div><dt>Box loss</dt><dd data-testid="metric-box-loss">{formatMetric(latest.box_loss)}</dd></div>
            <div><dt>Class loss</dt><dd data-testid="metric-cls-loss">{formatMetric(latest.cls_loss)}</dd></div>
            <div><dt>mAP @ 0.50</dt><dd data-testid="metric-map50">{formatMetric(latest.map50, true)}</dd></div>
            <div><dt>mAP @ 0.50:0.95</dt><dd data-testid="metric-map50-95">{formatMetric(latest.map50_95, true)}</dd></div>
          </dl>
          <ValidationPlot metrics={metrics} />
          <div className="metric-table">
            <table>
              <caption className="sr-only">Training metrics by epoch</caption>
              <thead><tr><th scope="col">Epoch</th><th scope="col">Box loss</th><th scope="col">Class loss</th><th scope="col">mAP50</th><th scope="col">mAP50–95</th></tr></thead>
              <tbody>
                {metrics.map((metric) => (
                  <tr key={metric.epoch} data-testid={`metric-row-epoch-${metric.epoch}`}>
                    <th scope="row">{metric.epoch}</th>
                    <td>{formatMetric(metric.box_loss)}</td>
                    <td>{formatMetric(metric.cls_loss)}</td>
                    <td>{formatMetric(metric.map50, true)}</td>
                    <td>{formatMetric(metric.map50_95, true)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
