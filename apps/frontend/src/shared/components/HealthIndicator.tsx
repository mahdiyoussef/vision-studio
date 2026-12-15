import React, { useState, useEffect } from 'react';
import { API_BASE_URL } from '@/services/runtimeOrigin';
import { HealthResponse } from '@vision-studio/shared-types';

interface HealthIndicatorProps {
  apiBaseUrl?: string;
  pollIntervalMs?: number;
}

export const HealthIndicator: React.FC<HealthIndicatorProps> = ({
  apiBaseUrl = API_BASE_URL,
  pollIntervalMs = 3000,
}) => {
  const [status, setStatus] = useState<'connected' | 'disconnected' | 'checking'>('checking');
  const [healthData, setHealthData] = useState<HealthResponse | null>(null);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);

  const checkHealth = async () => {
    const startTime = performance.now();
    try {
      const response = await fetch(`${apiBaseUrl}/health`, {
        method: 'GET',
        headers: { 'Content-Type': 'application/json' },
      });

      if (response.ok) {
        const data: HealthResponse = await response.json();
        const endTime = performance.now();
        setHealthData(data);
        setLatencyMs(Math.round(endTime - startTime));
        setStatus('connected');
      } else {
        setStatus('disconnected');
        setHealthData(null);
      }
    } catch {
      setStatus('disconnected');
      setHealthData(null);
      setLatencyMs(null);
    }
  };

  useEffect(() => {
    checkHealth();
    const interval = setInterval(checkHealth, pollIntervalMs);
    return () => clearInterval(interval);
  }, [apiBaseUrl, pollIntervalMs]);

  return (
    <div data-testid="health-indicator" className="backend-status" data-connection={status}>
      <span className="backend-status-dot" aria-hidden="true" />
      <span data-testid="status-text">
        Backend: {status === 'connected' ? 'Connected' : status === 'disconnected' ? 'Disconnected' : 'Checking...'}
      </span>

      {status === 'connected' && healthData && (
        <span className="backend-status-meta">
          v{healthData.version}{latencyMs !== null ? ` · ${latencyMs} ms` : ''}
        </span>
      )}

      {status === 'disconnected' && (
        <button
          type="button"
          onClick={() => void checkHealth()}
          className="ml-2 rounded border border-slate-700 px-1.5 py-0.5 text-[11px] font-medium text-slate-200 hover:bg-slate-800"
        >
          Retry
        </button>
      )}
    </div>
  );
};
