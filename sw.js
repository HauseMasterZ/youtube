// Service Worker for PWA
const CACHE_NAME = 'yt-player-cache-v162';

const CORE_ASSETS = [
    './',
    './js/dom.js',
    './js/utils.js',
    './js/state.js',
    './js/ui.js',
    './js/mediaSession.js',
    './js/lyrics.js',
    './js/playback.js',
    './js/main.js',
    './css/style.css'
];

self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => {
            return cache.addAll(CORE_ASSETS);
        }).then(() => {
            return caches.open(SHELL_CACHE).then(async (shellCache) => {
                try {
                    const activeCache = await caches.open(CACHE_NAME);
                    const rootRes = await activeCache.match('./');
                    if (rootRes) {
                        await activeCache.put('./index.html', rootRes.clone());
                        await shellCache.put('./', rootRes.clone());
                        await shellCache.put('./index.html', rootRes.clone());
                    }
                } catch (e) {}
            });
        })
    );
    self.skipWaiting();
});

const THUMBS_CACHE = 'yt-player-thumbs';
const DB_CACHE = 'yt-player-databases';
const SHELL_CACHE = 'yt-player-shell-v1';

function isOtherBranchCache(cacheName) {
    if (!cacheName) return false;
    if (CACHE_NAME.includes('-dev-') && (cacheName.includes('-main-') || cacheName === 'yt-player-shell-v1')) return true;
    if (CACHE_NAME.includes('-main-') && (cacheName.includes('-dev-') || cacheName === 'yt-player-shell-dev-v1')) return true;
    return false;
}

async function matchScopedShell(req = null) {
    const activeCache = await caches.open(CACHE_NAME);
    if (req) {
        const exact = await activeCache.match(req);
        if (exact) return exact;
    }
    const rootRes = await activeCache.match('./', { ignoreSearch: true })
        || await activeCache.match('./', { ignoreSearch: false })
        || await activeCache.match('./index.html', { ignoreSearch: true })
        || await activeCache.match('./index.html', { ignoreSearch: false });
    if (rootRes) return rootRes;
    const shellCache = await caches.open(SHELL_CACHE);
    return (await shellCache.match('./')) || (await shellCache.match('./index.html')) || null;
}

function isValidImageBytes(buf) {
    if (!buf || buf.byteLength < 12) return false;
    const b = new Uint8Array(buf);
    if (b[0] === 0x52 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x46 &&
        b[8] === 0x57 && b[9] === 0x45 && b[10] === 0x42 && b[11] === 0x50) {
        const riffSize = (b[4] | (b[5] << 8) | (b[6] << 16) | (b[7] << 24)) >>> 0;
        return riffSize >= 12 && (riffSize <= 64 ? b.byteLength >= 30 : b.byteLength >= (8 + riffSize));
    }
    if (b.byteLength >= 33 &&
        b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4E && b[3] === 0x47 &&
        b[4] === 0x0D && b[5] === 0x0A && b[6] === 0x1A && b[7] === 0x0A) {
        const start = Math.max(8, b.byteLength - 16);
        for (let i = start; i <= b.byteLength - 4; i++) {
            if (b[i] === 0x49 && b[i + 1] === 0x45 && b[i + 2] === 0x4E && b[i + 3] === 0x44) return true;
        }
        return false;
    }
    if (b.byteLength >= 32 && b[0] === 0xFF && b[1] === 0xD8 && b[2] === 0xFF) {
        for (let i = b.byteLength - 2; i >= Math.max(3, b.byteLength - 32); i--) {
            if (b[i] === 0xFF && b[i + 1] === 0xD9) return true;
        }
        return false;
    }
    return false;
}

