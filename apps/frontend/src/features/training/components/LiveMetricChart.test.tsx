import { render, screen, within } from '@testing-library/react';
import { expect, it } from 'vitest';
import type { TrainingMetricPoint } from '@/features/training/api/trainingApi';
import { LiveMetricChart } from './LiveMetricChart';

const metrics: TrainingMetricPoint[] = [
  { epoch: 1, box_loss: 0.382, cls_loss: 0.671, dfl_loss: 0.4, map50: 0.65, map50_95: 0.42 },
  { epoch: 2, box_loss: 0.29, cls_loss: 0.42, dfl_loss: 0.27, map50: 0.81, map50_95: 0.72 },
];

it('presents the latest metrics and a readable table of all chart data', () => {
  render(<LiveMetricChart metrics={metrics} status="running" />);
  expect(screen.getByTestId('metric-map50-95')).toHaveTextContent('72.0%');
  const table = screen.getByRole('table', { name: 'Training metrics by epoch' });
  expect(within(table).getAllByRole('row')).toHaveLength(3);
  expect(within(screen.getByTestId('metric-row-epoch-1')).getByText('0.3820')).toBeVisible();
});
