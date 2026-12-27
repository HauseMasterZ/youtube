    function parseLRC(text) {
        const lines = text.split(/\r?\n/);
        const lyrics = [];
        let isUnsynced = false;
        
        let hasTimestamps = lines.some(line => /^\[\d{2,}:\d{2}(?:\.\d{2,3})?\]/.test(line));
        if (!hasTimestamps) {
            isUnsynced = true;
            for (let i = 0; i < lines.length; i++) {
                const line = lines[i].trim();
                if (line) lyrics.push({ time: 0, text: line });
            }
            return { lyrics, isUnsynced };
        }
        
        for (let i = 0; i < lines.length; i++) {
            const line = lines[i].trim();
            if (!line) continue;
            
            // Matches [mm:ss.xx] or [mm:ss.xxx]
            const match = line.match(/^\[(\d{2,}):(\d{2})(?:\.(\d{2,3}))?\](.*)/);
            if (match) {
                const mins = parseInt(match[1]);
                const secs = parseInt(match[2]);
                const msStr = match[3] || '0';
                const ms = parseInt(msStr.padEnd(3, '0'));
                const seconds = mins * 60 + secs + ms / 1000;
                
                const textLine = match[4].trim();
                if (textLine) {
                    lyrics.push({ time: seconds, text: textLine });
                }
            }
        }
        return { lyrics, isUnsynced };
    }

    const lyricsMemoryCache = new Map();
    const MAX_LYRICS_MEMORY_ENTRIES = 60;
    const inFlightLyricsRevalidations = new Map();
    let currentLoadedLyricsKey = null;
    let currentLoadedLyricsText = null;
    let currentLyricsRequestId = 0;

    function getLyricsTrackKey(track, fallbackUrl) {
        if (track && track.id) return String(track.id);
        return fallbackUrl || '';
    }

    function resolveTrackLyricsUrl(track) {
        if (!track || !track.id) return '';
        const normalizedPath = (track.file_path ? track.file_path : '').replace(/\\/g, '/');
        const parts = normalizedPath.split('/').filter(Boolean);
        const folder = parts.length > 0 ? parts[0] : '';
        return `${baseUrl}/${encodeURIComponent(folder)}/lyrics/${encodeURIComponent(track.id)}.lrc`;
    }

    function clearStaleLyricsState() {
        currentLoadedLyricsKey = null;
        currentLoadedLyricsText = null;
        currentLyrics = [];
        currentLyricsIsUnsynced = false;
        activeLyricIndex = -1;
        lyricsLayoutCache = [];
        fetchingLyrics = false;
        if (typeof lyricsContent !== 'undefined' && lyricsContent) {
            lyricsContent.innerHTML = '';
            lyricsContent.scrollTop = 0;
        }
    }

    function resetLyricsForTrackSwitch(track) {
        const nextUrl = resolveTrackLyricsUrl(track);
        const nextKey = track ? getLyricsTrackKey(track, nextUrl) : '';
        if (nextKey && currentLoadedLyricsKey === nextKey) {
            return;
        }
        currentLyricsRequestId += 1;
        clearStaleLyricsState();
    }
    if (typeof window !== 'undefined') {
        window.resetLyricsForTrackSwitch = resetLyricsForTrackSwitch;
    }

    function setLyricsMemoryCache(key, value) {
        if (!key || !value || !value.text) return;
        if (lyricsMemoryCache.has(key)) lyricsMemoryCache.delete(key);
        else if (lyricsMemoryCache.size >= MAX_LYRICS_MEMORY_ENTRIES) {
            const oldestKey = lyricsMemoryCache.keys().next().value;
            if (oldestKey !== undefined) lyricsMemoryCache.delete(oldestKey);
        }
        lyricsMemoryCache.set(key, value);
    }

    function isPlaceholderLyricsText(txt) {
        if (!txt || typeof txt !== 'string') return true;
        const trimmed = txt.trim();
        return trimmed.length === 0 || trimmed === `[00:00.00] ${String.fromCharCode(0x266a)}` || trimmed.length <= 25;
    }

    function isMismatchedKickLyrics(track, txt) {
        if (!track || !txt) return false;
        const isKickTrack = (track.id === '_zh2LgJRXu4' || (track.title && track.title.toLowerCase().includes('kick')));
        if (!isKickTrack) return false;
        return txt.includes('Relient K') || txt.includes('Kick-Off') || txt.includes('Kick Off');
    }

    function renderLyricsLoadingPlaceholder() {
        if (typeof lyricsContent === 'undefined' || !lyricsContent) return;
        lyricsContent.innerHTML = '<p class="lyrics-placeholder" style="font-size: 32px; letter-spacing: 4px; font-weight: 800; color: var(--primary-color); opacity: 0.8; margin: auto;">...</p>';
        lyricsContent.style.display = 'flex';
    }

    function renderLyricsNotFound() {
        if (typeof lyricsContent === 'undefined' || !lyricsContent) return;
        lyricsContent.innerHTML = `
                <div style="display:flex; flex-direction:column; align-items:center; justify-content:center; height:100%; color:var(--text-secondary); opacity:0.6; margin:auto;">
                    <svg aria-hidden="true" viewBox="0 0 24 24" style="width:48px; height:48px; fill:currentColor; margin-bottom:12px;">
                        <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8zm-1-13h2v6h-2zm0 8h2v2h-2z"/>
                    </svg>
                    <p style="font-size:1.1em; font-weight:500;">Lyrics not found</p>
                </div>
            `;
        lyricsContent.style.display = 'flex';
    }

    function applyParsedLyricsToDom(parsed) {
        if (typeof lyricsContent === 'undefined' || !lyricsContent) return false;
        if (!parsed || !Array.isArray(parsed.lyrics) || parsed.lyrics.length === 0) return false;

        const displayLines = parsed.lyrics.slice();
        const isUnsynced = Boolean(parsed.isUnsynced);
        if (!isUnsynced && displayLines[0].time > 0) {
            displayLines.unshift({ time: 0, text: "..." });
        }

        currentLyrics = displayLines;
        currentLyricsIsUnsynced = isUnsynced;
        activeLyricIndex = -1;

        lyricsContent.innerHTML = '';
        lyricsContent.style.display = 'block';

        const lyricsInner = document.createElement('div');
        lyricsInner.id = 'lyrics-inner';
        lyricsInner.className = 'lyrics-inner';

        const highlightLayer = document.createElement('div');
        highlightLayer.id = 'lyrics-highlight-layer';
        highlightLayer.className = 'lyrics-highlight-layer';

        lyricsInner.appendChild(highlightLayer);

        currentLyrics.forEach((line) => {
            const p = document.createElement('p');
            p.textContent = currentLyricsIsUnsynced ? line.text : `[${formatTime(line.time)}] ${line.text}`;
            p.className = 'lyric-line';
            if (!currentLyricsIsUnsynced) {
                p.addEventListener('click', () => {
                    const targetTime = line.time;
                    if (typeof lastRenderTime !== 'undefined') lastRenderTime = -1;
                    audioPlayer.currentTime = targetTime;
                    if (typeof updateTimeUI === 'function') updateTimeUI(targetTime);
                    if (typeof updateLyricsUI === 'function') updateLyricsUI(targetTime);
                    if (typeof updateMediaSessionPosition === 'function') {
                        const totalDur = audioPlayer.duration || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                        updateMediaSessionPosition(targetTime, totalDur);
                    }
                    if (typeof saveLastPlayedState === 'function') saveLastPlayedState(targetTime);
                });
            }
            lyricsInner.appendChild(p);
        });

        lyricsContent.appendChild(lyricsInner);

        const syncLayoutAndHighlight = () => {
            buildLyricsCache();
            if (window.lyricsActive && !currentLyricsIsUnsynced && typeof audioPlayer !== 'undefined' && audioPlayer) {
                activeLyricIndex = -1;
                updateLyricsUI(audioPlayer.currentTime);
            }
        };
        syncLayoutAndHighlight();
        if (typeof requestAnimationFrame === 'function') {
            requestAnimationFrame(syncLayoutAndHighlight);
        }
        return true;
    }

    async function persistLyricsToCache(urls, text) {
        if (typeof caches === 'undefined' || !text) return;
        try {
            const mediaCache = await caches.open('yt-player-media');
            const uniqueCleanUrls = Array.from(new Set(urls.filter(Boolean).map(u => String(u).split('?')[0])));
            for (const cleanUrl of uniqueCleanUrls) {
                if (typeof mediaCache.delete === 'function') {
                    await mediaCache.delete(cleanUrl, { ignoreSearch: true }).catch(() => {});
                }
                const resp = new Response(text, {
                    status: 200,
                    headers: { 'Content-Type': 'text/plain; charset=utf-8' }
                });
                await mediaCache.put(cleanUrl, resp);
                if (typeof window !== 'undefined' && typeof window.markTrackLyricsCached === 'function') {
                    window.markTrackLyricsCached(cleanUrl);
                }
            }
        } catch (_) {}
    }

    async function readValidCachedLyricsResponse(track, res, matchedUrl) {
        if (!res || !res.ok) return null;
        const txt = await res.text();
        if (!isPlaceholderLyricsText(txt) && !isMismatchedKickLyrics(track, txt)) {
            return { text: txt, matchedUrl };
        }
        return null;
    }

    async function findCachedLyricsCandidate(track, candidates) {
        if (typeof caches === 'undefined' || !Array.isArray(candidates) || candidates.length === 0) return null;
        try {
            const mediaCache = await caches.open('yt-player-media');
            const uniqueCands = Array.from(new Set(candidates.filter(Boolean).map(u => String(u).split('?')[0])));
            if (uniqueCands.length === 0) return null;

            const rawMap = (typeof window !== 'undefined' && window._mediaCacheKeysIndexed && window.cachedLyricsRawUrlMap instanceof Map)
                ? window.cachedLyricsRawUrlMap
                : null;

            if (rawMap) {
                // O(1) exact hash lookups in parallel (avoids linear ignoreSearch scans over populated mobile flash caches)
                const probes = [];
                for (const candUrl of uniqueCands) {
                    const mappedRaw = rawMap.get(candUrl);
                    probes.push(candUrl, `${candUrl}?v=155`);
                    if (mappedRaw && mappedRaw !== candUrl && mappedRaw !== `${candUrl}?v=155`) {
                        probes.push(mappedRaw);
                    }
                }
                const uniqueProbes = Array.from(new Set(probes));
                const results = await Promise.all(
                    uniqueProbes.map(u => mediaCache.match(u).catch(() => null))
                );
                for (let i = 0; i < uniqueProbes.length; i++) {
                    const hit = await readValidCachedLyricsResponse(track, results[i], uniqueProbes[i].split('?')[0]);
                    if (hit) return hit;
                }
                return null;
            }

            // Un-indexed boot / isolated test path: parallel exact O(1) first, then single-bucket ignoreSearch fallback
            const exactResults = await Promise.all(
                uniqueCands.map(u =>
                    mediaCache.match(u).then(r => r || mediaCache.match(`${u}?v=155`)).catch(() => null)
                )
            );
            for (let i = 0; i < uniqueCands.length; i++) {
                const hit = await readValidCachedLyricsResponse(track, exactResults[i], uniqueCands[i]);
                if (hit) return hit;
            }

            const fuzzyResults = await Promise.all(
                uniqueCands.map(u => mediaCache.match(u, { ignoreSearch: true }).catch(() => null))
            );
            for (let i = 0; i < uniqueCands.length; i++) {
                const hit = await readValidCachedLyricsResponse(track, fuzzyResults[i], uniqueCands[i]);
                if (hit) return hit;
            }
        } catch (_) {}
        return null;
    }

    async function fetchLyricsTextNoStore(url, timeoutMs = 6000, bustCache = true) {
        if (typeof navigator !== 'undefined' && navigator.onLine === false) return null;
        const cleanUrl = url.split('?')[0];
        const reqUrl = bustCache
            ? `${cleanUrl}?v=155&t=${Date.now()}&bypass=true`
            : `${cleanUrl}?v=155`;
        const ctrl = (typeof AbortController === 'function') ? new AbortController() : null;
        const timerId = ctrl ? setTimeout(() => { try { ctrl.abort(); } catch (_) {} }, timeoutMs) : null;
        try {
            const fetchOpts = { cache: 'no-store' };
            if (ctrl) fetchOpts.signal = ctrl.signal;
            let res = await fetch(reqUrl, fetchOpts);
            if ((!res || (!res.ok && res.status !== 404 && res.status !== 410)) && !bustCache) {
                res = await fetch(cleanUrl, fetchOpts);
            }
            if (!res || !res.ok) return null;
            const txt = await res.text();
            return (txt && txt.trim().length > 0) ? txt : null;
        } catch (_) {
            return null;
        } finally {
            if (timerId) clearTimeout(timerId);
        }
    }

    async function fetchFirstValidNetworkLyrics(track, candidates, lyricsUrl, sequenceId) {
        if (typeof navigator !== 'undefined' && navigator.onLine === false) return null;
        const uniqueCands = Array.from(new Set(candidates.filter(Boolean).map(u => String(u).split('?')[0])));
        if (uniqueCands.length === 0) return null;

        const probeCandidate = async (candUrl) => {
            if (typeof currentPlaybackSequence !== 'undefined' && currentPlaybackSequence !== sequenceId) return null;
            let txt = await fetchLyricsTextNoStore(candUrl, 6000, false);
            if (txt && isPlaceholderLyricsText(txt)) {
                if (typeof currentPlaybackSequence !== 'undefined' && currentPlaybackSequence !== sequenceId) return null;
                const freshTxt = await fetchLyricsTextNoStore(candUrl, 5000, true);
                if (freshTxt && !isPlaceholderLyricsText(freshTxt)) txt = freshTxt;
            }
            if (txt && !isPlaceholderLyricsText(txt) && !isMismatchedKickLyrics(track, txt)) {
                return txt;
            }
            return null;
        };

        const finalizeCandidate = async (candUrl, txt) => {
            const parsed = parseLRC(txt);
            if (parsed.isUnsynced) {
                const syncedTxt = await fetchLyricsTextNoStore(candUrl, 5000, true);
                if (typeof currentPlaybackSequence !== 'undefined' && currentPlaybackSequence !== sequenceId) return null;
                if (syncedTxt && !isPlaceholderLyricsText(syncedTxt) && !isMismatchedKickLyrics(track, syncedTxt)) {
                    const syncedParsed = parseLRC(syncedTxt);
                    if (!syncedParsed.isUnsynced) {
                        txt = syncedTxt;
                    }
                }
            }
            await persistLyricsToCache([candUrl, lyricsUrl], txt);
            return { text: txt, matchedUrl: candUrl };
        };

        // 1. Probe canonical candidate (lyrics_path / video ID) first to avoid firing spurious 404 fallbacks on hits
        const primaryUrl = uniqueCands[0];
        const primaryTxt = await probeCandidate(primaryUrl);
        if (typeof currentPlaybackSequence !== 'undefined' && currentPlaybackSequence !== sequenceId) return null;
        if (primaryTxt) {
            return finalizeCandidate(primaryUrl, primaryTxt);
        }

        // 2. Fall back to legacy lowercase/title candidates in parallel ONLY when primary misses
        const fallbackCands = uniqueCands.slice(1);
        if (fallbackCands.length === 0) return null;

        const fallbackTexts = await Promise.all(fallbackCands.map(probeCandidate));
        if (typeof currentPlaybackSequence !== 'undefined' && currentPlaybackSequence !== sequenceId) return null;

        for (let i = 0; i < fallbackCands.length; i++) {
            if (!fallbackTexts[i]) continue;
            return finalizeCandidate(fallbackCands[i], fallbackTexts[i]);
        }
        return null;
    }

    function revalidateLyricsInBackground(track, lyricsUrl, cachedHit, sequenceId, trackKey) {
        if (!trackKey || inFlightLyricsRevalidations.has(trackKey)) return;
        const targetUrls = Array.from(new Set([cachedHit.matchedUrl, lyricsUrl].filter(Boolean)));
        const revalPromise = (async () => {
            const cachedParsed = parseLRC(cachedHit.text);
            for (const targetUrl of targetUrls) {
                const freshText = await fetchLyricsTextNoStore(targetUrl, 6000, true);
                if (!freshText || isPlaceholderLyricsText(freshText) || isMismatchedKickLyrics(track, freshText)) {
                    continue;
                }
                const freshParsed = parseLRC(freshText);
                if (!freshParsed || !Array.isArray(freshParsed.lyrics) || freshParsed.lyrics.length === 0) {
                    continue;
                }
                // Never downgrade cached synced lyrics with stale plain text
                if (!cachedParsed.isUnsynced && freshParsed.isUnsynced) {
                    continue;
                }
                await persistLyricsToCache([targetUrl, lyricsUrl], freshText);
                setLyricsMemoryCache(trackKey, { text: freshText, matchedUrl: targetUrl });

                if (freshText.trim() !== String(cachedHit.text || '').trim()
                    && (typeof currentPlaybackSequence === 'undefined' || currentPlaybackSequence === sequenceId)
                    && currentLoadedLyricsKey === trackKey
                    && window.lyricsActive) {
                    currentLoadedLyricsText = freshText;
                    applyParsedLyricsToDom(freshParsed);
                }
                break;
            }
        })().catch(() => {}).finally(() => {
            if (inFlightLyricsRevalidations.get(trackKey) === revalPromise) {
                inFlightLyricsRevalidations.delete(trackKey);
            }
        });
        inFlightLyricsRevalidations.set(trackKey, revalPromise);
    }

    async function loadLyrics(track) {
        const sequenceId = currentPlaybackSequence; // Track the sequence ID to prevent race conditions
        const reqId = ++currentLyricsRequestId;
        isAutoScrollActive = true;
        const lyricsUrl = resolveTrackLyricsUrl(track);
        const trackKey = getLyricsTrackKey(track, lyricsUrl);
        if (!track) {
            clearStaleLyricsState();
            renderLyricsNotFound();
            fetchingLyrics = false;
            return;
        }

        // Keep canonical ?v=155 reference while prioritizing instant RAM + CacheStorage SWR without loading-dot flicker
        const vAnchor = `${lyricsUrl}?v=155`;
        const candidates = (typeof getLyricsCandidates === 'function')
            ? getLyricsCandidates(track)
            : ((typeof window !== 'undefined' && typeof window.getLyricsCandidates === 'function')
                ? window.getLyricsCandidates(track)
                : [vAnchor.split('?')[0]]);
        if (!candidates.includes(lyricsUrl)) {
            candidates.unshift(lyricsUrl);
        }

        // Synchronously clear any previous track's DOM before memory/CacheStorage resolution
        if (currentLoadedLyricsKey !== trackKey) {
            clearStaleLyricsState();
        }

        const renderCachedAndRevalidate = (hit) => {
            const parsed = parseLRC(hit.text);
            if (!parsed || !Array.isArray(parsed.lyrics) || parsed.lyrics.length === 0) return false;
            currentLoadedLyricsKey = trackKey;
            currentLoadedLyricsText = hit.text;
            setLyricsMemoryCache(trackKey, hit);
            applyParsedLyricsToDom(parsed);
            fetchingLyrics = false;
            revalidateLyricsInBackground(track, lyricsUrl, hit, sequenceId, trackKey);
            return true;
        };

        // 1. Zero-delay synchronous memory cache hit (never shows loading dots)
        const memHit = lyricsMemoryCache.get(trackKey);
        if (memHit && !isPlaceholderLyricsText(memHit.text) && !isMismatchedKickLyrics(track, memHit.text)) {
            if (currentLoadedLyricsKey === trackKey
                && currentLoadedLyricsText === memHit.text
                && currentLyrics.length > 0
                && lyricsContent.querySelector('#lyrics-inner')) {
                lyricsContent.style.display = 'block';
                if (window.lyricsActive && !currentLyricsIsUnsynced && typeof audioPlayer !== 'undefined' && audioPlayer) {
                    updateLyricsUI(audioPlayer.currentTime);
                }
                fetchingLyrics = false;
                revalidateLyricsInBackground(track, lyricsUrl, memHit, sequenceId, trackKey);
                return;
            }
            if (renderCachedAndRevalidate(memHit)) return;
        }

        fetchingLyrics = true;
        try {
            // 2. CacheStorage check first so cached LRC renders cleanly with zero "..." loading artifact
            const cachedHit = await findCachedLyricsCandidate(track, candidates);
            if (currentPlaybackSequence !== sequenceId || currentLyricsRequestId !== reqId) return;
            if (cachedHit && renderCachedAndRevalidate(cachedHit)) {
                return;
            }

            // 3. Truly uncached: show loading placeholder and fetch from network
            renderLyricsLoadingPlaceholder();
            currentLyrics = [];
            currentLyricsIsUnsynced = false;
            currentLoadedLyricsKey = trackKey;
            currentLoadedLyricsText = null;

            const netHit = await fetchFirstValidNetworkLyrics(track, candidates, lyricsUrl, sequenceId);
            if (currentPlaybackSequence !== sequenceId || currentLyricsRequestId !== reqId) return;
            if (!netHit || !netHit.text) throw new Error("Lyrics not found");

            const parsed = parseLRC(netHit.text);
            setLyricsMemoryCache(trackKey, netHit);
            currentLoadedLyricsText = netHit.text;
            if (!applyParsedLyricsToDom(parsed)) throw new Error("Empty parsed lyrics");
        } catch (e) {
            if (currentPlaybackSequence === sequenceId && currentLyricsRequestId === reqId) {
                currentLoadedLyricsKey = null;
                currentLoadedLyricsText = null;
                renderLyricsNotFound();
            }
        }
        if (currentLyricsRequestId === reqId) {
            fetchingLyrics = false;
        }
    }
    
    let activeLyricIndex = -1;
    let lyricsLayoutCache = [];
    let isAutoScrollActive = true;
    let isProgrammaticScroll = false;
    let programmaticScrollTimer = null;
    let scrollStopTimer = null;

    function buildLyricsCache() {
        lyricsLayoutCache = [];
        const lyricsInner = document.getElementById('lyrics-inner');
        if (!lyricsInner) return;
        
        for (let i = 1; i < lyricsInner.children.length; i++) {
            const p = lyricsInner.children[i];
            lyricsLayoutCache.push({
                top: p.offsetTop,
                height: p.offsetHeight,
                text: p.textContent
            });
        }
    }

    function checkAutoScrollTriggerOnStop() {
        if (!lyricsContent || activeLyricIndex < 0 || activeLyricIndex >= lyricsLayoutCache.length) return;
        const cache = lyricsLayoutCache[activeLyricIndex];
        const visibleTop = lyricsContent.scrollTop;
        const visibleBottom = lyricsContent.scrollTop + lyricsContent.clientHeight;
        const lineTop = cache.top;
        const lineBottom = cache.top + cache.height;

        // Active line is visible within viewport (with small tolerance)
        if (lineBottom >= visibleTop && lineTop <= visibleBottom) {
            isAutoScrollActive = true;
        } else {
            isAutoScrollActive = false;
        }
    }

    if (typeof lyricsContent !== 'undefined' && lyricsContent) {
        lyricsContent.addEventListener('scroll', () => {
            if (isProgrammaticScroll) return;
            clearTimeout(scrollStopTimer);
            scrollStopTimer = setTimeout(() => {
                checkAutoScrollTriggerOnStop();
            }, 150);
        }, { passive: true });
    }

    let resizeTimer;
    window.addEventListener('resize', () => {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => {
            if (window.lyricsActive) {
                buildLyricsCache();
                if (activeLyricIndex >= 0 && activeLyricIndex < lyricsLayoutCache.length) {
                    const cache = lyricsLayoutCache[activeLyricIndex];
                    const highlightLayer = document.getElementById('lyrics-highlight-layer');
                    if (highlightLayer) {
                        highlightLayer.style.height = `${cache.height}px`;
                        highlightLayer.style.top = `${cache.top}px`;
                    }
                }
            }
        }, 200);
    });

    function updateLyricsUI(currentTime) {
        if (!window.lyricsActive || currentLyrics.length === 0 || currentLyricsIsUnsynced) return;
        
        let newIndex = -1;
        for (let i = currentLyrics.length - 1; i >= 0; i--) {
            if (currentTime >= currentLyrics[i].time) {
                newIndex = i;
                break;
            }
        }
        
        if (newIndex !== activeLyricIndex && newIndex !== -1) {
            activeLyricIndex = newIndex;
            
            if (activeLyricIndex >= 0 && activeLyricIndex < lyricsLayoutCache.length) {
                const cache = lyricsLayoutCache[activeLyricIndex];
                const highlightLayer = document.getElementById('lyrics-highlight-layer');
                
                if (highlightLayer) {
                    if (highlightLayer.textContent !== cache.text) {
                        highlightLayer.textContent = cache.text;
                    }
                    const topPx = `${cache.top}px`;
                    if (highlightLayer.style.top !== topPx) {
                        highlightLayer.style.top = topPx;
                    }
                    const heightPx = `${cache.height}px`;
                    if (highlightLayer.style.height !== heightPx) {
                        highlightLayer.style.height = heightPx;
                    }
                    if (highlightLayer.style.display !== 'block') {
                        highlightLayer.style.display = 'block';
                    }
                }

                // Screen-chunk auto-scroll: only shift page when active line exceeds current visible bounds
                if (isAutoScrollActive && lyricsContent) {
                    const visibleTop = lyricsContent.scrollTop;
                    const visibleBottom = lyricsContent.scrollTop + lyricsContent.clientHeight;
                    const lineTop = cache.top;
                    const lineBottom = cache.top + cache.height;

                    if (lineBottom > visibleBottom || lineTop < visibleTop) {
                        isProgrammaticScroll = true;
                        clearTimeout(programmaticScrollTimer);
                        lyricsContent.scrollTop = Math.max(0, lineTop - 20);
                        programmaticScrollTimer = setTimeout(() => {
                            isProgrammaticScroll = false;
                        }, 50);
                    }
                }
            }
        }
    }

    function pushHistoryState(viewName) {
        history.pushState({ view: viewName }, "");
    }

    function closeLyricsUI() {
        window.lyricsActive = false;
        isAutoScrollActive = true;
        lyricsToggleHint.style.color = 'var(--text-secondary)';
        lyricsContainer.style.display = 'none';
    }
