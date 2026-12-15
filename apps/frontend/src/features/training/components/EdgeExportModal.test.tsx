import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { EdgeExportModal } from './EdgeExportModal';

vi.mock('@/services/studioApi', () => ({
  fetchEdgePresets: vi.fn().mockResolvedValue([
    {
      preset_id: 'jetson_orin',
      target_name: 'NVIDIA Jetson Orin / Xavier',
      format: 'engine',
      device: 'cuda:0',
      runtime: 'TensorRT 8.6+',
      package: 'tensorrt',
    },
    {
      preset_id: 'coral_edge_tpu',
      target_name: 'Google Coral Edge TPU',
      format: 'tflite',
      device: 'tpu',
      runtime: 'libedgetpu',
      package: 'pycoral',
    },
  ]),
  exportEdgePreset: vi.fn().mockResolvedValue({
    model_id: 'model-1',
    preset_id: 'jetson_orin',
    target_name: 'NVIDIA Jetson Orin / Xavier',
    format: 'engine',
    readme_md: '# Deploy on Jetson Orin',
    infer_script_py: 'print("run")',
    config: {},
    bundle_status: 'ready',
  }),
}));

describe('EdgeExportModal', () => {
  it('renders presets and export button correctly', async () => {
    render(<EdgeExportModal modelId="model-1" onClose={() => {}} />);
    expect(screen.getByText(/Edge Deployment Preset Generator/i)).toBeInTheDocument();
    expect(await screen.findByText(/NVIDIA Jetson Orin/i)).toBeInTheDocument();
    expect(screen.getByText(/Generate Deployment Bundle/i)).toBeInTheDocument();
  });
});

