import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { subscribeToTrainingMetrics } from './trainingApi';

class FakeSocket {
  static OPEN = 1;
  static CONNECTING = 0;
  static instances: FakeSocket[] = [];
  readyState = FakeSocket.OPEN;
  onopen?: () => void;
  onclose?: (event: { code: number }) => void;
  onmessage?: (event: { data: string }) => void;

  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }

  message(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) });
  }

  close(code = 1000) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}

beforeEach(() => {
  vi.useFakeTimers();
  FakeSocket.instances = [];
  vi.stubGlobal('WebSocket', FakeSocket);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('reconnects from the last cursor, ignores duplicate replay, and stops after completion', () => {
  const metric = vi.fn();
  const status = vi.fn();
  const connection = vi.fn();
  const unsubscribe = subscribeToTrainingMetrics('run', metric, status, connection);
  const first = FakeSocket.instances[0];
  expect(first.url).toMatch(/\/run$/);
  first.onopen?.();
  first.message({ type: 'status', cursor: 3, status: 'running', attempt: 1, metrics_history: [] });
  first.message({ type: 'metric', cursor: 4, data: { epoch: 1 } });
  first.close(1006);
  expect(connection).toHaveBeenLastCalledWith('reconnecting');
  vi.advanceTimersByTime(250);

  const resumed = FakeSocket.instances[1];
  expect(resumed.url).toMatch(/\?after=4$/);
  resumed.message({ type: 'metric', cursor: 4, data: { epoch: 1 } });
  resumed.message({ type: 'status', cursor: 5, status: 'running', attempt: 2, reset_metrics: true });
  resumed.message({ type: 'metric', cursor: 6, data: { epoch: 1 } });
  expect(metric).toHaveBeenCalledTimes(2);
  expect(status).toHaveBeenLastCalledWith('running', expect.objectContaining({ attempt: 2, reset_metrics: true }));
  resumed.message({ type: 'status', cursor: 7, status: 'completed', attempt: 2 });
  resumed.close();
  vi.advanceTimersByTime(8000);
  expect(FakeSocket.instances).toHaveLength(2);
  unsubscribe();
});

it('cancels pending retries and suppresses legacy metric copies after a full snapshot', () => {
  const metric = vi.fn();
  const unsubscribe = subscribeToTrainingMetrics('run', metric);
  const socket = FakeSocket.instances[0];
  socket.message({ type: 'status', cursor: 10, status: 'running', metrics_history: [{ epoch: 3 }] });
  socket.message({ type: 'metric', data: { epoch: 3 } });
  expect(metric).not.toHaveBeenCalled();
  socket.close(1006);
  unsubscribe();
  vi.advanceTimersByTime(5000);
  expect(FakeSocket.instances).toHaveLength(1);
});

it.each([
  { type: 'metric', cursor: 4, data: { epoch: '1' } },
  { type: 'status', cursor: 4, status: 'unknown' },
  { type: 'status', cursor: -1, status: 'running' },
])('disconnects on malformed training events without applying them', (event) => {
  const metric = vi.fn();
  const status = vi.fn();
  const connection = vi.fn();
  const unsubscribe = subscribeToTrainingMetrics('run', metric, status, connection);
  const socket = FakeSocket.instances[0];
  socket.message(event);
  expect(metric).not.toHaveBeenCalled();
  expect(status).not.toHaveBeenCalled();
  expect(connection).toHaveBeenLastCalledWith('unavailable');
  expect(socket.readyState).toBe(3);
  vi.advanceTimersByTime(5000);
  expect(FakeSocket.instances).toHaveLength(1);
  unsubscribe();
});
