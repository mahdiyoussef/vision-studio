import { expect, it } from 'vitest';
import { apiOrigin } from '@/services/runtimeOrigin';

function page(url: string) {
  return { location: new URL(url) };
}

it('uses the configured API base URL when provided', () => {
  expect(apiOrigin(page('http://127.0.0.1:5173/'), 'http://127.0.0.1:8000/')).toBe('http://127.0.0.1:8000');
});

it('uses the same-origin API proxy in development and deployed browsers', () => {
  expect(apiOrigin(page('http://127.0.0.1:5173/'))).toBe('http://127.0.0.1:5173/api');
  expect(apiOrigin(page('https://example.test/'))).toBe('https://example.test/api');
});
