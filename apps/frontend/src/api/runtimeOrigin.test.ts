import { expect, it } from 'vitest';
import { apiOrigin } from './runtimeOrigin';

function page(url: string, sameOriginApi: boolean) {
  return { location: new URL(url), electronAPI: { sameOriginApi } } as unknown as Parameters<typeof apiOrigin>[0];
}

it('uses the backend origin assigned to the packaged renderer', () => {
  expect(apiOrigin(page('http://127.0.0.1:61328/', true))).toBe('http://127.0.0.1:61328');
});

it('preserves the development API and limits the packaged origin to loopback HTTP', () => {
  expect(apiOrigin(page('http://127.0.0.1:5173/', false))).toBe('http://127.0.0.1:8000');
  expect(apiOrigin(page('https://example.test/', true))).toBe('http://127.0.0.1:8000');
});
