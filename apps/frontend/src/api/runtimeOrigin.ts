type DesktopWindow = Window & { electronAPI?: { sameOriginApi?: boolean } };

export function apiOrigin(window: DesktopWindow): string {
  if (window.electronAPI?.sameOriginApi && window.location.protocol === 'http:' &&
      window.location.hostname === '127.0.0.1') {
    return window.location.origin;
  }
  return 'http://127.0.0.1:8000';
}

export const API_BASE_URL = apiOrigin(window);
export const WS_BASE_URL = API_BASE_URL.replace(/^http:/, 'ws:');