function parseWebpDims(b) {
    if (!b || b.length < 30) return null;
    if (b[0] !== 0x52 || b[1] !== 0x49 || b[2] !== 0x46 || b[3] !== 0x46) return null;
    if (b[8] !== 0x57 || b[9] !== 0x45 || b[10] !== 0x42 || b[11] !== 0x50) return null;
    const c0 = b[12], c1 = b[13], c2 = b[14], c3 = b[15];
    if (c0 === 0x56 && c1 === 0x50 && c2 === 0x38 && c3 === 0x58) {
        return [1 + (b[24] | (b[25] << 8) | (b[26] << 16)), 1 + (b[27] | (b[28] << 8) | (b[29] << 16))];
    }
    if (c0 === 0x56 && c1 === 0x50 && c2 === 0x38 && c3 === 0x20) {
        return [((b[26] | (b[27] << 8)) & 0x3FFF), ((b[28] | (b[29] << 8)) & 0x3FFF)];
    }
    if (c0 === 0x56 && c1 === 0x50 && c2 === 0x38 && c3 === 0x4C) {
        const bits = (b[21] | (b[22] << 8) | (b[23] << 16) | (b[24] << 24)) >>> 0;
        return [(bits & 0x3FFF) + 1, ((bits >>> 14) & 0x3FFF) + 1];
    }
    return null;
}

async function readHeadBytes(res, maxBytes) {
    const copy = res.clone();
    if (copy.body && typeof copy.body.getReader === 'function') {
        const reader = copy.body.getReader();
        const out = new Uint8Array(maxBytes);
        let offset = 0;
        try {
            while (offset < maxBytes) {
                const { value, done } = await reader.read();
                if (done || !value) break;
                const take = Math.min(value.byteLength, maxBytes - offset);
                out.set(value.subarray(0, take), offset);
                offset += take;
            }
        } finally {
            try { await reader.cancel(); } catch {}
        }
        return out.subarray(0, offset);
    }
    const buf = await copy.arrayBuffer();
    return new Uint8Array(buf, 0, Math.min(buf.byteLength, maxBytes));
}

self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((cacheNames) => {
            return Promise.all(
                cacheNames.map((cacheName) => {
                    if (cacheName !== CACHE_NAME && cacheName !== 'yt-player-media' && cacheName !== THUMBS_CACHE && cacheName !== DB_CACHE && cacheName !== SHELL_CACHE && !isOtherBranchCache(cacheName)) {
                        return caches.delete(cacheName);
                    }
                })
            );
        }).then(async () => {
            try {
                const thumbCache = await caches.open(THUMBS_CACHE);
                const keys = await thumbCache.keys();
                for (const key of keys) {
                    const res = await thumbCache.match(key);
                    if (!res) continue;
                    if (res.type === 'opaque' || !res.ok || res.status !== 200 || res.headers.get('X-Partial-Cached') === 'true') {
                        await thumbCache.delete(key);
                        continue;
                    }
                    if (res.headers.get('X-Thumb-Verified') === '1') {
                        const stampedDims = res.headers.get('X-Thumb-Dims');
                        if (stampedDims) {
                            const parts = stampedDims.split('x');
                            const sw = parseInt(parts[0], 10);
                            const sh = parseInt(parts[1], 10);
                            if (sw > 0 && sh > 0 && (sw < 480 || sh < 480)) {
                                await thumbCache.delete(key);
                            }
                        }
                        continue;
                    }
                    try {
                        const buf = await res.clone().arrayBuffer();
                        const expectedLen = parseInt(res.headers.get('Content-Length') || '0', 10);
                        if ((expectedLen > 0 && buf.byteLength < expectedLen) || !isValidImageBytes(buf)) {
                            await thumbCache.delete(key);
                            continue;
                        }
                        const dims = parseWebpDims(new Uint8Array(buf, 0, Math.min(buf.byteLength, 32)));
                        if (dims && (dims[0] < 480 || dims[1] < 480)) {
                            await thumbCache.delete(key);
                            continue;
                        }
                        const headers = {
                            'Content-Type': res.headers.get('Content-Type') || 'image/webp',
                            'Content-Length': String(buf.byteLength),
                            'X-Thumb-Verified': '1'
                        };
                        if (dims) headers['X-Thumb-Dims'] = `${dims[0]}x${dims[1]}`;
                        await thumbCache.put(key, new Response(buf, { status: 200, headers }));
                    } catch {
                        await thumbCache.delete(key);
                    }
                }
            } catch {}
        }).then(async () => {
            try {
                const shellCache = await caches.open(SHELL_CACHE);
                const activeCache = await caches.open(CACHE_NAME);
                const rootRes = await activeCache.match('./');
                if (rootRes) await shellCache.put('./', rootRes.clone());
                const indexRes = await activeCache.match('./index.html');
                if (indexRes) await shellCache.put('./index.html', indexRes.clone());
            } catch (e) {}
        }).then(() => clients.claim())
    );
});

