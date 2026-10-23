import React, { useState, useEffect } from 'react';
import { Video, X, Plus, Camera, CheckCircle, AlertCircle, RefreshCw } from 'lucide-react';
import { listCameras, createCamera, grabCameraSnapshot, CameraModel } from '../../api/studioApi';

interface CameraManagerModalProps {
  projectId: string;
  onClose: () => void;
  onSnapshotCaptured?: (mediaId: string) => void;
}

export const CameraManagerModal: React.FC<CameraManagerModalProps> = ({
  projectId,
  onClose,
  onSnapshotCaptured,
}) => {
  const [cameras, setCameras] = useState<CameraModel[]>([]);
  const [loading, setLoading] = useState(false);
  const [capturingId, setCapturingId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // New camera form state
  const [isAdding, setIsAdding] = useState(false);
  const [name, setName] = useState('');
  const [rtspUrl, setRtspUrl] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');

  const loadCameras = async () => {
    setLoading(true);
    try {
      const data = await listCameras(projectId);
      setCameras(data);
    } catch (err: any) {
      setError(err.message || 'Failed to load cameras');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCameras();
  }, [projectId]);

  const handleAddCamera = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await createCamera(projectId, {
        name,
        rtsp_url: rtspUrl,
        username: username || undefined,
        password: password || undefined,
      });
      setName('');
      setRtspUrl('');
      setUsername('');
      setPassword('');
      setIsAdding(false);
      await loadCameras();
    } catch (err: any) {
      setError(err.message || 'Failed to add camera');
    }
  };

  const handleCapture = async (cameraId: string) => {
    setCapturingId(cameraId);
    setMessage(null);
    setError(null);
    try {
      const res = await grabCameraSnapshot(cameraId);
      setMessage(`Snapshot captured successfully (Resolution: ${res.width}×${res.height})! Ingested to project media.`);
      if (onSnapshotCaptured) {
        onSnapshotCaptured(res.media_id);
      }
      await loadCameras();
    } catch (err: any) {
      setError(err.message || 'Failed to capture snapshot from camera');
    } finally {
      setCapturingId(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="bg-slate-900 border border-slate-700 rounded-xl max-w-3xl w-full p-6 shadow-2xl flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Video className="w-5 h-5 text-sky-400" />
            <h2 className="text-lg font-semibold text-white">RTSP & IP Camera Streams</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-white"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto py-4 space-y-4">
          {message && (
            <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs flex items-center gap-2">
              <CheckCircle className="w-4 h-4 flex-shrink-0" />
              <span>{message}</span>
            </div>
          )}

          {error && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Action Header */}
          <div className="flex items-center justify-between">
            <span className="text-xs text-slate-400">
              {loading ? 'Refreshing streams...' : `${cameras.length} camera${cameras.length === 1 ? '' : 's'} configured`}
            </span>
            <button
              onClick={() => setIsAdding(!isAdding)}
              className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-medium flex items-center gap-1.5 transition-colors"
            >
              <Plus className="w-3.5 h-3.5" />
              {isAdding ? 'Cancel' : 'Add RTSP Camera'}
            </button>
          </div>

          {/* Add Camera Form */}
          {isAdding && (
            <form onSubmit={handleAddCamera} className="p-4 rounded-xl border border-slate-800 bg-slate-950/60 space-y-3">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs text-slate-400 block mb-1">Camera Name</label>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g. Workshop Entrance"
                    className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500"
                  />
                </div>
                <div>
                  <label className="text-xs text-slate-400 block mb-1">Stream URL (RTSP / HTTP)</label>
                  <input
                    type="text"
                    required
                    value={rtspUrl}
                    onChange={(e) => setRtspUrl(e.target.value)}
                    placeholder="rtsp://192.168.1.50:554/live/ch0"
                    className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs text-slate-400 block mb-1">Username (Optional)</label>
                  <input
                    type="text"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="admin"
                    className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500"
                  />
                </div>
                <div>
                  <label className="text-xs text-slate-400 block mb-1">Password (Encrypted at rest)</label>
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500"
                  />
                </div>
              </div>

              <div className="flex justify-end pt-2">
                <button
                  type="submit"
                  className="px-4 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-medium"
                >
                  Save Camera
                </button>
              </div>
            </form>
          )}

          {/* Camera List */}
          <div className="space-y-2">
            {cameras.map((camera) => (
              <div
                key={camera.id}
                className="p-3 rounded-xl border border-slate-800 bg-slate-800/40 flex items-center justify-between"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                    <span className="text-sm font-semibold text-white">{camera.name}</span>
                    {camera.has_credentials && (
                      <span className="text-[10px] bg-slate-800 text-slate-400 px-2 py-0.5 rounded border border-slate-700">
                        Auth Protected
                      </span>
                    )}
                  </div>
                  <div className="text-xs font-mono text-slate-400 mt-1">{camera.rtsp_url}</div>
                </div>

                <button
                  onClick={() => handleCapture(camera.id)}
                  disabled={capturingId === camera.id}
                  className="px-3 py-1.5 rounded-lg bg-slate-700 hover:bg-slate-600 disabled:opacity-50 text-white text-xs font-medium flex items-center gap-1.5 transition-colors"
                >
                  {capturingId === camera.id ? (
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Camera className="w-3.5 h-3.5" />
                  )}
                  {capturingId === camera.id ? 'Capturing...' : 'Capture Snapshot'}
                </button>
              </div>
            ))}

            {cameras.length === 0 && !isAdding && (
              <div className="text-center py-12 text-slate-500">
                <Video className="w-12 h-12 mx-auto mb-2 opacity-40" />
                <p className="text-sm">No IP or RTSP cameras added yet.</p>
                <p className="text-xs text-slate-600 mt-1">Connect your local IP camera to grab frames directly into your training dataset.</p>
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="pt-4 border-t border-slate-800 flex justify-end">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition-colors"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
