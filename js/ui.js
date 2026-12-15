    function applyShuffleUI() {
        btnShuffle.classList.remove("active-state");
        iconShuffle.style.display = "block";
        iconShuffleOne.style.display = "none";
        if (shuffleMode === 1) {
            btnShuffle.classList.add("active-state");
        } else if (shuffleMode === 2) {
            btnShuffle.classList.add("active-state");
            iconShuffle.style.display = "none";
            iconShuffleOne.style.display = "block";
        }
    }
    
    function applyRepeatUI() {
        btnRepeat.classList.remove("active-state");
        iconRepeat.style.display = "block";
        iconRepeatOne.style.display = "none";
        if (repeatMode === 1) { 
            btnRepeat.classList.add("active-state");
        } else if (repeatMode === 2) { 
            btnRepeat.classList.add("active-state");
            iconRepeat.style.display = "none";
            iconRepeatOne.style.display = "block";
        }
    }

    function applyAutoplayUI() {
        const currentChannelEl = document.getElementById("current-channel");
        if (!currentChannelEl) return;
        if (autoplayEnabled) {
            currentChannelEl.classList.remove("autoplay-off");
            currentChannelEl.setAttribute("aria-label", "Autoplay (On) - Click to toggle off");
            currentChannelEl.title = "Autoplay (On) - Click to toggle off";
        } else {
            currentChannelEl.classList.add("autoplay-off");
            currentChannelEl.setAttribute("aria-label", "Autoplay (Off) - Click to toggle on");
            currentChannelEl.title = "Autoplay (Off) - Click to toggle on";
        }
    }

    const PURPLE_NOTE_PNG_DATA_URI = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAMAAABrrFhUAAADAFBMVEUSEhIaGCIiHzIqJUEzLFE7MmFDOXFLP4FTRpBbTKBjU7BrWcB0YNB8Zt+Ebe+Mc/8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACLXxX/AAACh0lEQVR42u3dbXLbIBRG4QvoEwR3/7ttJjP5lbZRapQpvOfsQM+ALGGMzYiIiIiIiIiIiIiIiIiIiIgezl8MAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAoQBqud2cAKuZ9l5hAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP7PQkwpBUWAsB75ah9X1mo51qQDELfy2wu8jigAEPfrL2d/lHVygFS+Ov6kvQ+DSQFivnUETI5zAoTj9ik4ZUaArb16ONDQAPFyVwZYmksDHO7SANm1AYprA/S6/lEBul3/oADZtQEO1wZYXBsgNnGAy7UBNtcGCE0c4HRtgOjiAFkcoPsAGA3gFAcILg6wqgMUcYAHZsBYAJs6QFYHaOIA0cUBVnWAQx0gqwNc6gANAAC0ARwApkD/loEA6hMASR0gaq8HuQfpJeG3XcQjLQfsDwBc4mvCfo4EkB4A2E18SWwx8a8FgmnfBQf7J9kkfgt44Fkwme4OyeGeAp74ZmAz3U3SA34G9H8YPG28quqr8BNDYMQB0HUIxCEB+u2VP8ykfy1Sw6AAvXZLj/uDwT47hbKNW1GeAL0mQbKRW+Reg3vfBk4bvV1pHaj7ysAM1//KGMg2R5vs/H/tBI3N5ukfzlCpyabqu7fCHGyy0ncGQV1swta7KyRts0lb74yCOu3lv38efPV+eE1/cmjY/zwT6hFNobjlzwgt78mECst+lqu2twNF65X3JRoRERERERERERERERERERHRT/YL5FpS9113S78AAAAASUVORK5CYII=";
    const thumbCache = new Map();
    let isScrollingFast = false;
    let scrollSettleTimer = null;
    const thumbRetryCounts = new Map();
    const thumbRetryTimers = new Map();
    const activeThumbImageLoaders = new Set();
    const MAX_THUMB_RETRIES = 3;

    // Paint every pooled node currently bound to thumbUrl. Pool nodes are
    // recycled on scroll, so the closure-captured thumbDiv is stale by the
    // time the async load completes. Re-query by data-target-src instead.
    function paintThumbNodes(thumbUrl, resolvedUrl) {
        if (!thumbUrl || !resolvedUrl || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled) || typeof trackList === 'undefined' || !trackList) return;
        let nodes = null;
        try {
            if (typeof CSS !== 'undefined' && CSS && typeof CSS.escape === 'function') {
                nodes = trackList.querySelectorAll('.track-thumb[data-target-src="' + CSS.escape(thumbUrl) + '"]');
            }
        } catch (e) {
            nodes = null;
        }
        if (!nodes) {
            // Fallback linear scan when CSS.escape or attribute selector is unavailable.
            nodes = [];
            const kids = trackList.children;
            for (let k = 0; k < kids.length; k++) {
                const td = kids[k].childNodes && kids[k].childNodes[0];
                if (td && td.dataset && td.dataset.targetSrc === thumbUrl) nodes.push(td);
            }
        }
        for (let n = 0; n < nodes.length; n++) {
            nodes[n].style.backgroundImage = 'url("' + resolvedUrl + '")';
        }
    }

    function scheduleThumbRetry(thumbUrl) {
        if (!thumbUrl || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled)) return;
        if (thumbRetryTimers.has(thumbUrl)) return;
        const attempts = (thumbRetryCounts.get(thumbUrl) || 0) + 1;
        thumbRetryCounts.set(thumbUrl, attempts);
        if (attempts > MAX_THUMB_RETRIES) return;
        const gen = (typeof window !== 'undefined' && window.thumbLoadGeneration) ? window.thumbLoadGeneration : 0;
        const delay = Math.min(1000 * attempts, 4000);
        const timerId = setTimeout(() => {
            thumbRetryTimers.delete(thumbUrl);
            if ((typeof thumbsDisabled !== 'undefined' && thumbsDisabled) || ((typeof window !== 'undefined' && (window.thumbLoadGeneration || 0)) !== gen)) {
                return;
            }
            // Only force a re-render if at least one visible node still wants this URL.
            let stillWanted = false;
            try {
                if (typeof trackList !== 'undefined' && trackList && typeof CSS !== 'undefined' && CSS && typeof CSS.escape === 'function') {
                    stillWanted = trackList.querySelectorAll('.track-thumb[data-target-src="' + CSS.escape(thumbUrl) + '"]').length > 0;
                } else if (typeof trackList !== 'undefined' && trackList) {
                    const kids = trackList.children;
                    for (let k = 0; k < kids.length; k++) {
                        const td = kids[k].childNodes && kids[k].childNodes[0];
                        if (td && td.dataset && td.dataset.targetSrc === thumbUrl) { stillWanted = true; break; }
                    }
                }
            } catch (e) { stillWanted = false; }
            if (stillWanted && typeof renderVirtualTracks === 'function') {
                lastStartIndex = -1;
                lastEndIndex = -1;
                renderVirtualTracks();
            } else if (!stillWanted) {
                thumbRetryCounts.delete(thumbUrl);
            }
        }, delay);
        thumbRetryTimers.set(thumbUrl, timerId);
    }

    // Single-flight loader per URL. Completion paints current holders via
    // paintThumbNodes, never the stale closure node.
    function requestThumbLoad(thumbUrl, trackId) {
        if (!thumbUrl || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled) || thumbCache.has(thumbUrl)) return;
        thumbCache.set(thumbUrl, { status: 'loading', trackId: trackId || null });
        const gen = (typeof window !== 'undefined' && window.thumbLoadGeneration) ? window.thumbLoadGeneration : 0;
        const ctrl = (typeof AbortController === 'function') ? new AbortController() : null;
        if (typeof registerInFlightThumb === 'function') {
            registerInFlightThumb(thumbUrl, ctrl, trackId);
        }

        const cleanupInFlight = () => {
            if (typeof unregisterInFlightThumb === 'function') {
                unregisterInFlightThumb(thumbUrl, ctrl);
            }
        };

        const isAbortedOrStale = () => {
            const curGen = (typeof window !== 'undefined') ? (window.thumbLoadGeneration || 0) : 0;
            return (ctrl && ctrl.signal && ctrl.signal.aborted)
                || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled)
                || curGen !== gen;
        };

        if (typeof fetch === 'function' && ctrl) {
            const handleValidatedThumbResponse = async (buf, contentType) => {
                cleanupInFlight();
                if (isAbortedOrStale()) {
                    thumbCache.delete(thumbUrl);
                    if (typeof unmarkTrackThumbCached === 'function') unmarkTrackThumbCached(thumbUrl);
                    return;
                }

                const blobUrl = (typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function' && typeof Blob === 'function')
                    ? URL.createObjectURL(new Blob([buf], { type: contentType }))
                    : thumbUrl;

                thumbCache.set(thumbUrl, { status: 'loaded', resolvedUrl: blobUrl, isObjectUrl: blobUrl !== thumbUrl });
                thumbRetryCounts.delete(thumbUrl);
                if (blobUrl === thumbUrl) {
                    paintThumbNodes(thumbUrl, thumbUrl);
                } else {
                    paintThumbNodes(thumbUrl, blobUrl);
                }
                if (typeof getSquareArtwork === 'function' && trackId && !(typeof thumbsDisabled !== 'undefined' && thumbsDisabled)) {
                    getSquareArtwork(thumbUrl, trackId, () => {});
                }
            };

            (async () => {
                try {
                    if (typeof caches !== 'undefined' && caches && typeof caches.open === 'function') {
                        try {
                            const tCache = await caches.open('yt-player-thumbs');
                            const cached = await tCache.match(thumbUrl, { ignoreSearch: true });
                            if (cached && cached.ok && cached.type !== 'opaque') {
                                const cBuf = await cached.arrayBuffer();
                                const cLen = parseInt((cached.headers && cached.headers.get && cached.headers.get('Content-Length')) || '0', 10);
                                if (cBuf && cBuf.byteLength > 0 && (cLen === 0 || cBuf.byteLength >= cLen) && (typeof isValidImageBytes !== 'function' || isValidImageBytes(cBuf))) {
                                    const cType = (cached.headers && cached.headers.get && cached.headers.get('Content-Type')) || 'image/webp';
                                    await handleValidatedThumbResponse(cBuf, cType);
                                    return;
                                }
                                await tCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                            }
                        } catch (_) {}
                    }

                    if (isAbortedOrStale()) {
                        cleanupInFlight();
                        thumbCache.delete(thumbUrl);
                        if (typeof unmarkTrackThumbCached === 'function') unmarkTrackThumbCached(thumbUrl);
                        return;
                    }

                    // Bypass Service Worker cloning so disabling thumbs immediately aborts the direct browser socket
                    const fetchUrl = thumbUrl.includes('?') ? `${thumbUrl}&bypass=true` : `${thumbUrl}?bypass=true`;
                    const response = await fetch(fetchUrl, { signal: ctrl.signal, priority: 'low', cache: 'no-store' });
                    if (isAbortedOrStale()) {
                        cleanupInFlight();
                        thumbCache.delete(thumbUrl);
                        if (typeof unmarkTrackThumbCached === 'function') unmarkTrackThumbCached(thumbUrl);
                        return;
                    }
                    if (!response || !response.ok || response.status === 429 || response.type === 'opaque') {
                        throw new Error('Thumb response invalid');
                    }
                    const buf = await response.arrayBuffer();
                    if (isAbortedOrStale()) {
                        cleanupInFlight();
                        thumbCache.delete(thumbUrl);
                        if (typeof unmarkTrackThumbCached === 'function') unmarkTrackThumbCached(thumbUrl);
                        return;
                    }
                    const expectedLen = parseInt((response.headers && response.headers.get && response.headers.get('Content-Length')) || '0', 10);
                    const validBytes = (expectedLen === 0 || buf.byteLength >= expectedLen)
                        && (typeof isValidImageBytes !== 'function' || isValidImageBytes(buf));
                    if (!validBytes) {
                        if (typeof caches !== 'undefined' && caches && typeof caches.open === 'function') {
                            caches.open('yt-player-thumbs').then(c => c.delete(thumbUrl, { ignoreSearch: true })).catch(() => {});
                        }
                        throw new Error('Thumb payload truncated');
                    }

                    const contentType = (response.headers && response.headers.get && response.headers.get('Content-Type')) || 'image/webp';
                    if (typeof caches !== 'undefined' && caches && typeof caches.open === 'function') {
                        caches.open('yt-player-thumbs').then(cache => {
                            if (!isAbortedOrStale()) {
                                const cachedRes = new Response(buf, {
                                    status: 200,
                                    headers: { 'Content-Type': contentType, 'Content-Length': buf.byteLength.toString() }
                                });
                                return cache.put(thumbUrl, cachedRes);
                            }
                        }).catch(() => {});
                    }

                    await handleValidatedThumbResponse(buf, contentType);
                } catch (_) {
                    cleanupInFlight();
                    thumbCache.delete(thumbUrl);
                    if (ctrl && ctrl.signal && ctrl.signal.aborted) {
                        if (typeof unmarkTrackThumbCached === 'function') unmarkTrackThumbCached(thumbUrl);
                        return;
                    }
                    if (!(typeof thumbsDisabled !== 'undefined' && thumbsDisabled) && ((typeof window !== 'undefined' && (window.thumbLoadGeneration || 0)) === gen)) {
                        scheduleThumbRetry(thumbUrl);
                    }
                }
            })();
            return;
        }

        const loader = new Image();
        loader.crossOrigin = "anonymous";
        loader.fetchPriority = "low";
        activeThumbImageLoaders.add(loader);
        loader.src = thumbUrl;

        const cleanupLoader = () => {
            activeThumbImageLoaders.delete(loader);
            cleanupInFlight();
        };

        const onLoaded = () => {
            cleanupLoader();
            if ((typeof thumbsDisabled !== 'undefined' && thumbsDisabled) || ((typeof window !== 'undefined' && (window.thumbLoadGeneration || 0)) !== gen)) {
                thumbCache.delete(thumbUrl);
                if (typeof unmarkTrackThumbCached === 'function') unmarkTrackThumbCached(thumbUrl);
                return;
            }
            if ((typeof loader.naturalWidth === 'number' && loader.naturalWidth === 0) || (typeof loader.naturalHeight === 'number' && loader.naturalHeight === 0)) {
                thumbCache.delete(thumbUrl);
                scheduleThumbRetry(thumbUrl);
                return;
            }
            thumbCache.set(thumbUrl, { status: 'loaded', resolvedUrl: thumbUrl });
            thumbRetryCounts.delete(thumbUrl);
            paintThumbNodes(thumbUrl, thumbUrl);
            if (typeof getSquareArtwork === 'function' && trackId && !(typeof thumbsDisabled !== 'undefined' && thumbsDisabled)) {
                getSquareArtwork(thumbUrl, trackId, () => {});
            }
        };

        const onFailed = () => {
            cleanupLoader();
            thumbCache.delete(thumbUrl);
            if (!(typeof thumbsDisabled !== 'undefined' && thumbsDisabled) && ((typeof window !== 'undefined' && (window.thumbLoadGeneration || 0)) === gen)) {
                scheduleThumbRetry(thumbUrl);
            }
        };

        if (typeof loader.decode === 'function') {
            loader.decode().then(onLoaded).catch(onFailed);
        } else {
            loader.onload = onLoaded;
            loader.onerror = onFailed;
        }
    }

    function stripActiveThumbnailRequests() {
        if (typeof window !== 'undefined') {
            window.thumbLoadGeneration = (window.thumbLoadGeneration || 0) + 1;
        }
        // 1. Cancel all scheduled retry timers immediately
        for (const timerId of thumbRetryTimers.values()) {
            clearTimeout(timerId);
        }
        thumbRetryTimers.clear();
        thumbRetryCounts.clear();

        // 2. Collect partial / in-flight thumbnail URLs and track IDs before tearing down state
        const urlsToStrip = new Set();
        const trackIdsToStrip = new Set();

        for (const [kUrl, entry] of thumbCache.entries()) {
            if (!entry || entry.status !== 'loaded') {
                urlsToStrip.add(kUrl);
                if (entry && entry.trackId) trackIdsToStrip.add(entry.trackId);
                thumbCache.delete(kUrl);
            }
        }
        if (typeof window !== 'undefined' && window.inFlightThumbUrls) {
            for (const u of window.inFlightThumbUrls) urlsToStrip.add(u);
            window.inFlightThumbUrls.clear();
        }
        if (typeof window !== 'undefined' && window.inFlightThumbTrackIds) {
            for (const [u, idSet] of window.inFlightThumbTrackIds.entries()) {
                urlsToStrip.add(u);
                if (idSet) {
                    for (const tid of idSet) trackIdsToStrip.add(tid);
                }
            }
            window.inFlightThumbTrackIds.clear();
        }

        // 3. Abort all active fetch AbortControllers for thumbnail downloads / square prep
        if (typeof window !== 'undefined' && window.inFlightThumbControllersByUrl) {
            window.inFlightThumbControllersByUrl.clear();
        }
        if (typeof window !== 'undefined' && window.activeThumbAbortControllers) {
            for (const ctrl of window.activeThumbAbortControllers) {
                try { ctrl.abort(); } catch (e) {}
            }
            window.activeThumbAbortControllers.clear();
        }

        // 4. Abort all active Image() thumbnail loaders immediately
        for (const img of activeThumbImageLoaders) {
            try {
                img.onload = null;
                img.onerror = null;
                if (typeof img.removeAttribute === 'function') img.removeAttribute('src');
                img.src = '';
            } catch (e) {}
        }
        activeThumbImageLoaders.clear();

        // 5. Strip player albumArt element and pooled list thumbnail nodes
        if (typeof albumArt !== 'undefined' && albumArt) {
            const curSrc = (typeof albumArt.getAttribute === 'function' ? albumArt.getAttribute('src') : null) || albumArt.src;
            if (curSrc && (!albumArt.complete || !albumArt.naturalWidth)) {
                urlsToStrip.add(String(curSrc));
            }
            albumArt.onload = null;
            albumArt.onerror = null;
            if (typeof albumArt.removeAttribute === 'function') albumArt.removeAttribute('src');
            albumArt.style.display = 'none';
        }
        if (typeof trackList !== 'undefined' && trackList && trackList.children) {
            const kids = trackList.children;
            for (let k = 0; k < kids.length; k++) {
                const td = kids[k].childNodes && kids[k].childNodes[0];
                if (td && td.classList && td.classList.contains('track-thumb')) {
                    if (td.dataset && td.dataset.targetSrc) {
                        const tSrc = td.dataset.targetSrc;
                        const cEntry = thumbCache.get(tSrc);
                        if (!cEntry || cEntry.status !== 'loaded') {
                            urlsToStrip.add(tSrc);
                        }
                        delete td.dataset.targetSrc;
                    }
                    td.style.backgroundImage = 'none';
                    td.style.display = 'none';
                }
            }
        }

        // 6. Unmark partially downloaded items in memory & clear pending/partial square art
        if (typeof window !== 'undefined' && typeof window.clearPendingSquareArtwork === 'function') {
            window.clearPendingSquareArtwork(Array.from(trackIdsToStrip));
        }
        if (typeof artworkSquareCache !== 'undefined') {
            for (const tid of trackIdsToStrip) {
                artworkSquareCache.delete(tid);
            }
        }
        if (typeof unmarkTrackThumbCached === 'function') {
            for (const u of urlsToStrip) {
                unmarkTrackThumbCached(u);
            }
        }

        // 7. Purge any partial/incomplete/corrupted thumbnail entries from yt-player-thumbs
        if (typeof window !== 'undefined' && typeof window.purgePartialCachedThumbs === 'function') {
            return window.purgePartialCachedThumbs(Array.from(urlsToStrip));
        }
        return Promise.resolve();
    }

    function retryFailedThumbsOnOnline() {
        thumbRetryCounts.clear();
        for (const [k, v] of thumbCache.entries()) {
            if (!v || v.status !== 'loaded') {
                thumbCache.delete(k);
            }
        }
        if (typeof thumbsDisabled !== 'undefined' && !thumbsDisabled && typeof renderVirtualTracks === 'function') {
            lastStartIndex = -1;
            lastEndIndex = -1;
            renderVirtualTracks();
        }
    }
    function setPlayerAlbumArtSource(thumbUrl, onLoadedCb = null, forceReset = false) {
        if (typeof albumArt === 'undefined' || !albumArt || !thumbUrl || (typeof thumbsDisabled !== 'undefined' && thumbsDisabled)) return;
        if (typeof albumArtContainer !== 'undefined' && albumArtContainer) {
            if (albumArtContainer.classList) albumArtContainer.classList.remove('no-art');
            if (albumArtContainer.dataset) delete albumArtContainer.dataset.thumbLoadFailed;
        }
        if (typeof thumbToggleHint !== 'undefined' && thumbToggleHint) {
            thumbToggleHint.style.display = 'none';
        }
        const gen = (typeof window !== 'undefined' && window.thumbLoadGeneration) ? window.thumbLoadGeneration : 0;
        albumArt.style.display = 'block';
        albumArt.onload = function() {
            if ((typeof thumbsDisabled !== 'undefined' && thumbsDisabled) || ((typeof window !== 'undefined' && (window.thumbLoadGeneration || 0)) !== gen)) {
                this.onload = null;
                this.onerror = null;
                this.removeAttribute('src');
                this.style.display = 'none';
                return;
            }
            if (typeof albumArtContainer !== 'undefined' && albumArtContainer) {
                if (albumArtContainer.classList) albumArtContainer.classList.remove('no-art');
                if (albumArtContainer.dataset) delete albumArtContainer.dataset.thumbLoadFailed;
            }
            if (typeof thumbToggleHint !== 'undefined' && thumbToggleHint) {
                thumbToggleHint.style.display = 'none';
            }
            if (typeof window !== 'undefined' && typeof window.syncArtWidth === 'function') {
                window.syncArtWidth();
            }
            if (typeof onLoadedCb === 'function') onLoadedCb();
        };
        albumArt.onerror = function() {
            this.removeAttribute('src');
            this.style.display = 'none';
            if ((typeof thumbsDisabled !== 'undefined' && thumbsDisabled) || ((typeof window !== 'undefined' && (window.thumbLoadGeneration || 0)) !== gen)) {
                return;
            }
            if (typeof albumArtContainer !== 'undefined' && albumArtContainer) {
                if (albumArtContainer.classList) albumArtContainer.classList.add('no-art');
                if (albumArtContainer.dataset) albumArtContainer.dataset.thumbLoadFailed = 'true';
            }
            if (typeof thumbToggleHint !== 'undefined' && thumbToggleHint) {
                thumbToggleHint.style.display = 'inline-flex';
                thumbToggleHint.innerHTML = 'Artwork unavailable offline';
            }
            if (typeof nowPlaying !== 'undefined' && nowPlaying) {
                nowPlaying.style.removeProperty('--art-width');
            }
        };
        if (forceReset) {
            albumArt.removeAttribute('src');
        }
        albumArt.src = thumbUrl;
    }

    if (typeof window !== 'undefined') {
        window.retryFailedThumbsOnOnline = retryFailedThumbsOnOnline;
        window.setPlayerAlbumArtSource = setPlayerAlbumArtSource;
        window.stripActiveThumbnailRequests = stripActiveThumbnailRequests;
    }

    // Lazy Track Template (Instantiated on first render, zero overhead during bundle evaluation)
    let trackTemplate = null;
    function getTrackTemplate() {
        if (!trackTemplate) {
            trackTemplate = document.createElement("li");
            trackTemplate.className = "track-item";
            const tThumb = document.createElement("div");
            tThumb.className = "track-thumb";
            const tSpan = document.createElement("span");
            tSpan.style.flex = "1";
            tSpan.style.whiteSpace = "nowrap";
            tSpan.style.overflow = "hidden";
            tSpan.style.textOverflow = "ellipsis";
            const tLink = document.createElement("a");
            tLink.target = "_blank";
            tLink.rel = "noopener noreferrer";
            tLink.className = "yt-link-icon";
            tLink.title = "Open on YouTube";
            tLink.setAttribute("aria-label", "Open track on YouTube");
            tLink.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3.9 12c0-1.71 1.39-3.1 3.1-3.1h4V7H7c-2.76 0-5 2.24-5 5s2.24 5 5 5h4v-1.9H7c-1.71 0-3.1-1.39-3.1-3.1zM8 13h8v-2H8v2zm9-6h-4v1.9h4c1.71 0 3.1 1.39 3.1 3.1s-1.39 3.1-3.1 3.1h-4V17h4c2.76 0 5-2.24 5-5s-2.24-5-5-5z"/></svg>';
            trackTemplate.appendChild(tThumb);
            trackTemplate.appendChild(tSpan);
            trackTemplate.appendChild(tLink);
        }
        return trackTemplate;
    }

    applyShuffleUI();
    applyRepeatUI();
    function isRootScrollMode() {
        if (typeof window === 'undefined') return false;
        if (typeof window.matchMedia === 'function') {
            return window.matchMedia('(max-width: 750px) and (orientation: portrait)').matches;
        }
        return window.innerWidth <= 750 && window.innerHeight >= window.innerWidth;
    }

    function getStickyHeaderHeight() {
        if (!isRootScrollMode() || typeof document === 'undefined') return 0;
        const headerEl = document.querySelector('.header');
        return headerEl ? (headerEl.offsetHeight || 0) : 0;
    }

    function getActiveTrackReferenceEl() {
        if (typeof trackList !== 'undefined' && trackList && trackList.style && trackList.style.display !== 'none') {
            return trackList;
        }
        return playlistContainer;
    }

    function getTrackListTopOffset() {
        if (!isRootScrollMode()) return 0;
        const trackEl = getActiveTrackReferenceEl();
        if (!trackEl || typeof trackEl.getBoundingClientRect !== 'function') return 0;
        const docTop = trackEl.getBoundingClientRect().top + (window.scrollY || window.pageYOffset || 0);
        return Math.max(0, Math.round(docTop - getStickyHeaderHeight()));
    }

    function getPlaylistScrollTop() {
        if (isRootScrollMode()) {
            const headerHeight = getStickyHeaderHeight();
            const trackEl = getActiveTrackReferenceEl();
            if (trackEl && typeof trackEl.getBoundingClientRect === 'function') {
                return Math.max(0, headerHeight - trackEl.getBoundingClientRect().top);
            }
            return Math.max(0, window.scrollY || window.pageYOffset || 0);
        }
        return playlistContainer ? playlistContainer.scrollTop : 0;
    }

    function getPlaylistViewportHeight() {
        if (isRootScrollMode()) {
            const headerHeight = getStickyHeaderHeight();
            const docEl = typeof document !== 'undefined' ? document.documentElement : null;
            const winH = window.innerHeight || (docEl ? docEl.clientHeight : 0) || 400;
            return Math.max(120, winH - headerHeight);
        }
        return (playlistContainer && playlistContainer.clientHeight) ? playlistContainer.clientHeight : 400;
    }

    function getPlaylistMaxScroll() {
        if (isRootScrollMode()) {
            const docEl = typeof document !== 'undefined' ? document.documentElement : null;
            const scrollH = docEl ? docEl.scrollHeight : 0;
            const winH = window.innerHeight || (docEl ? docEl.clientHeight : 0);
            return Math.max(0, scrollH - winH);
        }
        if (!playlistContainer) return 0;
        return Math.max(0, playlistContainer.scrollHeight - playlistContainer.clientHeight);
    }

    function scrollPlaylistTo(top) {
        const safeTop = Math.max(0, top);
        if (isRootScrollMode()) {
            if (typeof window.scrollTo === 'function') {
                window.scrollTo({ top: safeTop, behavior: "instant" });
            }
            return;
        }
        if (playlistContainer) {
            playlistContainer.scrollTop = safeTop;
            if (typeof playlistContainer.scrollTo === 'function') {
                playlistContainer.scrollTo({ top: safeTop, behavior: "instant" });
            }
        }
    }

    if (typeof window !== 'undefined') {
        window.isRootScrollMode = isRootScrollMode;
        window.getStickyHeaderHeight = getStickyHeaderHeight;
        window.getPlaylistScrollTop = getPlaylistScrollTop;
        window.getPlaylistViewportHeight = getPlaylistViewportHeight;
        window.getPlaylistMaxScroll = getPlaylistMaxScroll;
        window.scrollPlaylistTo = scrollPlaylistTo;
    }

    function renderVirtualTracks() {
        if (!currentPlaylistData || currentPlaylistData.length === 0) return;
        
        if (filteredIndices.length === 0) {
            isRendering = false;
            return;
        }

        const scrollTop = getPlaylistScrollTop();
        const containerHeight = getPlaylistViewportHeight();

        // Render buffer (3 items above and below viewport for smooth scrolling without over-fetching)
        const startIndex = Math.max(0, Math.floor(scrollTop / ITEM_HEIGHT) - 3);
        const endIndex = Math.min(filteredIndices.length - 1, Math.ceil((scrollTop + containerHeight) / ITEM_HEIGHT) + 3);

        // Only redraw DOM if the index window actually shifted
        if (lastStartIndex === startIndex && lastEndIndex === endIndex) {
            isRendering = false;
            return; 
        }

        lastStartIndex = startIndex;
        lastEndIndex = endIndex;
        isRendering = true;

        const requiredNodes = Math.max(0, endIndex - startIndex + 1);
        const currentPl = playlistSelect.value;
        
        // Fast Template Cloned DOM Object Pooling
        while (trackList.children.length < requiredNodes) {
            const li = getTrackTemplate().cloneNode(true);
            li.lastElementChild.addEventListener("click", (e) => e.stopPropagation());
            trackList.appendChild(li);
        }
        poolInitialized = true;
        
        // Hide any excess pooled nodes
        for (let i = requiredNodes; i < trackList.children.length; i++) {
            trackList.children[i].style.display = "none";
        }

        let childIdx = 0;
        for (let i = startIndex; i <= endIndex; i++) {
            const item = filteredIndices[i];
            const plData = (allDatabases && allDatabases[item.playlist]) || (item.playlist === currentPl ? currentPlaylistData : null);
            if (!plData || !plData[item.index]) continue;
            const track = plData[item.index];
            const li = trackList.children[childIdx++];
            const thumbDiv = li.childNodes[0];
            const textSpan = li.childNodes[1];
            const linkA = li.childNodes[2];
            
            li.style.display = "flex";
            li.dataset.playlist = item.playlist;
            li.dataset.index = item.index;
            li.dataset.originalIndex = item.index;
            li.classList.remove("active", "search-active-match", "search-highlight", "snapping", "is-swiping", "slide-enqueue", "slide-download");
            li.style.transition = 'none';
            li.style.removeProperty('--swipe-x');
            li.style.transform = `translate3d(0, ${i * ITEM_HEIGHT}px, 0)`;
            
            const isCurrentPlaylist = (item.playlist === currentPl);
            const hasSearchQuery = (typeof searchInput !== 'undefined' && searchInput && searchInput.value.trim() !== "");
            const isSearching = (selectedSearchIndex >= 0 && hasSearchQuery);
            const isActiveItem = (item.playlist === globalActivePlaylist && item.index == globalActiveOriginalIndex);
            if (isActiveItem) {
                li.classList.add('active');
                if (hasSearchQuery) {
                    li.classList.add('search-active-match');
                }
            }
            if (isSearching && i === selectedSearchIndex) {
                li.classList.add("search-highlight");
            }
            
            let text = `${track.title} - ${track.channel}`;
            
            if (!isCurrentPlaylist) {
                text = `[In ${item.playlist}] ` + text;
                li.style.color = isActiveItem ? '' : 'var(--text-secondary)';
            } else {
                li.style.color = ''; // reset to CSS default
            }
            
            if (track.is_dead) {
                li.style.color = '#ff5555';
                text += ' [DEAD]';
            }
            
            if (!thumbsDisabled && getThumbUrl(track)) {
                const thumbUrl = getThumbUrl(track);
                thumbDiv.dataset.targetSrc = thumbUrl;

                const cached = thumbCache.get(thumbUrl);
                if (cached && cached.status === 'loaded') {
                    thumbDiv.style.backgroundImage = `url("${cached.resolvedUrl}")`;
                } else {
                    // Blank recycled node so a previous track image never flashes as wrong.
                    // Async completion repaints via paintThumbNodes lookup, not closure node.
                    thumbDiv.style.backgroundImage = 'none';

                    if (!cached && !isScrollingFast) {
                        requestThumbLoad(thumbUrl, track && track.id);
                    }
                }
                thumbDiv.style.display = "block";
            } else {
                thumbDiv.style.display = "none";
                thumbDiv.style.backgroundImage = 'none';
                delete thumbDiv.dataset.targetSrc;
            }
            
            textSpan.textContent = text;
            li.title = `${item.index + 1}. ${text}`; // Tooltip for full visibility of long names
            linkA.href = track.url || `https://www.youtube.com/watch?v=${track.id}`;
        }
        
        isRendering = false;
        if (typeof window.updatePlaylistScrollArrow === 'function') {
            window.updatePlaylistScrollArrow();
        }
    }
    function scrollToTrack(originalIndex, forceScroll = false, allowScroll = true) {
        if (!allowScroll) {
            lastStartIndex = -1;
            renderVirtualTracks();
            return;
        }
        const currentPl = playlistSelect.value;
        const virtualIndex = filteredIndices.findIndex(item => item.playlist === currentPl && item.index == originalIndex);
        
        if (virtualIndex === -1) {
            // Track is currently filtered out of view, silently update active class state
            lastStartIndex = -1;
            renderVirtualTracks();
            return; 
        }
        
        const isUserActiveScrolling = (Date.now() - lastUserScrollTime < 1500) || isScrollingFast;
        if (forceScroll || !isUserActiveScrolling) {
            const scrollPos = virtualIndex * ITEM_HEIGHT;
            const rootScroll = isRootScrollMode();
            const containerHeight = rootScroll ? Math.max(120, getPlaylistViewportHeight() - 75) : (playlistContainer.clientHeight || 400);
            const targetTop = Math.max(0, scrollPos - (containerHeight / 2) + (ITEM_HEIGHT / 2));
            if (typeof window !== 'undefined') {
                window.isProgrammaticPlaylistScroll = true;
                if (window._progScrollTimer) clearTimeout(window._progScrollTimer);
                window._progScrollTimer = setTimeout(() => {
                    window.isProgrammaticPlaylistScroll = false;
                }, 150);
            }
            if (rootScroll) {
                scrollPlaylistTo(targetTop + getTrackListTopOffset());
            } else {
                playlistContainer.scrollTop = targetTop;
                if (typeof playlistContainer.scrollTo === 'function') {
                    playlistContainer.scrollTo({ 
                        top: targetTop, 
                        behavior: "instant" 
                    });
                }
            }
            if (typeof requestAnimationFrame === 'function' && forceScroll) {
                requestAnimationFrame(() => {
                    const stillRoot = isRootScrollMode();
                    const refreshedHeight = stillRoot ? Math.max(120, getPlaylistViewportHeight() - 75) : (playlistContainer.clientHeight || containerHeight);
                    const refinedTop = Math.max(0, scrollPos - (refreshedHeight / 2) + (ITEM_HEIGHT / 2));
                    if (typeof window !== 'undefined') {
                        window.isProgrammaticPlaylistScroll = true;
                        if (window._progScrollTimer) clearTimeout(window._progScrollTimer);
                        window._progScrollTimer = setTimeout(() => {
                            window.isProgrammaticPlaylistScroll = false;
                        }, 150);
                    }
                    if (stillRoot) {
                        scrollPlaylistTo(refinedTop + getTrackListTopOffset());
                    } else {
                        playlistContainer.scrollTop = refinedTop;
                        if (typeof playlistContainer.scrollTo === 'function') {
                            playlistContainer.scrollTo({ top: refinedTop, behavior: "instant" });
                        }
                    }
                    lastStartIndex = -1;
                    renderVirtualTracks();
                });
            }
        }
        
        // Force highlight update immediately even during scroll
        lastStartIndex = -1;
        renderVirtualTracks();
    }
    function setPlayUI(isPlaying) {
        if (isPlaying) {
            iconPlay.style.display = 'none';
            iconPause.style.display = 'block';
        } else {
            iconPlay.style.display = 'block';
            iconPause.style.display = 'none';
        }
    }

    let lastBufferUrl = '';
    let lastBufferSignature = '';
    let lastStreamBufferSyncTime = 0;

    function renderBufferBarsInternal() {
        const container = document.getElementById("buffer-container") || document.getElementById("seek-track");
        if (!container) return;

        const currentUrl = (audioPlayer && (audioPlayer._currentUrl || audioPlayer.src)) || '';
        if (currentUrl && currentUrl !== lastBufferUrl) {
            lastBufferUrl = currentUrl;
            lastBufferSignature = 'empty';
            container.innerHTML = '';
        }

        const isComplete = (audioPlayer && audioPlayer._streamDone) || false;
        if (isComplete) {
            if (lastBufferSignature === 'complete') return;
            lastBufferSignature = 'complete';
            let html = `<div class="buffer-segment" style="left:0%;width:100%;"></div>`;
            container.innerHTML = html;
            return;
        }

        if (audioPlayer && audioPlayer.switching) {
            return;
        }

        const max = parseFloat(seekBar.max) || 0;
        if (max <= 0) {
            if (lastBufferSignature !== 'empty') {
                container.innerHTML = '';
                lastBufferSignature = 'empty';
            }
            return;
        }

        const buffered = audioPlayer ? audioPlayer.buffered : null;
        if (!buffered || buffered.length === 0) {
            if (lastBufferSignature === '' || lastBufferSignature === 'empty') {
                container.innerHTML = '';
                lastBufferSignature = 'empty';
            }
            return;
        }

        let sig = `${max.toFixed(0)}_`;
        for (let i = 0; i < buffered.length; i++) {
            sig += `${buffered.start(i).toFixed(1)}-${buffered.end(i).toFixed(1)}_`;
        }
        if (sig === lastBufferSignature) return;
        lastBufferSignature = sig;

        let html = '';
        for (let i = 0; i < buffered.length; i++) {
            const start = buffered.start(i);
            const end = buffered.end(i);
            if (end <= start) continue;
            const leftPct = Math.min(100, Math.max(0, (start / max) * 100));
            let widthPct = Math.min(100 - leftPct, Math.max(0, ((end - start) / max) * 100));
            if (max > 0 && end >= max - 2) {
                widthPct = 100 - leftPct;
            }
            if (widthPct > 0) {
                html += `<div class="buffer-segment" style="left:${leftPct.toFixed(2)}%;width:${widthPct.toFixed(2)}%;"></div>`;
            }
        }
        if (html) {
            container.innerHTML = html;
        }
    }

    function updateBufferProgress() {
        if (typeof document !== 'undefined' && document.hidden) return;
        if (typeof window !== 'undefined' && window.isPlaybackUiIdle) return;
        if (audioPlayer && audioPlayer._streamDone && lastBufferSignature === 'complete') return;
        renderBufferBarsInternal();
    }

    function syncBufferProgressOnStream() {
        if (typeof document !== 'undefined' && document.hidden) return;
        if (audioPlayer && audioPlayer._streamDone && lastBufferSignature === 'complete') return;
        const isComplete = (audioPlayer && audioPlayer._streamDone) || false;
        const now = Date.now();
        if (!isComplete && typeof window !== 'undefined' && window.isPlaybackUiIdle && (now - lastStreamBufferSyncTime) < 500) {
            return;
        }
        lastStreamBufferSyncTime = now;
        renderBufferBarsInternal();
    }
    window.updateBufferProgress = updateBufferProgress;
    window.syncBufferProgressOnStream = syncBufferProgressOnStream;

    function updateTimeUI(seconds) {
        if (typeof document !== 'undefined' && document.hidden) return;
        const max = parseFloat(seekBar.max) || 0;
        if (seconds > max && audioPlayer && audioPlayer.duration && !isNaN(audioPlayer.duration) && audioPlayer.duration !== Infinity) {
            const trueDur = Math.floor(audioPlayer.duration);
            if (trueDur > max) {
                seekBar.max = trueDur;
                const formattedDur = formatTime(trueDur);
                if (totalTimeDisplay.textContent !== formattedDur) {
                    totalTimeDisplay.textContent = formattedDur;
                }
            }
        }
        const roundedSec = Math.floor(seconds);
        if (roundedSec !== lastRenderTime) {
            if (isFinite(seconds) && seekBar.value != roundedSec) {
                seekBar.value = roundedSec;
            }
            const formatted = formatTime(roundedSec);
            if (currentTimeDisplay.textContent !== formatted) {
                currentTimeDisplay.textContent = formatted;
            }
            lastRenderTime = roundedSec;
        }
    }

    function getPurpleNoteAssetUrl() {
        try {
            if (typeof window !== 'undefined' && window.location && /^https?:$/i.test(window.location.protocol)) {
                return new URL('assets/purple-note.png', window.location.href).href;
            }
        } catch (e) {}
        return null;
    }
    function getPurpleNoteArtwork() {
        return PURPLE_NOTE_PNG_DATA_URI || getPurpleNoteAssetUrl();
    }
    function getPurpleNoteArtworkList() {
        const list = [
            { src: PURPLE_NOTE_PNG_DATA_URI, sizes: '256x256', type: 'image/png' }
        ];
        if (!PURPLE_NOTE_PNG_DATA_URI) {
            const assetUrl = getPurpleNoteAssetUrl();
            if (assetUrl) {
                list.push({ src: assetUrl, sizes: '256x256', type: 'image/png' });
            }
        }
        return list;
    }
