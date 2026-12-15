import { API_BASE_URL } from '@/services/runtimeOrigin';

export interface ValidationIssue {
  loc: (string | number)[];
  msg: string;
  type?: string;
}

export class ApiError extends Error {
  readonly retryable: boolean;

  constructor(
    message: string,
    readonly code: string,
    readonly status?: number,
    readonly requestId?: string,
    readonly issues: ValidationIssue[] = [],
  ) {
    super(message);
    this.name = 'ApiError';
    this.retryable = status === undefined
      ? code === 'network_error'
      : [408, 429, 502, 503, 504].includes(status);
  }
}

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' ? value as Record<string, unknown> : {};
}

export function isAbortError(cause: unknown): boolean {
  return record(cause).name === 'AbortError';
}

function validationIssues(value: unknown): ValidationIssue[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry: unknown) => {
    const { loc, msg, type } = record(entry);
    if (typeof msg !== 'string' || !Array.isArray(loc) ||
        !loc.every((part) => typeof part === 'string' || typeof part === 'number')) return [];
    return [{ loc, msg, type: typeof type === 'string' ? type : undefined }];
  });
}

function issueMessage({ loc, msg }: ValidationIssue): string {
  const field = loc.filter((part, index) => index !== 0 || !['body', 'query', 'path', 'header'].includes(String(part))).join('.');
  return field ? `${field} · ${msg}` : msg;
}

async function responseError(response: Response): Promise<ApiError> {
  const payload = record(await response.json().catch((cause: unknown) => {
    if (isAbortError(cause)) throw cause;
    return undefined;
  }));
  const error = record(payload.error);
  const issues = validationIssues(error.issues ?? payload.detail);
  const id = response.headers.get('X-Request-ID') ??
    (typeof error.request_id === 'string' ? error.request_id : undefined);
  const code = typeof error.code === 'string' ? error.code : 'request_failed';
  let message = typeof error.message === 'string' ? error.message
    : typeof payload.detail === 'string' ? payload.detail
      : `The backend could not complete the request (HTTP ${response.status}).`;
  if (issues.length) {
    message = issues.slice(0, 4).map(issueMessage).join(' ');
    if (issues.length > 4) message += ` ${issues.length - 4} more validation issues.`;
  }
  if (id && response.status >= 500) message += ` Reference ${id}.`;
  return new ApiError(message, code, response.status, id, issues);
}

export async function apiFetch(path: string, options?: RequestInit): Promise<Response> {
  const headers = new Headers(options?.headers);
  if (typeof options?.body === 'string' && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  let response: Response;
  try {
    response = await fetch(API_BASE_URL + path, { ...options, headers });
  } catch (cause) {
    if (options?.signal?.aborted || isAbortError(cause)) throw cause;
    throw new ApiError('Could not reach the backend. Check its connection and try again.', 'network_error');
  }
  if (!response.ok) throw await responseError(response);
  return response;
}

export async function readApiJson<T>(response: Response): Promise<T> {
  try {
    return await response.json() as T;
  } catch (cause) {
    if (isAbortError(cause)) throw cause;
    throw new ApiError(
      'The backend returned an unreadable response. Try the operation again.', 'invalid_response',
      response.status, response.headers.get('X-Request-ID') ?? undefined,
    );
  }
}

export async function apiJson<T>(path: string, options?: RequestInit): Promise<T> {
  return readApiJson<T>(await apiFetch(path, options));
}
