import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { describe, it, expect, vi } from 'vitest';
import { CameraManagerModal } from './CameraManagerModal';

vi.mock('@/services/studioApi', () => ({
  listCameras: vi.fn().mockResolvedValue([
    {
      id: 'cam-1',
      project_id: 'proj-1',
      name: 'Workshop Entrance Camera',
      rtsp_url: 'rtsp://192.168.1.50:554/live',
      has_credentials: true,
      last_snapshot_at: null,
      created_at: new Date().toISOString(),
    },
  ]),
  createCamera: vi.fn().mockResolvedValue({ id: 'cam-2' }),
  grabCameraSnapshot: vi.fn().mockResolvedValue({
    camera_id: 'cam-1',
    media_id: 'media-new',
    snapshot_path: '/storage/snap.jpg',
    width: 1280,
    height: 720,
  }),
}));

describe('CameraManagerModal', () => {
  it('renders camera stream list and capture snapshot action', async () => {
    render(<CameraManagerModal projectId="proj-1" onClose={() => {}} />);
    expect(screen.getByText(/RTSP & IP Camera Streams/i)).toBeInTheDocument();
    expect(await screen.findByText(/Workshop Entrance Camera/i)).toBeInTheDocument();
    expect(screen.getByText(/Capture Snapshot/i)).toBeInTheDocument();
  });

  it('returns keyboard focus to the camera launcher after Escape', async () => {
    function CameraLauncher() {
      const [open, setOpen] = useState(false);
      return <>
        <button onClick={() => setOpen(true)}>Manage cameras</button>
        {open && <CameraManagerModal projectId="proj-1" onClose={() => setOpen(false)} />}
      </>;
    }
    render(<CameraLauncher />);
    const launcher = screen.getByRole('button', { name: 'Manage cameras' });
    launcher.focus();
    fireEvent.click(launcher);
    const dialog = await screen.findByRole('dialog', { name: 'RTSP & IP Camera Streams' });
    await screen.findByText('Workshop Entrance Camera');
    expect(dialog).toContainElement(document.activeElement as HTMLElement);
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' });
    await waitFor(() => expect(launcher).toHaveFocus());
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