self.addEventListener('message', (event) => {
    if (!event.data) return;
    if (event.data.type === 'SKIP_WAITING') {
        self.skipWaiting();
    }
    if (event.data.type === 'PURGE_STATIC_CACHE') {
        event.waitUntil(
            caches.keys().then((keys) => {
                return Promise.all(
                    keys.map((k) => {
                        if (k.startsWith('yt-player-cache') && k !== CACHE_NAME && !isOtherBranchCache(k)) {
                            return caches.delete(k);
                        }
                    })
                );
            })
        );
    }
});

// LRU Cache Size Limiter to protect browser storage quotas (throttled to every 25 writes)
const _cacheWriteCounts = new Map();
async function limitCacheSize(cacheName, maxItems, force = false) {
    try {
        if (!force) {
            const count = (_cacheWriteCounts.get(cacheName) || 0) + 1;
            if (count < 25) {
                _cacheWriteCounts.set(cacheName, count);
                return;
            }
            _cacheWriteCounts.set(cacheName, 0);
        }
        const cache = await caches.open(cacheName);
        const keys = await cache.keys();
        if (keys.length > maxItems) {
            const deleteCount = keys.length - maxItems;
            for (let i = 0; i < deleteCount; i++) {
                await cache.delete(keys[i]);
            }
        }
    } catch (e) {
        // Ignore cache lock errors
    }
}

