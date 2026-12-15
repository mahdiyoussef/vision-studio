import { afterEach, expect, it, vi } from 'vitest';
import { ApiError, apiJson } from '@/services/apiClient';
import { AnnotationConflictError, saveMediaAnnotations, uploadProjectMedia } from '@/features/media/api/mediaApi';

afterEach(() => vi.unstubAllGlobals());

it('preserves validation codes, field locations, and request IDs', async () => {
  const issues = [{ loc: ['body', 'classes', 0, 'color'], msg: 'Use the required format.' }];
  const fetch = vi.fn().mockResolvedValue(Response.json({
    error: { code: 'validation_failed', message: 'Check the inputs.', request_id: 'body-id', issues },
  }, { status: 422, headers: { 'X-Request-ID': 'header-id' } }));
  vi.stubGlobal('fetch', fetch);
  await expect(apiJson('/projects', { method: 'POST', body: '{}' })).rejects.toMatchObject({
    name: 'ApiError', code: 'validation_failed', status: 422, requestId: 'header-id', issues,
    message: 'classes.0.color · Use the required format.', retryable: false,
  });
  expect(fetch.mock.calls[0][1].headers.get('Content-Type')).toBe('application/json');
});

it('keeps dependency errors actionable and shows their log reference', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({
    error: { code: 'unavailable', message: 'Install the local ML runtime.', request_id: 'runtime-ref' },
  }, { status: 503 })));
  await expect(apiJson('/infer')).rejects.toMatchObject({
    message: 'Install the local ML runtime. Reference runtime-ref.', retryable: true,
  });
});

it('distinguishes failed connections, cancelled requests, and unreadable responses', async () => {
  const aborted = new DOMException('Cancelled', 'AbortError');
  const fetch = vi.fn()
    .mockRejectedValueOnce(new TypeError('low-level error'))
    .mockRejectedValueOnce(aborted)
    .mockResolvedValueOnce(new Response('<html>', { headers: { 'X-Request-ID': 'response-id' } }));
  vi.stubGlobal('fetch', fetch);
  await expect(apiJson('/health')).rejects.toMatchObject({ code: 'network_error', retryable: true });
  await expect(apiJson('/health')).rejects.toBe(aborted);
  await expect(apiJson('/health')).rejects.toMatchObject({ code: 'invalid_response', requestId: 'response-id' });
  expect(fetch).toHaveBeenCalledTimes(3);
});

it('uses a generic HTTP error when an error response has no JSON payload', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('internal markup', { status: 502 })));
  await expect(apiJson('/health')).rejects.toEqual(expect.objectContaining({
    name: ApiError.name, code: 'request_failed', status: 502,
    message: 'The backend could not complete the request (HTTP 502).',
  }));
});

it('keeps legacy annotation conflicts typed and sends the last known revision', async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ detail: 'Annotations changed.' }, {
    status: 412, headers: { 'X-Request-ID': 'revision-ref' },
  }));
  vi.stubGlobal('fetch', fetch);
  const save = saveMediaAnnotations('image', [], '"old-revision"');
  await expect(save).rejects.toBeInstanceOf(AnnotationConflictError);
  await expect(save).rejects.toMatchObject({ status: 412, requestId: 'revision-ref', message: 'Annotations changed.' });
  expect(fetch.mock.calls[0][1].headers.get('If-Match')).toEqual('"old-revision"');
});

it('leaves multipart headers to the browser and returns the per-file report', async () => {
  const report = { uploaded_count: 0, skipped_count: 1, skipped_files: [{ filename: 'bad.png', reason: 'Invalid file.' }], media_assets: [] };
  const fetch = vi.fn().mockResolvedValue(Response.json(report));
  vi.stubGlobal('fetch', fetch);
  await expect(uploadProjectMedia('project', [new File(['broken'], 'bad.png')])).resolves.toEqual(report);
  const request = fetch.mock.calls[0][1];
  expect(request.body.get('files').name).toBe('bad.png');
  expect(request.headers.has('Content-Type')).toBe(false);
});
