// Fetch helpers for the community API (docs/community.md). Every request sends
// the session cookie; every write is JSON (the server refuses anything else).

export class ApiError extends Error {
  constructor(message, status, code) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function failure(res) {
  const body = await res.json().catch(() => ({}));
  const detail = body.detail || {};
  const message = detail.message || (res.status === 429 ? '요청이 너무 잦아요. 잠시 후 다시 시도해주세요.'
    : `서버 오류 (${res.status})`);
  return new ApiError(message, res.status, detail.code);
}

export async function api(method, url, body) {
  const init = { method, credentials: 'same-origin', headers: {} };
  if (method !== 'GET') {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body ?? {});
  }
  let res;
  try {
    res = await fetch(url, init);
  } catch {
    throw new ApiError('서버에 연결하지 못했어요. 인터넷 연결을 확인해주세요.', 0, 'network');
  }
  if (!res.ok) throw await failure(res);
  const json = await res.json();
  return json.data;
}

export const get = (url) => api('GET', url);

// The skin-job routes (/api/v1/jobs/...) answer plain JSON, not {status, data}.
export async function jobApi(method, url, body) {
  const init = { method, credentials: 'same-origin', headers: {} };
  if (method !== 'GET') {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body ?? {});
  }
  let res;
  try {
    res = await fetch(url, init);
  } catch {
    throw new ApiError('서버에 연결하지 못했어요. 인터넷 연결을 확인해주세요.', 0, 'network');
  }
  if (!res.ok) throw await failure(res);
  return res.json();
}

// The download routes answer a POST with the skin as an attachment (that POST is
// what counts as a download). Save it under the name the server gives.
export async function download(url, fallbackName = 'skin', body) {
  let res;
  try {
    res = await fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}),
    });
  } catch {
    throw new ApiError('서버에 연결하지 못했어요. 인터넷 연결을 확인해주세요.', 0, 'network');
  }
  if (!res.ok) throw await failure(res);
  const blob = await res.blob();
  saveBlob(blob, filenameFrom(res.headers.get('Content-Disposition')) || `${fallbackName}.png`);
}

export function filenameFrom(disposition) {
  if (!disposition) return null;
  const star = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (star) {
    try { return decodeURIComponent(star[1]); } catch { /* fall through */ }
  }
  const plain = /filename="([^"]+)"/i.exec(disposition);
  return plain ? plain[1] : null;
}

export function saveBlob(blob, name) {
  const href = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

export function loginHref(next) {
  return `/api/v1/auth/google/start?next=${encodeURIComponent(next || '/')}`;
}
