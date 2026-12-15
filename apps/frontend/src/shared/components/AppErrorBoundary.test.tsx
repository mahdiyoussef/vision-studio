import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiError } from '@/services/apiClient';
import { AppErrorBoundary, UnhandledOperationNotice } from './AppErrorBoundary';

afterEach(() => vi.restoreAllMocks());

it('shows a keyboard-operable recovery action when a screen crashes', () => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  let failed = true;
  function Screen() {
    if (failed) throw new Error('render fixture');
    return <p>Screen recovered</p>;
  }
  render(<AppErrorBoundary><Screen /></AppErrorBoundary>);
  expect(screen.getByRole('alert')).toHaveTextContent('This screen stopped unexpectedly.');
  failed = false;
  fireEvent.click(screen.getByRole('button', { name: 'Reopen screen' }));
  expect(screen.getByText('Screen recovered')).toBeVisible();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('announces unexpected operation failures and ignores an aborted operation', () => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  render(<UnhandledOperationNotice />);
  const reject = (reason: unknown) => {
    const event = new Event('unhandledrejection', { cancelable: true });
    Object.defineProperty(event, 'reason', { value: reason });
    act(() => { window.dispatchEvent(event); });
    expect(event.defaultPrevented).toBe(true);
  };
  reject(new DOMException('Cancelled', 'AbortError'));
  expect(screen.queryByRole('alert')).toBeNull();
  reject(new ApiError('The camera is offline.', 'unavailable', 503));
  expect(screen.getByRole('alert')).toHaveTextContent('The camera is offline.');
  fireEvent.click(screen.getByRole('button', { name: 'Dismiss error' }));
  reject(new Error('private diagnostic'));
  expect(screen.getByRole('alert')).toHaveTextContent('An operation stopped unexpectedly.');
  expect(screen.queryByText('private diagnostic')).toBeNull();
});
