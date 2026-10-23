import React, { useState, useEffect } from 'react';
import { CheckCircle2, AlertCircle, RefreshCw } from 'lucide-react';
import { HealthResponse } from '@vision-studio/shared-types';

interface HealthIndicatorProps {
  apiBaseUrl?: string;
  pollIntervalMs?: number;
}

export const HealthIndicator: React.FC<HealthIndicatorProps> = ({
  apiBaseUrl = 'http://127.0.0.1:8000',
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
    <div
      data-testid="health-indicator"
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        padding: '6px 12px',
        borderRadius: '20px',
        fontSize: '12px',
        fontWeight: 500,
        background: status === 'connected'
          ? 'rgba(16, 185, 129, 0.1)'
          : status === 'disconnected'
          ? 'rgba(244, 63, 94, 0.1)'
          : 'rgba(245, 158, 11, 0.1)',
        border: `1px solid ${
          status === 'connected'
            ? 'rgba(16, 185, 129, 0.3)'
            : status === 'disconnected'
            ? 'rgba(244, 63, 94, 0.3)'
            : 'rgba(245, 158, 11, 0.3)'
        }`,
        color: status === 'connected'
          ? '#10b981'
          : status === 'disconnected'
          ? '#f43f5e'
          : '#f59e0b',
        transition: 'all 0.3s ease',
      }}
    >
      {status === 'checking' && <RefreshCw size={14} style={{ animation: 'spin 1.5s linear infinite' }} />}
      {status === 'connected' && <CheckCircle2 size={14} />}
      {status === 'disconnected' && <AlertCircle size={14} />}

      <span data-testid="status-text">
        Backend: {status === 'connected' ? 'Connected' : status === 'disconnected' ? 'Disconnected' : 'Checking...'}
      </span>

      {status === 'connected' && healthData && (
        <span style={{ opacity: 0.75, fontSize: '11px', fontFamily: 'var(--font-mono)' }}>
          (v{healthData.version}{latencyMs !== null ? ` • ${latencyMs}ms` : ''})
        </span>
      )}
    </div>
  );
};
