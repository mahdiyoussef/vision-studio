import { render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { HealthIndicator } from '@/shared/components/HealthIndicator';

describe('HealthIndicator', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it('test_health_indicator_shows_connected_when_api_returns_200', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        status: 'ok',
        version: '1.0.0',
        timestamp: new Date().toISOString(),
      }),
    } as Response);

    render(<HealthIndicator apiBaseUrl="http://127.0.0.1:8000" pollIntervalMs={10000} />);

    await waitFor(() => {
      expect(screen.getByTestId('status-text')).toHaveTextContent('Backend: Connected');
    });

    expect(screen.getByText(/v1\.0\.0/)).toBeInTheDocument();
  });

  it('test_health_indicator_shows_disconnected_when_api_unreachable', async () => {
    globalThis.fetch = vi.fn().mockRejectedValue(new Error('Network error'));

    render(<HealthIndicator apiBaseUrl="http://127.0.0.1:8000" pollIntervalMs={10000} />);

    await waitFor(() => {
      expect(screen.getByTestId('status-text')).toHaveTextContent('Backend: Disconnected');
    });
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });
});
