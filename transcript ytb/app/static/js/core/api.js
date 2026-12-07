// Centralized fetch wrapper with JSON/FormData support, error normalization, and async_mode=true support

export async function apiFetch(url, options = {}) {
  const { asyncMode = false, ...fetchOpts } = options;

  let finalUrl = url;
  if (asyncMode) {
    const sep = finalUrl.includes('?') ? '&' : '?';
    finalUrl = `${finalUrl}${sep}async_mode=true`;
    if (fetchOpts.body instanceof FormData && !fetchOpts.body.has('async_mode')) {
      fetchOpts.body.append('async_mode', 'true');
    }
  }

  const res = await fetch(finalUrl, fetchOpts);
  const contentType = res.headers.get('content-type') || '';

  let data = null;
  if (contentType.includes('application/json')) {
    data = await res.json();
  } else {
    const text = await res.text();
    try {
      data = JSON.parse(text);
    } catch (_) {
      data = { detail: text };
    }
  }

  if (!res.ok) {
    const msg = (data && (data.detail || data.error || data.message)) || `HTTP ${res.status}`;
    const err = new Error(msg);
    err.status = res.status;
    err.data = data;
    throw err;
  }

  return data;
}
