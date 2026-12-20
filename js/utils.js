    const baseUrl = ("__API_GATEWAY_URL__" || "").trim().replace(/\/+$/, "");
    const artworkSquareCache = new Map();
    const MAX_SQUARE_CACHE = 30;

    function setCachedSquareArtwork(trackId, url) {
        if (artworkSquareCache.has(trackId)) {
            artworkSquareCache.delete(trackId);
        } else if (artworkSquareCache.size >= MAX_SQUARE_CACHE) {
            for (const key of artworkSquareCache.keys()) {
                if (key !== window.lastPublishedTrackKey) {
                    const oldestUrl = artworkSquareCache.get(key);
                    if (oldestUrl && typeof oldestUrl === 'string' && oldestUrl.startsWith('blob:')) {
                        try { URL.revokeObjectURL(oldestUrl); } catch (e) {}
                    }
                    artworkSquareCache.delete(key);
                    break;
                }
            }
        }
        artworkSquareCache.set(trackId, url);
    }

    function damerauLevenshtein(s1, s2) {
        const m = s1.length, n = s2.length;
        if (Math.abs(m - n) > 2) return 99;
        const dp = Array.from({ length: m + 1 }, () => new Uint8Array(n + 1));
        for (let i = 0; i <= m; i++) dp[i][0] = i;
        for (let j = 0; j <= n; j++) dp[0][j] = j;
        for (let i = 1; i <= m; i++) {
            for (let j = 1; j <= n; j++) {
                const cost = s1.charCodeAt(i - 1) === s2.charCodeAt(j - 1) ? 0 : 1;
                let d = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
                if (i > 1 && j > 1 && s1.charCodeAt(i - 1) === s2.charCodeAt(j - 2) && s1.charCodeAt(i - 2) === s2.charCodeAt(j - 1)) {
                    d = Math.min(d, dp[i - 2][j - 2] + cost);
                }
                dp[i][j] = d;
            }
        }
        return dp[m][n];
    }

    function calculateFuzzyScore(query, titleRaw, channelRaw) {
        if (!query) return 0;
        const title = (titleRaw || "").toLowerCase();
        const channel = (channelRaw || "").toLowerCase();
        const combined = `${title} ${channel}`;

        // 1. Exact full match
        if (title === query) return 10000;
        if (combined === query) return 9000;

        // 2. Exact phrase substring
        const titleIdx = title.indexOf(query);
        if (titleIdx !== -1) {
            const isWordStart = (titleIdx === 0 || " -_([/{".includes(title[titleIdx - 1]));
            return 7000 + (isWordStart ? 1000 : 0) - titleIdx * 2;
        }
        const combIdx = combined.indexOf(query);
        if (combIdx !== -1) {
            return 5000 - combIdx * 2;
        }

        // 3. Acronym match (e.g. 'mtbmb' -> 'Music To Be Murdered By')
        const titleWords = title.match(/[a-z0-9]+/g) || [];
        const channelWords = channel.match(/[a-z0-9]+/g) || [];
        const allWords = titleWords.concat(channelWords);

        if (titleWords.length > 1) {
            const acronym = titleWords.map(w => w[0]).join("");
            if (query === acronym || (query.length >= 3 && acronym.includes(query))) {
                return 4500;
            }
        }

        // 4. Multi-token fuzzy match
        const tokens = query.split(/\s+/).filter(Boolean);
        if (tokens.length === 0) return 0;

        let totalTokenScore = 0;
        for (let t = 0; t < tokens.length; t++) {
            const token = tokens[t];
            const tLen = token.length;
            const maxDist = tLen <= 4 ? 1 : 2;
            let bestWordScore = 0;

            for (let w = 0; w < allWords.length; w++) {
                const word = allWords[w];
                if (word === token) {
                    bestWordScore = Math.max(bestWordScore, 1000);
                    break;
                } else if (word.startsWith(token)) {
                    bestWordScore = Math.max(bestWordScore, 800);
                } else if (word.includes(token)) {
                    bestWordScore = Math.max(bestWordScore, 600);
                } else if (tLen >= 3) {
                    const subW = word.slice(0, tLen);
                    const dist = damerauLevenshtein(token, subW);
                    if (dist <= maxDist) {
                        bestWordScore = Math.max(bestWordScore, 500 - dist * 100);
                    } else {
                        const distFull = damerauLevenshtein(token, word);
                        if (distFull <= maxDist) {
                            bestWordScore = Math.max(bestWordScore, 400 - distFull * 100);
                        }
                    }
                }
            }

            if (bestWordScore === 0 && tLen >= 3) {
                // Sequential subsequence match (e.g. 'gdzla' in 'godzilla')
                let ti = 0;
                for (let i = 0; i < combined.length; i++) {
                    if (combined[i] === token[ti]) {
                        ti++;
                        if (ti === tLen) break;
                    }
                }
                if (ti === tLen) {
                    bestWordScore = 300;
                }
            }

            if (bestWordScore > 0) {
                totalTokenScore += bestWordScore;
            } else {
                return 0; // All tokens must match
            }
        }

        return 2000 + totalTokenScore;
    }

    function getThumbUrl(track) {
        if (!track || !track.thumbnail_path) return null;
        const rawPath = String(track.thumbnail_path).split('?')[0];
        const cleanPath = rawPath.split('/').map(encodeURIComponent).join('/');
        const colorKey = track.color ? String(track.color).replace('#', '').trim() : '';
        const query = colorKey ? `?v=${encodeURIComponent(colorKey)}` : '';
        return `${baseUrl}/${cleanPath}${query}`;
    }

    function isCanvasRenderedNonBlank(ctx, width, height) {
        try {
            const pixels = ctx.getImageData(0, 0, width, height).data;
            const totalPixels = width * height;
            const stride = Math.max(1, Math.floor(totalPixels / 64));
            let hasOpaque = false;
            let hasNonBlack = false;
            for (let p = 0; p < totalPixels; p += stride) {
                const idx = p * 4;
                if (pixels[idx + 3] > 0) hasOpaque = true;
                if (pixels[idx] > 2 || pixels[idx + 1] > 2 || pixels[idx + 2] > 2) hasNonBlack = true;
                if (hasOpaque && hasNonBlack) return true;
            }
            return false;
        } catch (_) {
            return true;
        }
    }

    function renderBitmapSquareDataUrl(source, srcWidth, srcHeight, fullSourceAlreadyCropped = false) {
        const canvas = document.createElement('canvas');
        canvas.width = 256;
        canvas.height = 256;
        let ctx = null;
        try {
            ctx = canvas.getContext('2d', { willReadFrequently: true });
        } catch (_) {}
        if (!ctx) {
            ctx = canvas.getContext('2d');
        }
        if (!ctx) return null;
        ctx.clearRect(0, 0, 256, 256);
        if (fullSourceAlreadyCropped) {
            ctx.drawImage(source, 0, 0, 256, 256);
        } else {
            const size = Math.floor(Math.min(srcWidth, srcHeight));
            const sx = Math.floor((srcWidth - size) / 2);
            const sy = Math.floor((srcHeight - size) / 2);
            ctx.drawImage(source, sx, sy, size, size, 0, 0, 256, 256);
        }
        if (!isCanvasRenderedNonBlank(ctx, 256, 256)) {
            return null;
        }
        const dataUrl = canvas.toDataURL('image/jpeg', 0.80);
        return (dataUrl && dataUrl.startsWith('data:image/') && dataUrl.length > 1600) ? dataUrl : null;
    }

    function getArtworkMimeType(url) {
        if (!url) return 'image/jpeg';
        const lower = url.toLowerCase();
        if (lower.includes('.webp')) return 'image/webp';
        if (lower.includes('.png')) return 'image/png';
        return 'image/jpeg';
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
    window.isValidImageBytes = isValidImageBytes;

    function registerInFlightThumb(url, ctrl, trackId) {
        if (!url) return;
        window.inFlightThumbUrls = window.inFlightThumbUrls || new Set();
        window.inFlightThumbUrls.add(url);
        if (ctrl) {
            window.activeThumbAbortControllers = window.activeThumbAbortControllers || new Set();
            window.activeThumbAbortControllers.add(ctrl);
            window.inFlightThumbControllersByUrl = window.inFlightThumbControllersByUrl || new Map();
            let cSet = window.inFlightThumbControllersByUrl.get(url);
            if (!cSet) {
                cSet = new Set();
                window.inFlightThumbControllersByUrl.set(url, cSet);
            }
            cSet.add(ctrl);
        }
        if (trackId) {
            window.inFlightThumbTrackIds = window.inFlightThumbTrackIds || new Map();
            let set = window.inFlightThumbTrackIds.get(url);
            if (!set) {
                set = new Set();
                window.inFlightThumbTrackIds.set(url, set);
            }
            set.add(trackId);
        }
    }
    window.registerInFlightThumb = registerInFlightThumb;

    function unregisterInFlightThumb(url, ctrl) {
        if (url && window.inFlightThumbControllersByUrl) {
            if (ctrl) {
                const cSet = window.inFlightThumbControllersByUrl.get(url);
                if (cSet) {
                    cSet.delete(ctrl);
                    if (cSet.size === 0) window.inFlightThumbControllersByUrl.delete(url);
                }
            } else {
                window.inFlightThumbControllersByUrl.delete(url);
            }
        }
        if (url && window.inFlightThumbUrls) {
            const cSet = window.inFlightThumbControllersByUrl && window.inFlightThumbControllersByUrl.get(url);
            if (!cSet || cSet.size === 0) {
                window.inFlightThumbUrls.delete(url);
                if (window.inFlightThumbTrackIds) {
                    window.inFlightThumbTrackIds.delete(url);
                }
            }
        }
        if (ctrl && window.activeThumbAbortControllers) {
            window.activeThumbAbortControllers.delete(ctrl);
        }
    }
    window.unregisterInFlightThumb = unregisterInFlightThumb;

    function abortInFlightThumbUrl(url) {
        if (!url || typeof window === 'undefined') return false;
        let aborted = false;
        if (window.inFlightThumbControllersByUrl && window.inFlightThumbControllersByUrl.has(url)) {
            const cSet = Array.from(window.inFlightThumbControllersByUrl.get(url));
            window.inFlightThumbControllersByUrl.delete(url);
            for (const ctrl of cSet) {
                if (ctrl) {
                    try { ctrl.abort(); aborted = true; } catch (_) {}
                    if (window.activeThumbAbortControllers) {
                        window.activeThumbAbortControllers.delete(ctrl);
                    }
                }
            }
        }
        if (window.inFlightThumbUrls) window.inFlightThumbUrls.delete(url);
        if (window.inFlightThumbTrackIds) window.inFlightThumbTrackIds.delete(url);
        return aborted;
    }
    window.abortInFlightThumbUrl = abortInFlightThumbUrl;

    function unmarkTrackThumbCached(rawUrl) {
        if (!rawUrl || typeof rawUrl !== 'string') return;
        const clean = rawUrl.split('?')[0];
        if (window.cachedThumbUrlSet) {
            window.cachedThumbUrlSet.delete(rawUrl);
            window.cachedThumbUrlSet.delete(clean);
        }
        if (window.cachedThumbFilePaths) {
            try {
                const u = new URL(rawUrl, (typeof window !== 'undefined' && window.location) ? window.location.href : undefined);
                const path = decodeURIComponent(u.pathname.replace(/^\/+/, ''));
                if (path) {
                    window.cachedThumbFilePaths.delete(path);
                    const segs = path.split('/').filter(Boolean);
                    if (segs.length >= 2) window.cachedThumbFilePaths.delete(segs.slice(-2).join('/'));
                    if (segs.length >= 3) window.cachedThumbFilePaths.delete(segs.slice(-3).join('/'));
                }
            } catch (e) {
                const cleaned = clean.replace(/^\/+/, '');
                if (cleaned) window.cachedThumbFilePaths.delete(cleaned);
            }
        }
    }
    window.unmarkTrackThumbCached = unmarkTrackThumbCached;

    async function validateCachedThumbResponse(cache, reqKey, cachedResp) {
        if (!cachedResp || cachedResp.type === 'opaque' || !cachedResp.ok || cachedResp.status !== 200 || cachedResp.headers.get('X-Partial-Cached') === 'true') {
            if (cache && typeof cache.delete === 'function' && reqKey) {
                await cache.delete(reqKey, { ignoreSearch: true }).catch(() => {});
            }
            return null;
        }
        try {
            const buf = await cachedResp.clone().arrayBuffer();
            const expectedLen = parseInt(cachedResp.headers.get('Content-Length') || '0', 10);
            if ((expectedLen > 0 && buf.byteLength < expectedLen) || !isValidImageBytes(buf)) {
                if (cache && typeof cache.delete === 'function' && reqKey) {
                    await cache.delete(reqKey, { ignoreSearch: true }).catch(() => {});
                }
                return null;
            }
            const blob = new Blob([buf], { type: cachedResp.headers.get('Content-Type') || getArtworkMimeType(typeof reqKey === 'string' ? reqKey : (reqKey && reqKey.url)) });
            if (typeof createImageBitmap === 'function') {
                const bm = await createImageBitmap(blob);
                const validDims = Boolean(bm && bm.width > 0 && bm.height > 0);
                if (bm && typeof bm.close === 'function') bm.close();
                if (!validDims) {
                    if (cache && typeof cache.delete === 'function' && reqKey) {
                        await cache.delete(reqKey, { ignoreSearch: true }).catch(() => {});
                    }
                    return null;
                }
            }
            return blob;
        } catch (e) {
            if (cache && typeof cache.delete === 'function' && reqKey) {
                await cache.delete(reqKey, { ignoreSearch: true }).catch(() => {});
            }
            return null;
        }
    }
    window.validateCachedThumbResponse = validateCachedThumbResponse;

    const pendingSquareArtworkMap = new Map();
    const inFlightThumbAssetPromises = new Map();
    const LOW_THUMB_CONCURRENCY = 4;
    let activeLowThumbCount = 0;
    const lowThumbWaitQueue = [];
    let lowThumbGateTimer = null;
    const initialAudioFetchWaiters = [];

    function getLowThumbConcurrency() {
        const isMob = (typeof isMobileClient === 'function' && isMobileClient());
        const isSlow = (typeof isSlowNetwork === 'function' && isSlowNetwork());
        return (isMob && isSlow) ? 2 : LOW_THUMB_CONCURRENCY;
    }

    function isInitialAudioFetchActive() {
        return Boolean(typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer._activeInitialFetch);
    }

    function drainLowThumbQueue() {
        if (isInitialAudioFetchActive()) return;
        const limit = getLowThumbConcurrency();
        while (activeLowThumbCount < limit && lowThumbWaitQueue.length > 0) {
            const nextWaiter = lowThumbWaitQueue.shift();
            if (!nextWaiter || nextWaiter.settled) continue;
            nextWaiter.settled = true;
            if (typeof nextWaiter.cleanupSignal === 'function') nextWaiter.cleanupSignal();
            activeLowThumbCount += 1;
            nextWaiter.resolve({ acquired: true, isLowBudget: true });
        }
    }

    function scheduleLowThumbGateTimer() {
        if (lowThumbGateTimer) return;
        lowThumbGateTimer = setTimeout(() => {
            lowThumbGateTimer = null;
            if (!isInitialAudioFetchActive()) {
                drainLowThumbQueue();
            } else if (lowThumbWaitQueue.length > 0) {
                const limit = getLowThumbConcurrency();
                while (activeLowThumbCount < limit && lowThumbWaitQueue.length > 0) {
                    const nextWaiter = lowThumbWaitQueue.shift();
                    if (!nextWaiter || nextWaiter.settled) continue;
                    nextWaiter.settled = true;
                    if (typeof nextWaiter.cleanupSignal === 'function') nextWaiter.cleanupSignal();
                    activeLowThumbCount += 1;
                    nextWaiter.resolve({ acquired: true, isLowBudget: true });
                }
            }
        }, 2500);
    }

    function notifyInitialAudioFetchSettled() {
        if (lowThumbGateTimer) {
            clearTimeout(lowThumbGateTimer);
            lowThumbGateTimer = null;
        }
        drainLowThumbQueue();
        while (initialAudioFetchWaiters.length > 0) {
            const fn = initialAudioFetchWaiters.shift();
            if (typeof fn === 'function') {
                try { fn(); } catch (_) {}
            }
        }
    }

    function waitForInitialAudioFetch(maxMs = 2500) {
        if (!isInitialAudioFetchActive()) return Promise.resolve();
        return new Promise(resolve => {
            let done = false;
            let tId = null;
            const finish = () => {
                if (done) return;
                done = true;
                if (tId) clearTimeout(tId);
                const idx = initialAudioFetchWaiters.indexOf(finish);
                if (idx !== -1) initialAudioFetchWaiters.splice(idx, 1);
                resolve();
            };
            initialAudioFetchWaiters.push(finish);
            tId = setTimeout(finish, maxMs);
        });
    }

    function acquireLowThumbSlot(signal, canonKey) {
        if (signal && signal.aborted) {
            return Promise.resolve({ acquired: false, isLowBudget: false });
        }
        const limit = getLowThumbConcurrency();
        if (!isInitialAudioFetchActive() && activeLowThumbCount < limit) {
            activeLowThumbCount += 1;
            return Promise.resolve({ acquired: true, isLowBudget: true });
        }
        return new Promise(resolve => {
            const waiter = { canonKey, settled: false, resolve, onAbort: null };
            waiter.onAbort = () => {
                if (waiter.settled) return;
                waiter.settled = true;
                const idx = lowThumbWaitQueue.indexOf(waiter);
                if (idx !== -1) lowThumbWaitQueue.splice(idx, 1);
                resolve({ acquired: false, isLowBudget: false });
            };
            if (signal) {
                signal.addEventListener('abort', waiter.onAbort, { once: true });
            }
            waiter.cleanupSignal = () => {
                if (signal && waiter.onAbort) {
                    try { signal.removeEventListener('abort', waiter.onAbort); } catch (_) {}
                }
            };
            lowThumbWaitQueue.push(waiter);
            if (isInitialAudioFetchActive()) {
                scheduleLowThumbGateTimer();
            }
        });
    }

    function promoteLowThumbQueueKey(canonKey) {
        if (!canonKey || lowThumbWaitQueue.length === 0) return;
        for (let i = lowThumbWaitQueue.length - 1; i >= 0; i--) {
            const waiter = lowThumbWaitQueue[i];
            if (waiter && waiter.canonKey === canonKey && !waiter.settled) {
                waiter.settled = true;
                lowThumbWaitQueue.splice(i, 1);
                if (typeof waiter.cleanupSignal === 'function') waiter.cleanupSignal();
                waiter.resolve({ acquired: true, isLowBudget: false });
            }
        }
    }

    function releaseLowThumbSlot(slotResult) {
        if (slotResult && slotResult.isLowBudget && activeLowThumbCount > 0) {
            activeLowThumbCount -= 1;
        }
        drainLowThumbQueue();
    }

    if (typeof window !== 'undefined') {
        window.getLowThumbConcurrency = getLowThumbConcurrency;
        window.notifyInitialAudioFetchSettled = notifyInitialAudioFetchSettled;
        window.waitForInitialAudioFetch = waitForInitialAudioFetch;
    }

    function normalizeThumbUrlKey(rawUrl) {
        if (!rawUrl || typeof rawUrl !== 'string') return '';
        return rawUrl
            .replace(/([?&])bypass=true(&|$)/g, (_, sep, trail) => (trail === '&' ? sep : ''))
            .replace(/[?&]$/, '');
    }
    window.normalizeThumbUrlKey = normalizeThumbUrlKey;

    function loadImageFromSrc(src, revokeFn = null) {
        return new Promise((resolve, reject) => {
            if (!src || typeof Image === 'undefined') {
                if (revokeFn) revokeFn();
                reject(new Error('Image decoding unavailable'));
                return;
            }
            const img = new Image();
            let settled = false;
            const revoke = () => {
                if (revokeFn) {
                    const fn = revokeFn;
                    revokeFn = null;
                    try { fn(); } catch (_) {}
                }
            };
            const finish = (ok, val) => {
                if (settled) return;
                settled = true;
                img.onload = null;
                img.onerror = null;
                if (ok) {
                    resolve({ img: val, revoke });
                } else {
                    revoke();
                    reject(val);
                }
            };
            const acceptLoaded = () => {
                if (img.naturalWidth > 0 && img.naturalHeight > 0) finish(true, img);
                else finish(false, new Error('Invalid image dimensions'));
            };
            img.onload = () => {
                if (typeof img.decode === 'function') {
                    let tId = null;
                    const timeoutP = new Promise(resolve => { tId = setTimeout(resolve, 400); });
                    Promise.race([img.decode(), timeoutP])
                        .catch(() => {})
                        .then(() => {
                            if (tId) clearTimeout(tId);
                            acceptLoaded();
                        });
                } else {
                    acceptLoaded();
                }
            };
            img.onerror = () => finish(false, new Error('Image load failed'));
            img.src = src;
        });
    }

    function loadImageFromBlob(blob) {
        if (!blob || typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') {
            return Promise.reject(new Error('Object URL unavailable'));
        }
        const objUrl = URL.createObjectURL(blob);
        return loadImageFromSrc(objUrl, () => URL.revokeObjectURL(objUrl));
    }

    async function blobToSquareDataUrl(blob) {
        if (!blob) return null;
        let knownW = 0;
        let knownH = 0;
        let bitmap = null;
        if (typeof createImageBitmap === 'function') {
            try {
                bitmap = await createImageBitmap(blob);
                if (bitmap && bitmap.width > 0 && bitmap.height > 0) {
                    knownW = bitmap.width;
                    knownH = bitmap.height;
                }
            } catch (_) {
                bitmap = null;
            }
        }
        try {
            if (knownW > 0 && knownH > 0) {
                const isAlreadySquare = Math.abs(knownW - knownH) <= Math.max(4, Math.max(knownW, knownH) * 0.05);
                if (isAlreadySquare) {
                    return blobToDataUrl(blob);
                }
            }

            // 1. Decode via <img> + img.decode() from object URL (verified non-blank)
            let loaded = null;
            try {
                loaded = await loadImageFromBlob(blob);
                const w = loaded.img.naturalWidth;
                const h = loaded.img.naturalHeight;
                if (Math.abs(w - h) <= Math.max(4, Math.max(w, h) * 0.05)) {
                    return blobToDataUrl(blob);
                }
                const imgDataUrl = renderBitmapSquareDataUrl(loaded.img, w, h);
                if (imgDataUrl) return imgDataUrl;
                knownW = knownW || w;
                knownH = knownH || h;
            } catch (_) {
            } finally {
                if (loaded && typeof loaded.revoke === 'function') loaded.revoke();
            }

            // 2. Retry via <img> + img.decode() from inline data URL (bypasses blob: WebP readback bugs)
            let loadedData = null;
            let rawDataUrl = null;
            try {
                rawDataUrl = await blobToDataUrl(blob);
                if (rawDataUrl) {
                    loadedData = await loadImageFromSrc(rawDataUrl);
                    const dw = loadedData.img.naturalWidth;
                    const dh = loadedData.img.naturalHeight;
                    const dataUrlCrop = renderBitmapSquareDataUrl(loadedData.img, dw, dh);
                    if (dataUrlCrop) return dataUrlCrop;
                    knownW = knownW || dw;
                    knownH = knownH || dh;
                }
            } catch (_) {
            } finally {
                if (loadedData && typeof loadedData.revoke === 'function') loadedData.revoke();
            }

            // 3. Retry via pre-cropped ImageBitmap (3-arg drawImage) and full bitmap fallback
            if (typeof createImageBitmap === 'function' && knownW > 0 && knownH > 0) {
                let croppedBm = null;
                try {
                    const size = Math.floor(Math.min(knownW, knownH));
                    const sx = Math.floor((knownW - size) / 2);
                    const sy = Math.floor((knownH - size) / 2);
                    croppedBm = await createImageBitmap(blob, sx, sy, size, size, { resizeWidth: 256, resizeHeight: 256 });
                    const croppedUrl = renderBitmapSquareDataUrl(croppedBm, 256, 256, true);
                    if (croppedUrl) return croppedUrl;
                } catch (_) {
                } finally {
                    if (croppedBm && typeof croppedBm.close === 'function') croppedBm.close();
                }
            }
            if (bitmap && bitmap.width > 0 && bitmap.height > 0) {
                const bmUrl = renderBitmapSquareDataUrl(bitmap, bitmap.width, bitmap.height);
                if (bmUrl) return bmUrl;
            }

            // Never emit a solid 1547-byte blank JPEG into MediaMetadata; fall back to verified raw image data URL.
            return rawDataUrl || blobToDataUrl(blob);
        } finally {
            if (bitmap && typeof bitmap.close === 'function') bitmap.close();
        }
    }

    /** Single-flight thumbnail fetcher checking yt-player-thumbs CacheStorage before issuing one bypass=true network request. */
    async function resolveOrFetchThumbAsset(thumbUrl, options = {}) {
        if (!thumbUrl) return null;
        const {
            parentSignal = null,
            trackId = null,
            thumbsCache = null,
            allowWhenThumbsDisabled = false,
            checkThumbGen = false,
            validateBitmap = false,
            priority = 'low',
            fetcher = null
        } = options;
        const reqPriority = (priority === 'auto' || priority === 'high') ? priority : 'low';

        if (!allowWhenThumbsDisabled && typeof thumbsDisabled !== 'undefined' && thumbsDisabled) {
            return null;
        }
        if (parentSignal && parentSignal.aborted) {
            return null;
        }

        const startGen = (typeof window !== 'undefined' && window.thumbLoadGeneration) ? window.thumbLoadGeneration : 0;
        const isUiStale = () => {
            if (!allowWhenThumbsDisabled && typeof thumbsDisabled !== 'undefined' && thumbsDisabled) return true;
            if (checkThumbGen && (((typeof window !== 'undefined' ? window.thumbLoadGeneration : 0) || 0) !== startGen)) return true;
            return false;
        };

        const canonKey = normalizeThumbUrlKey(thumbUrl) || thumbUrl;
        let entry = inFlightThumbAssetPromises.get(canonKey);
        const canJoinExisting = Boolean(
            entry
            && entry.ctrl
            && !entry.ctrl.signal.aborted
            && (!checkThumbGen || entry.gen === startGen)
        );

        let onParentAbort = null;
        const attachParentSignal = (targetEntry) => {
            if (!parentSignal) return true;
            onParentAbort = () => {
                targetEntry.activeWaiters = Math.max(0, targetEntry.activeWaiters - 1);
                if (targetEntry.activeWaiters <= 0) {
                    try { targetEntry.ctrl.abort(); } catch (_) {}
                }
            };
            if (parentSignal.aborted) {
                onParentAbort();
                return false;
            }
            parentSignal.addEventListener('abort', onParentAbort, { once: true });
            return true;
        };

        if (canJoinExisting) {
            entry.activeWaiters += 1;
            registerInFlightThumb(thumbUrl, entry.ctrl, trackId);
            if (!attachParentSignal(entry)) return null;
            if (reqPriority !== 'low') {
                entry.priority = reqPriority;
                promoteLowThumbQueueKey(canonKey);
            }
            try {
                const asset = await entry.promise;
                if (!asset || (parentSignal && parentSignal.aborted) || isUiStale()) return null;
                return asset;
            } finally {
                if (parentSignal && onParentAbort) {
                    try { parentSignal.removeEventListener('abort', onParentAbort); } catch (_) {}
                }
            }
        }

        // Register controller synchronously so abortInFlightThumbUrl / stripActiveThumbnailRequests see it immediately.
        const ctrl = new AbortController();
        registerInFlightThumb(thumbUrl, ctrl, trackId);
        entry = { ctrl, gen: startGen, activeWaiters: 1, priority: reqPriority, promise: null };
        inFlightThumbAssetPromises.set(canonKey, entry);

        if (!attachParentSignal(entry)) {
            if (inFlightThumbAssetPromises.get(canonKey) === entry) {
                inFlightThumbAssetPromises.delete(canonKey);
            }
            unregisterInFlightThumb(thumbUrl, ctrl);
            return null;
        }

        entry.promise = (async () => {
            try {
                let targetCache = thumbsCache || null;
                if (!targetCache && typeof caches !== 'undefined' && caches && typeof caches.open === 'function') {
                    try {
                        targetCache = await caches.open('yt-player-thumbs');
                    } catch (_) {
                        targetCache = null;
                    }
                }

                if (targetCache && typeof targetCache.match === 'function') {
                    try {
                        const cached = await targetCache.match(thumbUrl, { ignoreSearch: true });
                        if (cached && cached.ok && cached.type !== 'opaque' && cached.headers.get('X-Partial-Cached') !== 'true') {
                            const cType = (cached.headers && cached.headers.get && cached.headers.get('Content-Type')) || getArtworkMimeType(thumbUrl);
                            if (cached.headers && cached.headers.get && cached.headers.get('X-Thumb-Verified') === '1') {
                                const cBuf = await cached.arrayBuffer();
                                if (cBuf && cBuf.byteLength > 0) {
                                    markTrackThumbCached(thumbUrl);
                                    return { buf: cBuf, contentType: cType, fromCache: true };
                                }
                                if (typeof targetCache.delete === 'function') {
                                    await targetCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                                }
                            } else {
                                const cBuf = await cached.arrayBuffer();
                                const cLen = parseInt((cached.headers && cached.headers.get && cached.headers.get('Content-Length')) || '0', 10);
                                if (cBuf && cBuf.byteLength > 0 && (cLen === 0 || cBuf.byteLength >= cLen) && isValidImageBytes(cBuf)) {
                                    if (validateBitmap && typeof createImageBitmap === 'function') {
                                        const bm = await createImageBitmap(new Blob([cBuf], { type: cType }));
                                        const validDims = Boolean(bm && bm.width > 0 && bm.height > 0);
                                        const bmDims = validDims ? `${bm.width}x${bm.height}` : '';
                                        if (bm && typeof bm.close === 'function') bm.close();
                                        if (!validDims) {
                                            if (typeof targetCache.delete === 'function') {
                                                await targetCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                                            }
                                        } else {
                                            if (typeof targetCache.put === 'function') {
                                                const stampedHeaders = {
                                                    'Content-Type': cType,
                                                    'Content-Length': String(cBuf.byteLength),
                                                    'X-Thumb-Verified': '1'
                                                };
                                                if (bmDims) stampedHeaders['X-Thumb-Dims'] = bmDims;
                                                await targetCache.put(thumbUrl, new Response(cBuf, { status: 200, headers: stampedHeaders })).catch(() => {});
                                            }
                                            markTrackThumbCached(thumbUrl);
                                            return { buf: cBuf, contentType: cType, fromCache: true };
                                        }
                                    } else {
                                        if (typeof targetCache.put === 'function') {
                                            await targetCache.put(thumbUrl, new Response(cBuf, {
                                                status: 200,
                                                headers: {
                                                    'Content-Type': cType,
                                                    'Content-Length': String(cBuf.byteLength),
                                                    'X-Thumb-Verified': '1'
                                                }
                                            })).catch(() => {});
                                        }
                                        markTrackThumbCached(thumbUrl);
                                        return { buf: cBuf, contentType: cType, fromCache: true };
                                    }
                                } else if (typeof targetCache.delete === 'function') {
                                    await targetCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                                }
                            }
                        } else if (cached && typeof targetCache.delete === 'function') {
                            await targetCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                        }
                    } catch (_) {}
                }

                if (ctrl.signal.aborted || isUiStale()) return null;

                let lowSlot = null;
                if (entry.priority === 'low') {
                    lowSlot = await acquireLowThumbSlot(ctrl.signal, canonKey);
                    if (!lowSlot || !lowSlot.acquired || ctrl.signal.aborted || isUiStale()) {
                        return null;
                    }
                }

                const effectivePriority = entry.priority || reqPriority;
                let tRes;
                const url = thumbUrl;
                try {
                    if (typeof fetcher === 'function') {
                        tRes = await fetcher(url, ctrl, effectivePriority);
                    } else {
                        const fetchUrl = thumbUrl.includes('?') ? `${thumbUrl}&bypass=true` : `${thumbUrl}?bypass=true`;
                        if (ctrl) {
                            tRes = (effectivePriority === 'low')
                                ? await fetch(fetchUrl, { signal: ctrl.signal, priority: 'low' })
                                : await fetch(fetchUrl, { signal: ctrl.signal, priority: effectivePriority });
                        } else {
                            tRes = (effectivePriority === 'low')
                                ? await fetch(url, { priority: 'low' })
                                : await fetch(url, { priority: effectivePriority });
                        }
                    }

                    if (typeof window !== 'undefined') {
                        window._lastThumbHttpStatusMap = window._lastThumbHttpStatusMap || new Map();
                        if (tRes && tRes.ok && tRes.status === 200 && tRes.type !== 'opaque') {
                            window._lastThumbHttpStatusMap.delete(canonKey);
                        } else {
                            window._lastThumbHttpStatusMap.set(canonKey, tRes ? (tRes.status || 0) : 0);
                        }
                    }
                    if (!tRes || !tRes.ok || tRes.status !== 200 || tRes.type === 'opaque' || ctrl.signal.aborted || isUiStale()) {
                        return null;
                    }
                    var buf = await tRes.arrayBuffer();
                } finally {
                    if (lowSlot) {
                        releaseLowThumbSlot(lowSlot);
                    }
                }
                if (ctrl.signal.aborted || isUiStale()) return null;

                const expectedLen = parseInt((tRes.headers && tRes.headers.get && tRes.headers.get('Content-Length')) || '0', 10);
                if ((expectedLen > 0 && buf.byteLength < expectedLen) || !isValidImageBytes(buf)) {
                    if (targetCache && typeof targetCache.delete === 'function') {
                        await targetCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                    }
                    return null;
                }

                const cType = (tRes.headers && tRes.headers.get && tRes.headers.get('Content-Type')) || getArtworkMimeType(thumbUrl);
                let verifiedDims = '';
                if (validateBitmap && typeof createImageBitmap === 'function') {
                    const bm = await createImageBitmap(new Blob([buf], { type: cType }));
                    const validDims = Boolean(bm && bm.width > 0 && bm.height > 0);
                    if (validDims) verifiedDims = `${bm.width}x${bm.height}`;
                    if (bm && typeof bm.close === 'function') bm.close();
                    if (!validDims || ctrl.signal.aborted || isUiStale()) return null;
                }

                if (targetCache && typeof targetCache.put === 'function' && !ctrl.signal.aborted && !isUiStale()) {
                    const writeHeaders = {
                        'Content-Type': cType,
                        'Content-Length': String(buf.byteLength),
                        'X-Thumb-Verified': '1'
                    };
                    if (verifiedDims) writeHeaders['X-Thumb-Dims'] = verifiedDims;
                    const fullRes = new Response(buf, {
                        status: 200,
                        headers: writeHeaders
                    });
                    await targetCache.put(thumbUrl, fullRes.clone()).catch(() => {});
                    markTrackThumbCached(thumbUrl);
                }

                return { buf, contentType: cType, fromCache: false };
            } catch (e) {
                return null;
            } finally {
                if (inFlightThumbAssetPromises.get(canonKey) === entry) {
                    inFlightThumbAssetPromises.delete(canonKey);
                }
                unregisterInFlightThumb(thumbUrl, ctrl);
            }
        })();

        try {
            const asset = await entry.promise;
            if (!asset || (parentSignal && parentSignal.aborted) || isUiStale()) return null;
            return asset;
        } finally {
            if (parentSignal && onParentAbort) {
                try { parentSignal.removeEventListener('abort', onParentAbort); } catch (_) {}
            }
        }
    }
    window.resolveOrFetchThumbAsset = resolveOrFetchThumbAsset;

    async function cacheSquareArtworkFromBytes(url, trackId, buf, contentType, enforceUiActive = false) {
        if (!url || !trackId || !buf) return null;
        if (artworkSquareCache.has(trackId)) return artworkSquareCache.get(trackId);
        const startGen = (typeof window !== 'undefined' && window.thumbLoadGeneration) ? window.thumbLoadGeneration : 0;
        const sqKey = `sq:${trackId}`;
        if (pendingSquareArtworkMap.has(sqKey)) {
            return pendingSquareArtworkMap.get(sqKey);
        }
        const task = (async () => {
            try {
                const cType = contentType || getArtworkMimeType(url);
                const blob = new Blob([buf], { type: cType });
                const dataUrl = await blobToSquareDataUrl(blob);
                if (enforceUiActive && ((typeof thumbsDisabled !== 'undefined' && thumbsDisabled) || (((typeof window !== 'undefined' ? window.thumbLoadGeneration : 0) || 0) !== startGen))) {
                    return null;
                }
                if (dataUrl && dataUrl.startsWith('data:image/')) {
                    if (typeof markTrackThumbCached === 'function') markTrackThumbCached(url);
                    setCachedSquareArtwork(trackId, dataUrl);
                    return dataUrl;
                }
                return null;
            } catch (e) {
                return null;
            } finally {
                pendingSquareArtworkMap.delete(sqKey);
            }
        })();
        pendingSquareArtworkMap.set(sqKey, task);
        return task;
    }
    window.cacheSquareArtworkFromBytes = cacheSquareArtworkFromBytes;

    async function fetchAndCacheValidThumb(thumbsCache, thumbUrl, parentSignal, trackId) {
        const asset = await resolveOrFetchThumbAsset(thumbUrl, {
            parentSignal,
            trackId,
            thumbsCache,
            allowWhenThumbsDisabled: true,
            checkThumbGen: false,
            validateBitmap: true
        });
        if (!asset || !asset.buf) return null;
        return new Response(asset.buf, {
            status: 200,
            headers: {
                'Content-Type': asset.contentType || getArtworkMimeType(thumbUrl),
                'Content-Length': String(asset.buf.byteLength),
                'X-Thumb-Verified': '1'
            }
        });
    }
    window.fetchAndCacheValidThumb = fetchAndCacheValidThumb;

    async function purgePartialCachedThumbs(explicitUrls = []) {
        if (typeof caches === 'undefined') return;
        try {
            const thumbsCache = await caches.open('yt-player-thumbs');
            const cleanExplicit = new Set();
            for (const u of explicitUrls) {
                if (!u || typeof u !== 'string') continue;
                cleanExplicit.add(u.split('?')[0]);
                unmarkTrackThumbCached(u);
                if (typeof thumbsCache.delete === 'function') {
                    await thumbsCache.delete(u, { ignoreSearch: true }).catch(() => {});
                }
            }
            const keys = await thumbsCache.keys();
            for (const keyReq of keys) {
                const kUrl = keyReq && keyReq.url ? keyReq.url : String(keyReq || '');
                const kClean = kUrl.split('?')[0];
                if (cleanExplicit.has(kClean)) {
                    if (typeof thumbsCache.delete === 'function') {
                        await thumbsCache.delete(keyReq, { ignoreSearch: true }).catch(() => {});
                    }
                    unmarkTrackThumbCached(kUrl);
                    continue;
                }
                const res = await thumbsCache.match(keyReq);
                if (!res) continue;
                const validBlob = await validateCachedThumbResponse(thumbsCache, keyReq, res);
                if (!validBlob) {
                    unmarkTrackThumbCached(kUrl);
                }
            }
            if (typeof refreshCachedThumbUrls === 'function') {
                await refreshCachedThumbUrls();
            }
        } catch (e) {}
    }
    window.purgePartialCachedThumbs = purgePartialCachedThumbs;

    function blobToDataUrl(blob) {
        return new Promise((resolve, reject) => {
            try {
                const reader = new FileReader();
                reader.onloadend = () => resolve(typeof reader.result === 'string' ? reader.result : null);
                reader.onerror = () => reject(reader.error || new Error('FileReader failed'));
                reader.readAsDataURL(blob);
            } catch (e) {
                reject(e);
            }
        });
    }

    async function getSquareArtwork(url, trackId, callback) {
        if (!url || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled)) {
            if (typeof callback === 'function') callback(null);
            return;
        }
        if (artworkSquareCache.has(trackId)) {
            if (typeof callback === 'function') callback(artworkSquareCache.get(trackId));
            return;
        }
        const startGen = window.thumbLoadGeneration || 0;
        try {
            const asset = await resolveOrFetchThumbAsset(url, {
                trackId,
                allowWhenThumbsDisabled: false,
                checkThumbGen: true,
                validateBitmap: true,
                priority: 'auto'
            });
            if (!asset || !asset.buf || (window.thumbLoadGeneration || 0) !== startGen || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled)) {
                return;
            }
            const dataUrl = await cacheSquareArtworkFromBytes(url, trackId, asset.buf, asset.contentType, true);
            if ((window.thumbLoadGeneration || 0) !== startGen || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled)) {
                return;
            }
            if (typeof callback === 'function') callback(dataUrl || null);
        } catch (err) {
            if ((window.thumbLoadGeneration || 0) !== startGen || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled)) {
                return;
            }
            if (typeof callback === 'function') callback(null);
        }
    }
    window.clearPendingSquareArtwork = function(trackIdsOrUrls) {
        if (!trackIdsOrUrls) {
            pendingSquareArtworkMap.clear();
            return;
        }
        for (const key of trackIdsOrUrls) {
            pendingSquareArtworkMap.delete(key);
            pendingSquareArtworkMap.delete(`sq:${key}`);
        }
    };

    async function getCachedSquareArtwork(trackId, thumbUrl, callback) {
        if (!trackId) {
            if (typeof callback === 'function') callback(null);
            return;
        }
        if (artworkSquareCache.has(trackId)) {
            if (typeof callback === 'function') callback(artworkSquareCache.get(trackId));
            return;
        }
        if (!thumbUrl || !('caches' in window)) {
            if (typeof callback === 'function') callback(null);
            return;
        }
        const startGen = window.thumbLoadGeneration || 0;
        let inFlight = pendingSquareArtworkMap.get(trackId);
        if (!inFlight) {
            inFlight = (async () => {
                try {
                    const cache = await caches.open('yt-player-thumbs');
                    let cachedResp = await cache.match(thumbUrl, { ignoreSearch: true });
                    let matchCache = cache;
                    if (!cachedResp) {
                        cachedResp = await caches.match(thumbUrl, { ignoreSearch: true });
                        matchCache = null;
                    }
                    if (!cachedResp || cachedResp.type === 'opaque' || !cachedResp.ok) {
                        if (cachedResp && cachedResp.type === 'opaque' && matchCache && typeof matchCache.delete === 'function') {
                            await matchCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                        }
                        unmarkTrackThumbCached(thumbUrl);
                        return null;
                    }
                    const blob = await validateCachedThumbResponse(matchCache || cache, thumbUrl, cachedResp);
                    if (!blob) {
                        unmarkTrackThumbCached(thumbUrl);
                        artworkSquareCache.delete(trackId);
                        return null;
                    }
                    if ((window.thumbLoadGeneration || 0) !== startGen) {
                        return null;
                    }
                    const dataUrl = await blobToSquareDataUrl(blob);
                    if (!dataUrl || !dataUrl.startsWith('data:image/')) return null;
                    if (typeof markTrackThumbCached === 'function') markTrackThumbCached(thumbUrl);
                    setCachedSquareArtwork(trackId, dataUrl);
                    return dataUrl;
                } catch (e) {
                    return null;
                } finally {
                    pendingSquareArtworkMap.delete(trackId);
                }
            })();
            pendingSquareArtworkMap.set(trackId, inFlight);
        }
        const resolved = await inFlight;
        if (typeof callback === 'function') callback(resolved);
    }

    function markTrackThumbCached(rawUrl, targetUrlSet = window.cachedThumbUrlSet, targetFilePaths = window.cachedThumbFilePaths) {
        if (!rawUrl || typeof rawUrl !== 'string') return;
        const urlSet = targetUrlSet || (window.cachedThumbUrlSet = new Set());
        const filePaths = targetFilePaths || (window.cachedThumbFilePaths = new Set());
        urlSet.add(rawUrl);
        const clean = rawUrl.split('?')[0];
        urlSet.add(clean);
        try {
            const u = new URL(rawUrl, (typeof window !== 'undefined' && window.location) ? window.location.href : undefined);
            const path = decodeURIComponent(u.pathname.replace(/^\/+/, ''));
            if (path) {
                filePaths.add(path);
                const segments = path.split('/').filter(Boolean);
                if (segments.length >= 2) {
                    filePaths.add(segments.slice(-2).join('/'));
                }
                if (segments.length >= 3) {
                    filePaths.add(segments.slice(-3).join('/'));
                }
            }
        } catch (e) {
            const cleaned = clean.replace(/^\/+/, '');
            if (cleaned) filePaths.add(cleaned);
        }
    }
    window.markTrackThumbCached = markTrackThumbCached;

    async function refreshCachedThumbUrls() {
        if (typeof window === 'undefined' || !('caches' in window)) return new Set();
        try {
            const thumbsCache = await caches.open('yt-player-thumbs');
            const keys = await thumbsCache.keys();
            const urlSet = new Set();
            const filePaths = new Set();
            for (let i = 0; i < keys.length; i++) {
                markTrackThumbCached(keys[i].url, urlSet, filePaths);
            }
            window.cachedThumbUrlSet = urlSet;
            window.cachedThumbFilePaths = filePaths;
            return urlSet;
        } catch (e) {
            return window.cachedThumbUrlSet || new Set();
        }
    }
    window.refreshCachedThumbUrls = refreshCachedThumbUrls;

    function isTrackThumbCached(track, cacheSet = window.cachedThumbUrlSet) {
        if (!track) return false;
        if (track.id && typeof artworkSquareCache !== 'undefined' && artworkSquareCache.has(track.id)) {
            return true;
        }
        const url = (typeof getThumbUrl === 'function') ? getThumbUrl(track) : null;
        if (!url) return false;
        if (cacheSet && cacheSet.has(url)) return true;
        const cleanUrl = url.split('?')[0];
        if (cacheSet && cacheSet.has(cleanUrl)) return true;
        const filePaths = window.cachedThumbFilePaths;
        if (filePaths && track.thumbnail_path) {
            const rawThumb = String(track.thumbnail_path).split('?')[0].replace(/^\/+/, '');
            if (filePaths.has(rawThumb)) return true;
            try {
                const u = new URL(cleanUrl, (typeof window !== 'undefined' && window.location) ? window.location.href : undefined);
                const path = decodeURIComponent(u.pathname.replace(/^\/+/, ''));
                if (filePaths.has(path)) return true;
                const segments = path.split('/').filter(Boolean);
                if (segments.length >= 3 && filePaths.has(segments.slice(-3).join('/'))) return true;
            } catch (e) {}
        }
        return false;
    }
    window.isTrackThumbCached = isTrackThumbCached;

    function prewarmCachedSquareArtwork(track) {
        if (!track || !track.id) return;
        if (typeof artworkSquareCache !== 'undefined' && artworkSquareCache.has(track.id)) return;
        if (!isTrackThumbCached(track)) return;
        const thumbUrl = getThumbUrl(track);
        if (thumbUrl && typeof getCachedSquareArtwork === 'function') {
            getCachedSquareArtwork(track.id, thumbUrl, () => {});
        }
    }
    window.prewarmCachedSquareArtwork = prewarmCachedSquareArtwork;

    function getAudioUrl(track) { return `${baseUrl}/${track.file_path.split('/').map(encodeURIComponent).join('/')}`; }
    function formatTime(seconds) {
        if (isNaN(seconds) || seconds === Infinity) return "0:00";
        const mins = Math.floor(seconds / 60);
        const secs = Math.floor(seconds % 60);
        return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
    }
    function parseISODuration(pt) {
        if (!pt) return 0;
        if (typeof pt === 'number' && !isNaN(pt) && isFinite(pt)) return Math.floor(pt);
        // If it's already a number or a numeric string, just return it
        if (!isNaN(pt)) return parseInt(pt, 10);
        
        const str = String(pt).trim();
        if (str.includes(':')) {
            const parts = str.split(':').map(p => parseInt(p, 10));
            if (parts.length === 2 && !isNaN(parts[0]) && !isNaN(parts[1])) {
                return parts[0] * 60 + parts[1];
            } else if (parts.length === 3 && !isNaN(parts[0]) && !isNaN(parts[1]) && !isNaN(parts[2])) {
                return parts[0] * 3600 + parts[1] * 60 + parts[2];
            }
        }
        
        const match = str.match(/PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?/);
        if (!match) return 0;
        const h = parseInt(match[1] || 0, 10);
        const m = parseInt(match[2] || 0, 10);
        const s = parseInt(match[3] || 0, 10);
        return h * 3600 + m * 60 + s;
    }
    function getVibrantFallbackColor(key) {
        if (!key) return '#8c73ff';
        let hash = 0;
        const str = String(key);
        for (let i = 0; i < str.length; i++) {
            hash = (hash << 5) - hash + str.charCodeAt(i);
            hash |= 0;
        }
        const vibrantPalette = [
            '#ff5376', '#ff6b4a', '#ff9f1c', '#ffb703',
            '#06d6a0', '#2ec4b6', '#00b4d8', '#3a86ff',
            '#7209b7', '#9d4edd', '#b5179e', '#f72585',
            '#4cc9f0', '#48cae4', '#52b788', '#f48c06'
        ];
        const index = Math.abs(hash) % vibrantPalette.length;
        return vibrantPalette[index];
    }
    window.getVibrantFallbackColor = getVibrantFallbackColor;

    function getTrackColor(track) {
        if (!track) return '#8c73ff';
        if (track.color && track.color !== '#000000' && track.color !== '#8c73ff') {
            return track.color;
        }
        if (track.id && dominantColorCache.has(track.id)) {
            const cached = dominantColorCache.get(track.id);
            if (cached && cached !== '#000000' && cached !== '#8c73ff') return cached;
        }
        const fallbackColor = getVibrantFallbackColor(track.id || track.title);
        track.color = fallbackColor;
        if (track.id) {
            dominantColorCache.set(track.id, fallbackColor);
        }
        return fallbackColor;
    }
    window.getTrackColor = getTrackColor;

    function normalizeTrackItem(item, folderName) {
        if (!item) return null;
        let normalized;
        if (Array.isArray(item)) {
            const trackId = item[0];
            const rawColor = item[5];
            const validColor = (rawColor && rawColor !== '#000000' && rawColor !== '#8c73ff') ? rawColor : null;
            const fileItem = item[4];
            let filePath;
            if (fileItem && (fileItem.endsWith('.opus') || fileItem.endsWith('.webm') || fileItem.endsWith('.m4a'))) {
                filePath = fileItem.includes('/') ? fileItem : `${folderName}/${fileItem}`;
            } else {
                filePath = `${folderName}/${trackId}.webm`;
            }
            normalized = {
                id: trackId,
                title: item[1],
                channel: item[2],
                duration: item[3],
                file_path: filePath,
                thumbnail_path: `${folderName}/thumbnails/${trackId}.webp`,
                color: validColor
            };
        } else {
            const trackId = item.id;
            const rawColor = item.color;
            const validColor = (rawColor && rawColor !== '#000000' && rawColor !== '#8c73ff') ? rawColor : null;
            let filePath = item.file_path || item.audio_path;
            if (!filePath) {
                filePath = `${folderName}/${trackId}.webm`;
            } else if (!filePath.includes('/')) {
                filePath = `${folderName}/${filePath}`;
            }
            normalized = {
                ...item,
                file_path: filePath,
                thumbnail_path: `${folderName}/thumbnails/${trackId}.webp`,
                color: validColor
            };
        }
        if (normalized.id && normalized.color) {
            dominantColorCache.set(normalized.id, normalized.color);
        }
        return normalized;
    }

    function isZeroOrInvalidDuration(dur) {
        if (dur === null || dur === undefined || dur === '') return true;
        if (typeof dur === 'number') return dur <= 0 || isNaN(dur);
        if (typeof dur === 'string') {
            const clean = dur.trim().toUpperCase();
            if (!clean || clean === '0' || clean === '0.0' || clean === '0.00' || clean === '0:00' || clean === '00:00' || clean === '00:00:00' || clean === 'PT0S' || clean === 'PT0M0S' || clean === 'PT0H0M0S' || clean === 'NAN' || clean === 'NULL' || clean === 'NONE') {
                return true;
            }
            const num = parseFloat(clean);
            if (!isNaN(num) && num <= 0) return true;
            if (clean.startsWith('PT')) {
                const digits = clean.match(/\d+/g);
                if (digits && digits.every(d => parseInt(d, 10) === 0)) return true;
            }
        }
        return false;
    }

    function isValidTrackItem(item) {
        if (!item) return false;
        if (!Array.isArray(item)) {
            if (item.is_dead === true || item.lifecycle_status === 'dead') return false;
            if (isZeroOrInvalidDuration(item.duration)) return false;
            if (item.lifecycle_status === 'suspected_dead' && !item.file_path && !item.audio_path) return false;
        } else {
            if (isZeroOrInvalidDuration(item[3])) return false;
        }
        const title = String(Array.isArray(item) ? item[1] : (item.title || ''));
        return !title.includes('Deleted/Private Video') && !title.includes('Deleted video') && !title.includes('Private video');
    }

    function normalizePlaylistData(data, folderName, startIndex = 0, count = 0) {
        if (!Array.isArray(data)) return [];
        const start = Math.max(0, startIndex);
        const end = count > 0 ? Math.min(data.length, start + count) : data.length;
        const result = [];
        for (let i = start; i < end; i++) {
            const item = data[i];
            if (isValidTrackItem(item)) {
                result.push(normalizeTrackItem(item, folderName));
            }
        }
        return result;
    }

    // --- Resilient Offline Playlist Database Caching (IndexedDB & Cache API) ---
    const IDB_DB_NAME = 'yt-player-offline-db';
    const IDB_STORE_NAME = 'playlists';
    const DB_CACHE_NAME = 'yt-player-databases';

    function openPlaylistIDB() {
        return new Promise((resolve, reject) => {
            if (typeof window === 'undefined' || !('indexedDB' in window)) {
                return reject(new Error('IndexedDB not supported'));
            }
            try {
                const req = indexedDB.open(IDB_DB_NAME, 1);
                req.onupgradeneeded = (e) => {
                    const db = e.target.result;
                    if (!db.objectStoreNames.contains(IDB_STORE_NAME)) {
                        db.createObjectStore(IDB_STORE_NAME);
                    }
                };
                req.onsuccess = () => resolve(req.result);
                req.onerror = () => reject(req.error || new Error('Failed to open IDB'));
            } catch (err) {
                reject(err);
            }
        });
    }

    async function savePlaylistToIDB(folderName, rawData) {
        if (!folderName || !Array.isArray(rawData) || rawData.length === 0) return false;
        try {
            const db = await openPlaylistIDB();
            return new Promise((resolve) => {
                const tx = db.transaction(IDB_STORE_NAME, 'readwrite');
                const store = tx.objectStore(IDB_STORE_NAME);
                store.put(rawData, folderName);
                tx.oncomplete = () => resolve(true);
                tx.onerror = () => resolve(false);
                tx.onabort = () => resolve(false);
            });
        } catch (e) {
            return false;
        }
    }

    async function getPlaylistFromIDB(folderName) {
        if (!folderName) return null;
        try {
            const db = await openPlaylistIDB();
            return new Promise((resolve) => {
                const tx = db.transaction(IDB_STORE_NAME, 'readonly');
                const store = tx.objectStore(IDB_STORE_NAME);
                const req = store.get(folderName);
                req.onsuccess = () => {
                    const res = req.result;
                    if (Array.isArray(res) && res.length > 0) resolve(res);
                    else resolve(null);
                };
                req.onerror = () => resolve(null);
            });
        } catch (e) {
            return null;
        }
    }

    async function saveLastPlayedToIDB(payload) {
        if (!payload || typeof payload !== 'object') return false;
        try {
            const db = await openPlaylistIDB();
            return new Promise((resolve) => {
                const tx = db.transaction(IDB_STORE_NAME, 'readwrite');
                const store = tx.objectStore(IDB_STORE_NAME);
                store.put(payload, '__last_played__');
                tx.oncomplete = () => resolve(true);
                tx.onerror = () => resolve(false);
                tx.onabort = () => resolve(false);
            });
        } catch (e) {
            return false;
        }
    }

    async function getLastPlayedFromIDB() {
        try {
            const db = await openPlaylistIDB();
            return new Promise((resolve) => {
                const tx = db.transaction(IDB_STORE_NAME, 'readonly');
                const store = tx.objectStore(IDB_STORE_NAME);
                const req = store.get('__last_played__');
                req.onsuccess = () => {
                    const res = req.result;
                    if (res && typeof res === 'object' && res.trackId && res.trackSnapshot) resolve(res);
                    else resolve(null);
                };
                req.onerror = () => resolve(null);
            });
        } catch (e) {
            return null;
        }
    }

    async function getAllPlaylistsFromIDB() {
        try {
            const db = await openPlaylistIDB();
            return new Promise((resolve) => {
                const tx = db.transaction(IDB_STORE_NAME, 'readonly');
                const store = tx.objectStore(IDB_STORE_NAME);
                const req = store.openCursor();
                const result = {};
                req.onsuccess = (e) => {
                    const cursor = e.target.result;
                    if (cursor) {
                        if (Array.isArray(cursor.value) && cursor.value.length > 0) {
                            result[cursor.key] = cursor.value;
                        }
                        cursor.continue();
                    } else {
                        resolve(result);
                    }
                };
                req.onerror = () => resolve(result);
            });
        } catch (e) {
            return {};
        }
    }

    async function getCachedPlaylistDatabase(folderName) {
        if (!folderName) return null;
        const cleanUrl = `${baseUrl}/${folderName}/_Playlist_Database.json`;

        // 1. Check dedicated persistent DB_CACHE
        if (typeof window !== 'undefined' && 'caches' in window) {
            try {
                const dbCache = await caches.open(DB_CACHE_NAME);
                const match = await dbCache.match(cleanUrl);
                if (match) {
                    const data = await match.json();
                    if (Array.isArray(data) && data.length > 0) {
                        savePlaylistToIDB(folderName, data);
                        return data;
                    }
                }
            } catch (e) {}

            // 2. Check global caches.match
            try {
                const globalMatch = await caches.match(cleanUrl);
                if (globalMatch) {
                    const data = await globalMatch.json();
                    if (Array.isArray(data) && data.length > 0) {
                        savePlaylistToIDB(folderName, data);
                        return data;
                    }
                }
            } catch (e) {}
        }

        // 3. Check IndexedDB mirror
        try {
            const idbData = await getPlaylistFromIDB(folderName);
            if (Array.isArray(idbData) && idbData.length > 0) {
                if (typeof window !== 'undefined' && 'caches' in window) {
                    caches.open(DB_CACHE_NAME).then(dbCache => {
                        const resp = new Response(JSON.stringify(idbData), {
                            headers: { 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=31536000' }
                        });
                        dbCache.put(cleanUrl, resp);
                    }).catch(() => {});
                }
                return idbData;
            }
        } catch (e) {}

        return null;
    }

    async function storePlaylistDatabaseInAllCaches(folderName, rawData) {
        if (!folderName || !Array.isArray(rawData) || rawData.length === 0) return;
        const validData = rawData.filter(isValidTrackItem);
        savePlaylistToIDB(folderName, validData);
        if (typeof window !== 'undefined' && 'caches' in window) {
            try {
                const cleanUrl = `${baseUrl}/${folderName}/_Playlist_Database.json`;
                const dbCache = await caches.open(DB_CACHE_NAME);
                const resp = new Response(JSON.stringify(validData), {
                    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=31536000' }
                });
                await dbCache.put(cleanUrl, resp);
            } catch (e) {}
        }
    }

    async function seedOfflineDatabases() {
        if (typeof ALL_PLAYLISTS === 'undefined' || typeof allDatabases === 'undefined') return;
        try {
            // 1. Read all playlists from IndexedDB in a single transaction
            const idbMap = await getAllPlaylistsFromIDB();
            let anySeeded = false;
            for (const pl of ALL_PLAYLISTS) {
                if (idbMap && idbMap[pl] && Array.isArray(idbMap[pl]) && idbMap[pl].length > 0) {
                    if (!allDatabases[pl]) {
                        allDatabases[pl] = normalizePlaylistData(idbMap[pl], pl);
                        anySeeded = true;
                    }
                }
            }

            // 2. Check Cache API for any playlist not yet loaded
            if (typeof window !== 'undefined' && 'caches' in window) {
                await Promise.all(ALL_PLAYLISTS.map(async (pl) => {
                    if (allDatabases[pl]) return;
                    const cached = await getCachedPlaylistDatabase(pl);
                    if (cached && !allDatabases[pl]) {
                        allDatabases[pl] = normalizePlaylistData(cached, pl);
                        anySeeded = true;
                    }
                }));
            }

            if (anySeeded && typeof window.rebuildCrossShuffleDeck === 'function') {
                window.rebuildCrossShuffleDeck();
            }

            if (typeof playlistSelect !== 'undefined' && playlistSelect) {
                const activePl = playlistSelect.value;
                if (allDatabases[activePl] && (!currentPlaylistData || currentPlaylistData.length === 0)) {
                    if (typeof applyPlaylistData === 'function') {
                        applyPlaylistData(activePl, allDatabases[activePl], false);
                    }
                }
            }
            return allDatabases;
        } catch (e) {
            console.warn("Offline database seeding warning:", e);
            return allDatabases;
        }
    }

    window.openPlaylistIDB = openPlaylistIDB;
    window.savePlaylistToIDB = savePlaylistToIDB;
    window.getPlaylistFromIDB = getPlaylistFromIDB;
    window.getAllPlaylistsFromIDB = getAllPlaylistsFromIDB;
    window.getCachedPlaylistDatabase = getCachedPlaylistDatabase;
    window.storePlaylistDatabaseInAllCaches = storePlaylistDatabaseInAllCaches;
    window.seedOfflineDatabases = seedOfflineDatabases;
    window.isValidTrackItem = isValidTrackItem;

    function recordCachedAudioUrl(rawUrl, urlSet = window.cachedAudioUrlSet, filePaths = window.cachedAudioFilePaths, lyricsRawMap = window.cachedLyricsRawUrlMap) {
        if (!rawUrl || typeof rawUrl !== 'string') return;
        const targetUrls = urlSet || (window.cachedAudioUrlSet = new Set());
        const targetPaths = filePaths || (window.cachedAudioFilePaths = new Set());
        const targetLyricsMap = lyricsRawMap || (window.cachedLyricsRawUrlMap = new Map());
        targetUrls.add(rawUrl);
        const clean = rawUrl.split('?')[0];
        targetUrls.add(clean);
        if (clean.includes('/lyrics/') || clean.toLowerCase().endsWith('.lrc')) {
            if (!targetLyricsMap.has(clean) || rawUrl === clean) {
                targetLyricsMap.set(clean, rawUrl);
            }
        }
        try {
            const u = new URL(rawUrl, (typeof window !== 'undefined' && window.location) ? window.location.href : undefined);
            const path = decodeURIComponent(u.pathname.replace(/^\/+/, ''));
            if (path) {
                targetPaths.add(path);
                const segments = path.split('/');
                if (segments.length >= 2) {
                    targetPaths.add(segments.slice(-2).join('/'));
                }
            }
        } catch (e) {}
    }

    function markTrackAudioCached(rawUrl) {
        recordCachedAudioUrl(rawUrl);
    }
    window.markTrackAudioCached = markTrackAudioCached;

    function markTrackLyricsCached(rawUrl) {
        recordCachedAudioUrl(rawUrl);
    }
    window.markTrackLyricsCached = markTrackLyricsCached;

    async function refreshCachedAudioUrls() {
        if (typeof window === 'undefined' || !('caches' in window)) return new Set();
        try {
            const mediaCache = await caches.open('yt-player-media');
            const keys = await mediaCache.keys();
            const urlSet = new Set();
            const filePaths = new Set();
            const lyricsRawMap = new Map();
            for (let i = 0; i < keys.length; i++) {
                recordCachedAudioUrl(keys[i].url, urlSet, filePaths, lyricsRawMap);
            }
            window.cachedAudioUrlSet = urlSet;
            window.cachedAudioFilePaths = filePaths;
            window.cachedLyricsRawUrlMap = lyricsRawMap;
            window._mediaCacheKeysIndexed = true;
            return urlSet;
        } catch (e) {
            return window.cachedAudioUrlSet || new Set();
        }
    }
    window.refreshCachedAudioUrls = refreshCachedAudioUrls;

    function isTrackAudioCached(track, cacheSet = window.cachedAudioUrlSet) {
        if (!track || !cacheSet) return false;
        if (typeof getAudioUrl !== 'function') return false;
        const url = getAudioUrl(track);
        if (!url) return false;
        if (cacheSet.has(url)) return true;

        const cleanUrl = url.split('?')[0];
        if (cacheSet.has(cleanUrl)) return true;

        const filePath = track.file_path;
        if (filePath) {
            if (cacheSet.has(filePath)) return true;
            if (window.cachedAudioFilePaths && window.cachedAudioFilePaths.has(filePath)) return true;
        }

        return false;
    }
    window.isTrackAudioCached = isTrackAudioCached;

    async function isTrackAudioCachedAsync(track) {
        if (!track) return false;
        if (isTrackAudioCached(track)) return true;
        if (typeof window === 'undefined' || !('caches' in window) || typeof getAudioUrl !== 'function') return false;
        const url = getAudioUrl(track);
        if (!url) return false;
        try {
            const mediaCache = await caches.open('yt-player-media');
            const match = await mediaCache.match(url, { ignoreSearch: true });
            if (match && (match.ok || match.status === 206)) {
                markTrackAudioCached(url);
                return true;
            }
            await refreshCachedAudioUrls();
            return isTrackAudioCached(track);
        } catch (e) {
            return false;
        }
    }
    window.isTrackAudioCachedAsync = isTrackAudioCachedAsync;
    window.saveLastPlayedToIDB = saveLastPlayedToIDB;
    window.getLastPlayedFromIDB = getLastPlayedFromIDB;

    function getLyricsCandidates(track) {
        if (!track) return [];
        const candidates = [];
        const seen = new Set();

        function addCandidate(url) {
            if (!url || typeof url !== 'string') return;
            const trimmed = url.trim();
            if (!trimmed || seen.has(trimmed)) return;
            seen.add(trimmed);
            candidates.push(trimmed);
        }

        const rawPath = (track.file_path || "").replace(/\\/g, '/');
        const parts = rawPath.split('/').filter(Boolean);
        const folder = parts.length > 0 ? parts[0] : "";
        const folderPrefix = folder ? `${baseUrl}/${encodeURIComponent(folder)}/lyrics/` : `${baseUrl}/lyrics/`;

        if (track.lyrics_path && typeof track.lyrics_path === 'string') {
            const normLyr = track.lyrics_path.replace(/\\/g, '/').replace(/^\/+/, '');
            if (normLyr.startsWith('http://') || normLyr.startsWith('https://')) {
                addCandidate(normLyr);
            } else {
                const lyrParts = normLyr.split('/').filter(Boolean);
                if (lyrParts.length > 1) {
                    const encodedParts = lyrParts.map(p => encodeURIComponent(p));
                    addCandidate(`${baseUrl}/${encodedParts.join('/')}`);
                } else if (lyrParts.length === 1) {
                    addCandidate(`${folderPrefix}${encodeURIComponent(lyrParts[0])}`);
                }
            }
        }

        if (track.id) {
            addCandidate(`${folderPrefix}${encodeURIComponent(track.id)}.lrc`);
            const lowerId = track.id.toLowerCase();
            if (lowerId !== track.id) {
                addCandidate(`${folderPrefix}${encodeURIComponent(lowerId)}.lrc`);
            }
        }

        if (track.title) {
            addCandidate(`${folderPrefix}${encodeURIComponent(track.title)}.lrc`);
            const lowerTitle = track.title.toLowerCase();
            if (lowerTitle !== track.title) {
                addCandidate(`${folderPrefix}${encodeURIComponent(lowerTitle)}.lrc`);
            }
        }

        return candidates;
    }
    window.getLyricsCandidates = getLyricsCandidates;