self.addEventListener('fetch', (event) => {
    if (event.request.method !== 'GET') return;
    try {
        const reqUrl = new URL(event.request.url);
        const swScopePath = new URL(self.registration.scope).pathname;
        if (swScopePath === '/' && (reqUrl.pathname === '/dev' || reqUrl.pathname.startsWith('/dev/'))) return;
    } catch (_) {}
    
    // 1. Audio Media Caching
    if (event.request.url.includes('.webm') || event.request.url.includes('.opus') || event.request.url.includes('.mp4') || event.request.url.includes('.m4a')) {
        if (event.request.url.includes('bypass=true')) return;

        event.respondWith(
            caches.open('yt-player-media').then(cache => {
                const cacheKeyUrl = new URL(event.request.url);
                cacheKeyUrl.searchParams.delete('bypass');

                return cache.match(cacheKeyUrl.href, { ignoreSearch: true }).then(cachedResponse => {
                    if (cachedResponse && cachedResponse.headers.get('X-Partial-Cached') !== 'true') {
                        // CACHED: serve with Range support
                        const rangeHeader = event.request.headers.get('range');
                        if (!rangeHeader) return cachedResponse;

                        return cachedResponse.blob().then(blob => {
                            const total = blob.size;
                            const parts = rangeHeader.replace(/bytes=/, "").split("-");
                            const start = parseInt(parts[0], 10);
                            const end = parts[1] ? Math.min(parseInt(parts[1], 10), Math.max(0, total - 1)) : Math.max(0, total - 1);
                            const sliced = blob.slice(start, end + 1);
                            const defaultMime = event.request.url.includes('.opus')
                                ? 'audio/ogg; codecs=opus'
                                : (event.request.url.includes('.m4a') ? 'audio/mp4' : 'audio/webm');
                            return new Response(sliced, {
                                status: 206,
                                statusText: 'Partial Content',
                                headers: {
                                    'Content-Range': `bytes ${start}-${end}/${total}`,
                                    'Accept-Ranges': 'bytes',
                                    'Content-Length': sliced.size,
                                    'Content-Type': cachedResponse.headers.get('Content-Type') || defaultMime
                                }
                            });
                        });
                    }

                    // NOT CACHED: forward original headers (for Origin/CORS), strip only Range
                    const headers = new Headers(event.request.headers);
                    headers.delete('Range');
                    const reqInit = {
                        headers: headers,
                        mode: event.request.mode
                    };
                    if (event.request.signal) reqInit.signal = event.request.signal;
                    const fullRequest = new Request(cacheKeyUrl.href, reqInit);
                    return fetch(fullRequest).then(response => {
                        if (!response.ok || response.status === 429) return response;
                        const cloned = response.clone();
                        const defaultRespMime = cacheKeyUrl.href.includes('.opus')
                            ? 'audio/ogg; codecs=opus'
                            : (cacheKeyUrl.href.includes('.m4a') ? 'audio/mp4' : 'audio/webm');
                        const contentType = cloned.headers.get('Content-Type') || defaultRespMime;
                        const reportedLen = cloned.headers.get('Content-Length') ? parseInt(cloned.headers.get('Content-Length'), 10) : 0;

                        if (cloned.body && typeof cloned.body.getReader === 'function') {
                            const reader = cloned.body.getReader();
                            const chunks = [];
                            let totalBytes = 0;
                            let wasAborted = Boolean(event.request.signal && event.request.signal.aborted);
                            const onAbort = () => {
                                wasAborted = true;
                                try { reader.cancel().catch(() => {}); } catch (e) {}
                            };
                            if (event.request.signal) {
                                event.request.signal.addEventListener('abort', onAbort, { once: true });
                            }
                            (async () => {
                                try {
                                    while (!wasAborted) {
                                        const { done, value } = await reader.read();
                                        if (done || wasAborted) break;
                                        if (value && value.byteLength > 0) {
                                            chunks.push(value);
                                            totalBytes += value.byteLength;
                                        }
                                    }
                                } catch (e) {
                                } finally {
                                    if (!wasAborted && !(event.request.signal && event.request.signal.aborted) && totalBytes > 0 && chunks.length > 0) {
                                        const merged = new Uint8Array(totalBytes);
                                        let off = 0;
                                        for (let i = 0; i < chunks.length; i++) {
                                            merged.set(chunks[i], off);
                                            off += chunks[i].byteLength;
                                        }
                                        const isComplete = reportedLen > 0 ? merged.byteLength >= reportedLen : merged.byteLength > 100000;
                                        const resToCache = new Response(merged.buffer, {
                                            status: 200,
                                            headers: {
                                                'Content-Type': contentType,
                                                'Content-Length': merged.byteLength.toString(),
                                                'X-Partial-Cached': isComplete ? 'false' : 'true'
                                            }
                                        });
                                        cache.put(cacheKeyUrl.href, resToCache);
                                        if (isComplete) limitCacheSize('yt-player-media', 1000);
                                    }
                                    if (event.request.signal) {
                                        event.request.signal.removeEventListener('abort', onAbort);
                                    }
                                }
                            })();
                        } else {
                            cloned.arrayBuffer().then(buf => {
                                if (!buf || buf.byteLength === 0 || (event.request.signal && event.request.signal.aborted)) return;
                                const isComplete = reportedLen > 0 ? buf.byteLength >= reportedLen : buf.byteLength > 100000;
                                if (!isComplete) {
                                    const partialRes = new Response(buf, {
                                        status: 200,
                                        headers: {
                                            'Content-Type': contentType,
                                            'Content-Length': buf.byteLength.toString(),
                                            'X-Partial-Cached': 'true'
                                        }
                                    });
                                    cache.put(cacheKeyUrl.href, partialRes);
                                    return;
                                }
                                const fullRes = new Response(buf, {
                                    status: 200,
                                    headers: {
                                        'Content-Type': contentType,
                                        'Content-Length': buf.byteLength.toString(),
                                        'X-Partial-Cached': 'false'
                                    }
                                });
                                cache.put(cacheKeyUrl.href, fullRes);
                                limitCacheSize('yt-player-media', 1000);
                            }).catch(() => {});
                        }
                        return response;
                    }).catch(() => cache.match(cacheKeyUrl.href, { ignoreSearch: true }).then(r => r || new Response('', { status: 503 })));
                });
            })
        );
        return;
    }

    // 2. Persistent Thumbnail Caching (URL-normalized strict Cache-First: zero background revalidation bandwidth)
    if (event.request.url.includes('/thumbnails/') || event.request.url.includes('.webp')) {
        if (event.request.url.includes('bypass=true')) return;

        event.respondWith(
            caches.open(THUMBS_CACHE).then(async (cache) => {
                let cached = await cache.match(event.request.url, { ignoreSearch: true });
                if (cached && (cached.type === 'opaque' || !cached.ok || cached.status !== 200 || cached.headers.get('X-Partial-Cached') === 'true')) {
                    await cache.delete(event.request.url, { ignoreSearch: true });
                    cached = null;
                } else if (cached && cached.headers.get('X-Thumb-Verified') !== '1') {
                    try {
                        const cLen = parseInt(cached.headers.get('Content-Length') || '0', 10);
                        const cBuf = await cached.clone().arrayBuffer();
                        const b = new Uint8Array(cBuf);
                        const looksTruncatedContainer = (
                            (b.length >= 12 && b[0] === 0x52 && b[1] === 0x49 && !isValidImageBytes(cBuf)) ||
                            (b.length >= 8 && b[0] === 0x89 && b[1] === 0x50 && !isValidImageBytes(cBuf)) ||
                            (b.length >= 3 && b[0] === 0xFF && b[1] === 0xD8 && !isValidImageBytes(cBuf))
                        );
                        if (cBuf.byteLength === 0 || (cLen > 0 && cBuf.byteLength < cLen) || looksTruncatedContainer) {
                            await cache.delete(event.request.url, { ignoreSearch: true });
                            cached = null;
                        } else {
                            const dims = parseWebpDims(new Uint8Array(cBuf, 0, Math.min(cBuf.byteLength, 32)));
                            const reHeaders = {
                                'Content-Type': cached.headers.get('Content-Type') || 'image/webp',
                                'Content-Length': String(cBuf.byteLength),
                                'X-Thumb-Verified': '1'
                            };
                            if (dims) reHeaders['X-Thumb-Dims'] = `${dims[0]}x${dims[1]}`;
                            const stamped = new Response(cBuf, { status: 200, headers: reHeaders });
                            await cache.put(event.request.url, stamped.clone());
                            cached = stamped;
                        }
                    } catch {
                        await cache.delete(event.request.url, { ignoreSearch: true });
                        cached = null;
                    }
                }

                const validCached = (cached && cached.type !== 'opaque' && cached.ok) ? cached : null;
                if (validCached) {
                    return validCached;
                }

                try {
                    const fetchOpts = { cache: 'no-store' };
                    if (event.request.signal) fetchOpts.signal = event.request.signal;
                    const response = await fetch(event.request, fetchOpts);
                    // Atomically verify complete image bytes before storing in THUMBS_CACHE (zero partial/corrupt writes)
                    if (response.ok && response.status !== 429 && response.type !== 'opaque') {
                        const cloned = response.clone();
                        const expectedLen = parseInt(response.headers.get('Content-Length') || '0', 10);
                        if (cloned.body && typeof cloned.body.getReader === 'function') {
                            const reader = cloned.body.getReader();
                            const chunks = [];
                            let totalBytes = 0;
                            let wasAborted = Boolean(event.request.signal && event.request.signal.aborted);
                            const onAbort = () => {
                                wasAborted = true;
                                try { reader.cancel().catch(() => {}); } catch (e) {}
                            };
                            if (event.request.signal) {
                                event.request.signal.addEventListener('abort', onAbort, { once: true });
                            }
                            (async () => {
                                try {
                                    while (!wasAborted) {
                                        const { done, value } = await reader.read();
                                        if (done || wasAborted) break;
                                        if (value && value.byteLength > 0) {
                                            chunks.push(value);
                                            totalBytes += value.byteLength;
                                        }
                                    }
                                    if (!wasAborted && !(event.request.signal && event.request.signal.aborted) && totalBytes > 0) {
                                        const merged = new Uint8Array(totalBytes);
                                        let off = 0;
                                        for (let i = 0; i < chunks.length; i++) {
                                            merged.set(chunks[i], off);
                                            off += chunks[i].byteLength;
                                        }
                                        if ((expectedLen === 0 || merged.byteLength >= expectedLen) && isValidImageBytes(merged.buffer)) {
                                            const dims = parseWebpDims(merged.subarray(0, Math.min(merged.byteLength, 32)));
                                            const writeHeaders = {
                                                'Content-Type': response.headers.get('Content-Type') || 'image/webp',
                                                'Content-Length': merged.byteLength.toString(),
                                                'X-Thumb-Verified': '1'
                                            };
                                            if (dims) writeHeaders['X-Thumb-Dims'] = `${dims[0]}x${dims[1]}`;
                                            cache.put(event.request.url, new Response(merged.buffer, {
                                                status: 200,
                                                headers: writeHeaders
                                            }));
                                            limitCacheSize(THUMBS_CACHE, 1000);
                                        }
                                    }
                                } catch (e) {
                                } finally {
                                    if (event.request.signal) {
                                        event.request.signal.removeEventListener('abort', onAbort);
                                    }
                                }
                            })();
                        } else {
                            const buf = await cloned.arrayBuffer();
                            if (event.request.signal && event.request.signal.aborted) {
                                return response;
                            }
                            if ((expectedLen === 0 || buf.byteLength >= expectedLen) && isValidImageBytes(buf)) {
                                const dims = parseWebpDims(new Uint8Array(buf, 0, Math.min(buf.byteLength, 32)));
                                const writeHeaders = {
                                    'Content-Type': response.headers.get('Content-Type') || 'image/webp',
                                    'Content-Length': String(buf.byteLength),
                                    'X-Thumb-Verified': '1'
                                };
                                if (dims) writeHeaders['X-Thumb-Dims'] = `${dims[0]}x${dims[1]}`;
                                cache.put(event.request.url, new Response(buf, { status: 200, headers: writeHeaders }));
                                limitCacheSize(THUMBS_CACHE, 1000);
                            }
                        }
                    }
                    return response;
                } catch (err) {
                    return new Response('', { status: 408, statusText: 'Thumbnail request failed' });
                }
            })
        );
        return;
    }

    if (event.request.url.startsWith('blob:')) return;

    // 3. Database JSON: True Stale-While-Revalidate Strategy with Dedicated DB_CACHE
    if (event.request.url.includes('_Playlist_Database.json')) {
        const cleanUrl = event.request.url.split('?')[0];
        // If request explicitly includes timestamp/version bypass (?t= or ?v=), fetch fresh from network with timeout and update DB_CACHE
        if (event.request.url.includes('?t=') || event.request.url.includes('?v=')) {
            event.respondWith(
                caches.open(DB_CACHE).then(async (dbCache) => {
                    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
                    const timeoutId = controller ? setTimeout(() => controller.abort(), 12000) : null;
                    const fetchOpts = { cache: 'no-store' };
                    if (controller) fetchOpts.signal = controller.signal;

                    try {
                        const response = await fetch(event.request, fetchOpts);
                        if (timeoutId) clearTimeout(timeoutId);
                        if (response.ok && response.status !== 429) {
                            const clone = response.clone();
                            dbCache.put(cleanUrl, clone);
                        } else if (!response.ok || response.status === 429) {
                            const cached = await dbCache.match(cleanUrl) || await caches.match(cleanUrl);
                            if (cached) return cached;
                        }
                        return response;
                    } catch (err) {
                        if (timeoutId) clearTimeout(timeoutId);
                        const cached = await dbCache.match(cleanUrl) || await caches.match(cleanUrl);
                        if (cached) return cached;
                        throw err;
                    }
                })
            );
            return;
        }

        // Standard request: Instant cached response with guaranteed background network revalidation (SWR)
        event.respondWith(
            caches.open(DB_CACHE).then(async (dbCache) => {
                const cached = await dbCache.match(cleanUrl) || await caches.match(cleanUrl);
                const networkFetch = fetch(event.request, { cache: 'no-store' }).then(response => {
                    if (response.ok && response.status !== 429) {
                        const clone = response.clone();
                        dbCache.put(cleanUrl, clone);
                    }
                    return response;
                }).catch(() => null);

                if (cached) {
                    event.waitUntil(networkFetch);
                    return cached;
                }
                const netRes = await networkFetch;
                return netRes || await dbCache.match(cleanUrl) || await caches.match(cleanUrl);
            })
        );
        return;
    }

    // 4. Lyrics (.lrc): Stale-While-Revalidate via yt-player-media (parallel network + O(1) exact before ignoreSearch)
    if (event.request.url.includes('/lyrics/') || event.request.url.includes('.lrc')) {
        if (event.request.url.includes('bypass=true')) return;

        const networkFetch = fetch(event.request, { cache: 'no-store' }).then(response => {
            if (response.ok && response.status !== 429) {
                const clone = response.clone();
                caches.open('yt-player-media').then(cache => cache.put(event.request, clone));
            }
            return response;
        }).catch(() => null);

        event.respondWith(
            caches.open('yt-player-media').then(cache => {
                return cache.match(event.request).then(exact => exact || cache.match(event.request, { ignoreSearch: true })).then(cached => {
                    if (cached) {
                        event.waitUntil(networkFetch);
                        return cached;
                    }
                    return networkFetch;
                });
            })
        );
        return;
    }

    // 5. Navigation Fallback: Always return cached App Shell for HTML document navigations
    if (event.request.mode === 'navigate') {
        const navUrl = new URL(event.request.url);
        if (navUrl.searchParams.has('v')) {
            event.respondWith(
                fetch(event.request).then(response => {
                    const contentType = response.headers.get('content-type') || '';
                    if (response.ok && contentType.includes('text/html') && !response.headers.get('cf-mitigated')) {
                        const cloneForActive = response.clone();
                        const cloneForRoot = response.clone();
                        const cloneForShell = response.clone();
                        caches.open(CACHE_NAME).then(cache => {
                            cache.put(event.request, cloneForActive);
                            cache.put('./', cloneForRoot);
                        });
                        caches.open(SHELL_CACHE).then(cache => cache.put('./', cloneForShell));
                        return response;
                    }
                    // Fallback to scoped cached App Shell on Cloudflare Error 1015 (429 rate limit) or non-200 responses
                    return matchScopedShell().then(cached => {
                        if (cached) return cached;
                        return new Response(
                            '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hausetape</title><meta http-equiv="refresh" content="2;url=./"></head><body style="background:#0a0a0f;color:#fff;display:flex;align-items:center;justify-content:center;height:100vh;font-family:sans-serif;margin:0;"><p>Updating application...</p><script>setTimeout(() => { window.location.replace("./"); }, 800);</script></body></html>',
                            { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } }
                        );
                    });
                }).catch(() => matchScopedShell(event.request))
            );
            return;
        }

        event.respondWith(
            matchScopedShell(event.request).then(cached => cached || fetch(event.request)).catch(() => matchScopedShell())
        );
        return;
    }

    // 6. For JSON/CSS/JS and static assets: Cache-first scoped to CACHE_NAME, no background revalidation
    event.respondWith(
        caches.open(CACHE_NAME).then(cache => {
            return cache.match(event.request).then(cached => {
                return cached || fetch(event.request).then(response => {
                    if (response.ok && !event.request.url.includes('/sync') && !event.request.url.includes('/status')) {
                        cache.put(event.request, response.clone());
                    }
                    return response;
                }).catch(() => {
                    return new Response('Network error occurred', { status: 408, headers: { 'Content-Type': 'text/plain' } });
                });
            });
        })
    );
});
