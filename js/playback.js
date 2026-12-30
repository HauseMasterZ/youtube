
    function isPlaylistDataIdentical(a, b) {
        if (a === b) return true;
        if (!a || !b || a.length !== b.length) return false;
        const len = a.length;
        for (let i = 0; i < len; i++) {
            const idA = Array.isArray(a[i]) ? a[i][0] : a[i]?.id;
            const idB = Array.isArray(b[i]) ? b[i][0] : b[i]?.id;
            if (idA !== idB) return false;
            const durA = Array.isArray(a[i]) ? a[i][3] : a[i]?.duration;
            const durB = Array.isArray(b[i]) ? b[i][3] : b[i]?.duration;
            if (durA !== durB) return false;
        }
        return true;
    }

    let currentPlaylistLoadId = 0;

    function applyPlaylistData(folderName, normalizedData, isRevalidation = false, totalCount = 0) {
        const prevData = allDatabases[folderName];
        
        // Fast O(1) change detection to prevent main thread blocking and unnecessary DOM mutations
        if (isRevalidation && prevData && isPlaylistDataIdentical(prevData, normalizedData)) {
            return; // Zero changes, zero DOM churn
        }

        allDatabases[folderName] = normalizedData;

        if (typeof window.rebuildCrossShuffleDeck === 'function') {
            window.rebuildCrossShuffleDeck();
        }

        const isCurrentlyViewing = (playlistSelect.value === folderName);
        if (!isCurrentlyViewing) return;

        // Active playing track ID preservation or staged track reconciliation across background playlist updates
        let targetTrackId = null;
        if (globalActivePlaylist === folderName) {
            if (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackId) {
                targetTrackId = window._stagedLastPlayedTrack.trackId;
            } else if (globalActiveOriginalIndex >= 0 && prevData && prevData[globalActiveOriginalIndex]) {
                targetTrackId = prevData[globalActiveOriginalIndex].id;
            }
        }

        if (targetTrackId && globalActivePlaylist === folderName) {
            const newIndex = normalizedData.findIndex(t => t.id === targetTrackId);
            if (newIndex !== -1) {
                globalActiveOriginalIndex = newIndex;
                if (queueIndex === -1 || (window._stagedLastPlayedTrack && queueIndex === window._stagedLastPlayedTrack.queueIndex)) {
                    queueIndex = newIndex;
                }
            }
        }

        // Reconstruct playQueue if it was staged or empty
        if (globalActivePlaylist === folderName) {
            if (shuffleMode === 2) {
                if (!playQueue || playQueue.length <= 1 || playQueue.length < normalizedData.length) {
                    generateQueue(false, folderName);
                }
            } else if (shuffleMode !== 1) {
                if (!playQueue || playQueue.length <= 1 || playQueue.length < normalizedData.length) {
                    playQueue = Array.from({length: normalizedData.length}, (_, i) => i);
                    playQueueFrontier = -1;
                    if (globalActiveOriginalIndex >= 0) {
                        queueIndex = globalActiveOriginalIndex;
                    }
                }
            }
        }

        if (shuffleMode === 1 && crossShuffleHistory.length === 0 && typeof window.rebuildCrossShuffleDeck === 'function') {
            window.rebuildCrossShuffleDeck();
            if (globalActivePlaylist && globalActiveOriginalIndex >= 0) {
                const foundPos = crossShuffleHistory.findIndex(t => t.playlist === globalActivePlaylist && t.index === globalActiveOriginalIndex);
                if (foundPos !== -1) {
                    crossShufflePos = foundPos;
                    crossShuffleFrontier = Math.max(crossShuffleFrontier, crossShufflePos);
                }
            }
        }

        currentPlaylistData = normalizedData;
        const filterText = searchInput ? searchInput.value.trim().toLowerCase() : '';

        if (!filterText) {
            const effectiveLen = (totalCount > 0 && totalCount > currentPlaylistData.length) ? totalCount : currentPlaylistData.length;
            const indices = new Array(effectiveLen);
            for (let i = 0; i < effectiveLen; i++) {
                indices[i] = { playlist: folderName, index: i };
            }
            filteredIndices = indices;
        }

        const effectiveTotal = (totalCount > filteredIndices.length && !filterText) ? totalCount : filteredIndices.length;
        trackList.style.height = `${effectiveTotal * ITEM_HEIGHT}px`;
        if (!poolInitialized || trackList.querySelector('.track-skeleton')) {
            trackList.innerHTML = '';
            poolInitialized = false;
        }
        lastStartIndex = -1;

        trackList.style.display = 'block';
        playlistMessage.style.display = 'none';

        renderVirtualTracks();

        const shouldInitialScroll = !isRevalidation || (window._stagedLastPlayedTrack && !window._stagedLastPlayedTrackScrolled);
        if (shouldInitialScroll) {
            if (globalActivePlaylist === folderName && globalActiveOriginalIndex !== -1) {
                scrollToTrack(globalActiveOriginalIndex, true);
                window._stagedLastPlayedTrackScrolled = true;
            } else if (!isRevalidation) {
                if (typeof isRootScrollMode === 'function' && isRootScrollMode() && typeof scrollPlaylistTo === 'function') {
                    scrollPlaylistTo(0);
                } else {
                    playlistContainer.scrollTop = 0;
                }
            }
        }
    }

    function applyNormalizedDataInChunks(rawData, folderName, isRevalidation = false) {
        if (!Array.isArray(rawData)) return;

        const prevData = allDatabases[folderName];
        if (isRevalidation && prevData && isPlaylistDataIdentical(prevData, rawData)) {
            return;
        }

        let capturedTargetTrackId = null;
        if (globalActivePlaylist === folderName) {
            if (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackId) {
                capturedTargetTrackId = window._stagedLastPlayedTrack.trackId;
            } else if (typeof window.getCurrentPlayingTrackId === 'function' && window.getCurrentPlayingTrackId()) {
                capturedTargetTrackId = window.getCurrentPlayingTrackId();
            } else if (globalActiveOriginalIndex >= 0) {
                if (prevData && prevData[globalActiveOriginalIndex]) {
                    capturedTargetTrackId = Array.isArray(prevData[globalActiveOriginalIndex])
                        ? prevData[globalActiveOriginalIndex][0]
                        : prevData[globalActiveOriginalIndex].id;
                } else if (currentPlaylistData && currentPlaylistData[globalActiveOriginalIndex]) {
                    capturedTargetTrackId = currentPlaylistData[globalActiveOriginalIndex].id;
                }
            }
        }

        const validRawData = (typeof isValidTrackItem === 'function') ? rawData.filter(isValidTrackItem) : rawData;
        const loadId = ++currentPlaylistLoadId;
        const totalCount = validRawData.length;
        const INITIAL_CHUNK = 60;
        const CHUNK_SIZE = 200;

        let targetIndexInRaw = -1;
        if (capturedTargetTrackId) {
            targetIndexInRaw = validRawData.findIndex(t => (Array.isArray(t) ? t[0] : t.id) === capturedTargetTrackId);
        }
        if (targetIndexInRaw === -1 && globalActivePlaylist === folderName && globalActiveOriginalIndex >= 0 && globalActiveOriginalIndex < totalCount) {
            targetIndexInRaw = globalActiveOriginalIndex;
        }

        const initialEnd = (targetIndexInRaw >= INITIAL_CHUNK)
            ? Math.min(totalCount, Math.max(INITIAL_CHUNK, targetIndexInRaw + 25))
            : INITIAL_CHUNK;

        window._chunkNormalizationInProgress = (totalCount > initialEnd) ? folderName : null;

        const initialSlice = normalizePlaylistData(validRawData, folderName, 0, initialEnd);
        applyPlaylistData(folderName, initialSlice, isRevalidation, totalCount);

        if (totalCount <= initialEnd) {
            if (window._chunkNormalizationInProgress === folderName) {
                window._chunkNormalizationInProgress = null;
            }
            allDatabases[folderName] = initialSlice;
            let targetTrackId = capturedTargetTrackId;
            if (targetTrackId && globalActivePlaylist === folderName) {
                const newIndex = initialSlice.findIndex(t => t.id === targetTrackId);
                if (newIndex !== -1) {
                    globalActiveOriginalIndex = newIndex;
                }
            }
            if (typeof window.rebuildCrossShuffleDeck === 'function') {
                window.rebuildCrossShuffleDeck();
            }
            if (playlistSelect.value === folderName || globalActivePlaylist === folderName) {
                if (!globalActivePlaylist || queueIndex === -1) {
                    generateQueue(true, folderName);
                } else if (globalActivePlaylist === folderName) {
                    generateQueue(false, folderName);
                }
            }
            return;
        }

        let normalizedAccum = initialSlice.slice();
        let currentIndex = initialSlice.length;

        function processNextChunk() {
            if (loadId !== currentPlaylistLoadId) {
                if (window._chunkNormalizationInProgress === folderName) {
                    window._chunkNormalizationInProgress = null;
                }
                return;
            }

            const chunk = normalizePlaylistData(validRawData, folderName, currentIndex, CHUNK_SIZE);
            for (let i = 0; i < chunk.length; i++) {
                normalizedAccum.push(chunk[i]);
            }
            currentIndex += CHUNK_SIZE;

            allDatabases[folderName] = normalizedAccum;

            if (currentIndex < totalCount) {
                setTimeout(processNextChunk, 0);
            } else {
                if (window._chunkNormalizationInProgress === folderName) {
                    window._chunkNormalizationInProgress = null;
                }
                // Reconcile staged last played track or active track against full database
                let targetTrackId = capturedTargetTrackId;
                if (!targetTrackId && globalActivePlaylist === folderName) {
                    if (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackId) {
                        targetTrackId = window._stagedLastPlayedTrack.trackId;
                    } else if (globalActiveOriginalIndex >= 0 && currentPlaylistData && currentPlaylistData[globalActiveOriginalIndex]) {
                        targetTrackId = currentPlaylistData[globalActiveOriginalIndex].id;
                    }
                }
                if (targetTrackId && globalActivePlaylist === folderName) {
                    const newIndex = normalizedAccum.findIndex(t => t.id === targetTrackId);
                    if (newIndex !== -1) {
                        globalActiveOriginalIndex = newIndex;
                    }
                }

                if (playlistSelect.value === folderName) {
                    currentPlaylistData = normalizedAccum;
                    const filterText = searchInput ? searchInput.value.trim().toLowerCase() : '';
                    if (!filterText) {
                        const len = normalizedAccum.length;
                        const indices = new Array(len);
                        for (let i = 0; i < len; i++) {
                            indices[i] = { playlist: folderName, index: i };
                        }
                        filteredIndices = indices;
                        trackList.style.height = `${filteredIndices.length * ITEM_HEIGHT}px`;
                    }
                    lastStartIndex = -1;
                    renderVirtualTracks();

                    const shouldScrollOnChunkFinish = !isRevalidation || (window._stagedLastPlayedTrack && !window._stagedLastPlayedTrackScrolled);
                    if (shouldScrollOnChunkFinish && globalActivePlaylist === folderName && globalActiveOriginalIndex !== -1) {
                        scrollToTrack(globalActiveOriginalIndex, true);
                        window._stagedLastPlayedTrackScrolled = true;
                    }
                }

                if (typeof window.rebuildCrossShuffleDeck === 'function') {
                    window.rebuildCrossShuffleDeck();
                }
                if (playlistSelect.value === folderName || globalActivePlaylist === folderName) {
                    if (!globalActivePlaylist || queueIndex === -1) {
                        generateQueue(true, folderName);
                    } else if (globalActivePlaylist === folderName) {
                        generateQueue(false, folderName);
                    }
                }
            }
        }

        setTimeout(processNextChunk, 0);
    }

    function showOfflinePlaylistEmptyState(folderName) {
        trackList.style.display = 'none';
        playlistMessage.style.display = 'block';
        playlistMessage.innerHTML = '';

        const wrap = document.createElement('div');
        wrap.className = 'offline-playlist-state';
        wrap.style.padding = '24px 16px';
        wrap.style.textAlign = 'center';

        const title = document.createElement('div');
        title.style.fontSize = '15px';
        title.style.fontWeight = '500';
        title.style.marginBottom = '8px';
        title.textContent = 'Offline - Playlist not cached';

        const sub = document.createElement('div');
        sub.style.fontSize = '13px';
        sub.style.color = 'var(--text-secondary)';
        sub.style.marginBottom = '16px';
        sub.style.lineHeight = '1.4';
        sub.textContent = 'Connect to the internet once to cache this playlist for offline playback.';

        const btn = document.createElement('button');
        btn.id = 'retry-playlist-btn';
        btn.className = 'settings-btn';
        btn.style.padding = '8px 22px';
        btn.style.borderRadius = '20px';
        btn.style.fontSize = '13px';
        btn.style.cursor = 'pointer';
        btn.textContent = 'Retry';
        btn.onclick = () => loadPlaylist(folderName);

        wrap.appendChild(title);
        wrap.appendChild(sub);
        wrap.appendChild(btn);
        playlistMessage.appendChild(wrap);
    }

    function loadPlaylist(folderName) {
        if (typeof window !== 'undefined' && typeof window.abortAllViewportRowThumbs === 'function') {
            window.abortAllViewportRowThumbs();
        }
        selectedSearchIndex = -1;
        if (searchDebounceTimer) {
            clearTimeout(searchDebounceTimer);
            searchDebounceTimer = null;
        }
        const sInput = (typeof searchInput !== 'undefined' && searchInput) ? searchInput : document.getElementById('search-input');
        if (sInput) {
            sInput.value = '';
            if (typeof sInput.blur === 'function') sInput.blur();
        }

        let hasRendered = false;

        // 1. In-Memory Instant Paint (0ms)
        if (allDatabases[folderName] && allDatabases[folderName].length > 0) {
            applyPlaylistData(folderName, allDatabases[folderName], false);
            hasRendered = true;
        }

        // 2. If not in memory, immediately clear stale track reference and show loading state
        if (!hasRendered) {
            currentPlaylistData = [];
            trackList.style.display = 'none';
            playlistMessage.style.display = 'block';
            playlistMessage.textContent = 'Loading...';
            playlistMessage.style.color = 'var(--text-secondary)';
        }

        // 3. Parallel Offline Persistent Cache Lookup (Cache API & IndexedDB)
        const cachePromise = (typeof getCachedPlaylistDatabase === 'function'
            ? getCachedPlaylistDatabase(folderName)
            : ('caches' in window ? caches.match(`${baseUrl}/${folderName}/_Playlist_Database.json`).then(r => r ? r.json() : null) : Promise.resolve(null))
        ).then(cachedData => {
            const alreadyRendered = hasRendered || (currentPlaylistData && currentPlaylistData.length > 0 && playlistSelect && playlistSelect.value === folderName);
            if (cachedData && !alreadyRendered) {
                applyNormalizedDataInChunks(cachedData, folderName, false);
                hasRendered = true;
                if (!globalActivePlaylist || queueIndex === -1) {
                    generateQueue(true, folderName);
                } else if (globalActivePlaylist === folderName) {
                    generateQueue(false, folderName);
                }
            }
            return cachedData;
        }).catch(() => null);

        // 4. Direct Network Stale Revalidation with cache-busting timestamp (soft-gated offline and strictly selected on mobile)
        const isMobile = (typeof isMobileClient === 'function')
            ? isMobileClient()
            : ((typeof isMobileDevice !== 'undefined' && isMobileDevice) || (typeof window !== 'undefined' && window.innerWidth <= 800));
        const isSelectedPlaylist = !playlistSelect || playlistSelect.value === folderName;
        const hasNetwork = (typeof navigator === 'undefined') ? true : (navigator.onLine !== false);
        const shouldRevalidate = (!isMobile || isSelectedPlaylist) && hasNetwork;

        if (shouldRevalidate) {
            const dbUrl = `${baseUrl}/${folderName}/_Playlist_Database.json?t=${Date.now()}`;
            const tFetchStart = (typeof performance !== 'undefined') ? performance.now() : Date.now();
            let wireBytesHint = 0;
            const timeoutPromise = new Promise((_, reject) => {
                setTimeout(() => reject(new Error('Network timeout')), 12000);
            });
            Promise.race([fetch(dbUrl, { cache: 'no-store' }), timeoutPromise])
                .then(res => {
                    if (!res.ok) throw new Error(`HTTP ${res.status}`);
                    const cl = res.headers ? parseInt(res.headers.get('Content-Length') || '0', 10) : 0;
                    if (cl > 0) wireBytesHint = cl;
                    return res.json();
                })
                .then(rawData => {
                    if (Array.isArray(rawData) && rawData.length > 0) {
                        if (typeof storePlaylistDatabaseInAllCaches === 'function') {
                            storePlaylistDatabaseInAllCaches(folderName, rawData);
                        }
                        if (isMobile && typeof window !== 'undefined' && typeof window.evaluateMobileGoogleSansFont === 'function') {
                            const totalMs = Math.max(1, ((typeof performance !== 'undefined') ? performance.now() : Date.now()) - tFetchStart);
                            window.evaluateMobileGoogleSansFont(wireBytesHint >= 8192 ? { bytes: wireBytesHint, durationMs: totalMs } : null);
                        }
                        const isStillSelected = !playlistSelect || playlistSelect.value === folderName;
                        if (isMobile && !isStillSelected) {
                            allDatabases[folderName] = normalizePlaylistData(rawData, folderName);
                            return;
                        }
                        applyNormalizedDataInChunks(rawData, folderName, hasRendered);
                        hasRendered = true;

                        if (!globalActivePlaylist || queueIndex === -1) {
                            generateQueue(true, folderName);
                        } else if (globalActivePlaylist === folderName) {
                            generateQueue(false, folderName);
                        }
                    }
                })
                .catch(async err => {
                    const cachedFallback = await cachePromise;
                    if (!hasRendered) {
                        const fallbackData = cachedFallback || (typeof getCachedPlaylistDatabase === 'function' ? await getCachedPlaylistDatabase(folderName) : null);
                        if (fallbackData && !hasRendered) {
                            applyNormalizedDataInChunks(fallbackData, folderName, false);
                            hasRendered = true;
                            if (!globalActivePlaylist || queueIndex === -1) {
                                generateQueue(true, folderName);
                            } else if (globalActivePlaylist === folderName) {
                                generateQueue(false, folderName);
                            }
                        } else if (!hasRendered) {
                            console.error("Failed to load playlist:", err);
                            showOfflinePlaylistEmptyState(folderName);
                        }
                    }
                });
        } else {
            cachePromise.then(cachedFallback => {
                if (!hasRendered && !cachedFallback) {
                    showOfflinePlaylistEmptyState(folderName);
                }
            });
        }

        // 5. Deferred Service Worker Registration (dedicates 100% network & CPU to LCP paint)
        if (!window._swRegistered && 'serviceWorker' in navigator) {
            window._swRegistered = true;
            const registerSW = () => {
                const isBareDev = (window.location.pathname === '/dev');
                const swUrl = isBareDev ? '/dev/sw.js' : 'sw.js';
                const swOpts = isBareDev ? { updateViaCache: 'none', scope: '/dev/' } : { updateViaCache: 'none' };
                navigator.serviceWorker.register(swUrl, swOpts).catch((error) => {
                    console.error('ServiceWorker registration failed: ', error);
                });
            };
            if ('requestIdleCallback' in window) {
                requestIdleCallback(registerSW, { timeout: 5000 });
            } else {
                setTimeout(registerSW, 1000);
            }
        }
    }

    function resolveCanonicalShuffleId(track, pl, idx) {
        if (typeof window.getCanonicalTrackId === 'function') {
            return window.getCanonicalTrackId(track, pl, idx);
        }
        if (track && track.id) return String(track.id).trim();
        return `${pl || ''}:${idx}`;
    }

    function buildMode2CandidatePool(data, pl, includeOriginalIndex = -1, requireCachedOverride = false) {
        let candidateIndices = [];
        const downloadedOnly = (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly());
        if (downloadedOnly || requireCachedOverride) {
            const downloadedIndices = [];
            for (let i = 0; i < data.length; i++) {
                if (typeof isTrackAudioCached === 'function' && isTrackAudioCached(data[i])) {
                    downloadedIndices.push(i);
                }
            }
            if (downloadedIndices.length > 0 || requireCachedOverride) {
                candidateIndices = downloadedIndices;
            } else {
                candidateIndices = Array.from({length: data.length}, (_, i) => i);
            }
        } else {
            candidateIndices = Array.from({length: data.length}, (_, i) => i);
        }

        const nonDead = candidateIndices.filter(idx => data[idx] && !data[idx].is_dead);
        const filteredPool = nonDead.length > 0 ? nonDead : candidateIndices;

        const uniqueById = new Map();
        for (let k = 0; k < filteredPool.length; k++) {
            const idx = filteredPool[k];
            const id = resolveCanonicalShuffleId(data[idx], pl, idx);
            const prev = uniqueById.get(id);
            if (
                prev === undefined
                || idx === includeOriginalIndex
                || (
                    prev !== includeOriginalIndex
                    && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(data[prev]))
                    && (typeof isTrackAudioCached === 'function' && isTrackAudioCached(data[idx]))
                )
            ) {
                uniqueById.set(id, idx);
            }
        }
        return uniqueById;
    }

    function orderFreshShuffleCandidates(idxList, data, pl, applyCooldown = true) {
        if (typeof window.orderCandidatesWithRecentCooldown === 'function') {
            return window.orderCandidatesWithRecentCooldown(
                idxList,
                idx => resolveCanonicalShuffleId(data[idx], pl, idx),
                applyCooldown
            );
        }
        const out = idxList.slice();
        const randomBuffer = new Uint32Array(1);
        for (let i = out.length - 1; i > 0; i--) {
            window.crypto.getRandomValues(randomBuffer);
            const j = randomBuffer[0] % (i + 1);
            [out[i], out[j]] = [out[j], out[i]];
        }
        return out;
    }

    let lastGeneratedShuffleMode = null;

    function generateQueue(resetPlayback = false, targetPlaylist = null, forceResetIfExhausted = false, requireCachedOverride = false) {
        const pl = targetPlaylist || globalActivePlaylist || playlistSelect.value;
        const data = allDatabases[pl] || currentPlaylistData;
        if (!data || data.length === 0) return;

        let indices = Array.from({length: data.length}, (_, i) => i);
        
        if (shuffleMode === 2) {
            if (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly()) {
                const downloadedIndices = [];
                for (let i = 0; i < data.length; i++) {
                    if (typeof isTrackAudioCached === 'function' && isTrackAudioCached(data[i])) {
                        downloadedIndices.push(i);
                    }
                }
                if (downloadedIndices.length > 0) {
                    indices = downloadedIndices;
                }
            }

            let currentOriginalIndex = -1;
            if (!resetPlayback && (queueIndex !== -1 || globalActiveOriginalIndex >= 0)) {
                if (playQueue && queueIndex >= 0 && queueIndex < playQueue.length) {
                    const item = playQueue[queueIndex];
                    currentOriginalIndex = (typeof item === 'object' && item !== null) ? item.index : item;
                } else if (globalActiveOriginalIndex >= 0) {
                    currentOriginalIndex = globalActiveOriginalIndex;
                }
                if (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackId && Array.isArray(data)) {
                    const matchedIdx = data.findIndex(t => t.id === window._stagedLastPlayedTrack.trackId);
                    if (matchedIdx !== -1) {
                        currentOriginalIndex = matchedIdx;
                    }
                }
            }
            if (!resetPlayback && (typeof currentOriginalIndex !== 'number' || currentOriginalIndex < 0 || currentOriginalIndex >= data.length)) {
                currentOriginalIndex = (globalActivePlaylist === pl && globalActiveOriginalIndex >= 0 && globalActiveOriginalIndex < data.length)
                    ? globalActiveOriginalIndex
                    : -1;
            }

            const uniqueById = buildMode2CandidatePool(data, pl, currentOriginalIndex, requireCachedOverride);
            const currentId = (!resetPlayback && currentOriginalIndex >= 0 && data[currentOriginalIndex])
                ? resolveCanonicalShuffleId(data[currentOriginalIndex], pl, currentOriginalIndex)
                : null;
            const scopeKey = (typeof window.getShuffleScopeKey === 'function')
                ? window.getShuffleScopeKey(2, pl)
                : ('pl:' + pl);
            let playedSet = (typeof window.getShuffleScopePlayedSet === 'function')
                ? window.getShuffleScopePlayedSet(scopeKey)
                : new Set();

            const eligibleUnplayedIds = new Set();
            for (const [id] of uniqueById.entries()) {
                if (id !== currentId && !playedSet.has(id)) {
                    eligibleUnplayedIds.add(id);
                }
            }

            const isSameShuffleModeRebuild = (lastGeneratedShuffleMode === 2);

            // Idempotency guard: avoid re-shuffling active deck on revalidation or redundant chunk updates
            if (isSameShuffleModeRebuild && !resetPlayback && !forceResetIfExhausted && currentOriginalIndex >= 0 && Array.isArray(playQueue) && playQueue.length > 0 && queueIndex >= 0 && queueIndex < playQueue.length && queueBasePlaylist === pl) {
                const qActive = playQueue[queueIndex];
                const qActiveIdx = (typeof qActive === 'object' && qActive !== null) ? qActive.index : qActive;
                if (qActiveIdx === currentOriginalIndex) {
                    const tailIds = new Set();
                    let tailClean = true;
                    for (let k = queueIndex + 1; k < playQueue.length; k++) {
                        const qItem = playQueue[k];
                        const isObjItem = (typeof qItem === 'object' && qItem !== null);
                        const itemPl = isObjItem ? qItem.playlist : pl;
                        const itemIdx = isObjItem ? qItem.index : qItem;
                        const itemDb = isObjItem ? allDatabases[itemPl] : data;
                        if (typeof itemIdx !== 'number' || itemIdx < 0 || !itemDb || itemIdx >= itemDb.length || !itemDb[itemIdx]) {
                            tailClean = false;
                            break;
                        }
                        const qId = resolveCanonicalShuffleId(itemDb[itemIdx], itemPl, itemIdx);
                        if (k <= playQueueFrontier) {
                            if (eligibleUnplayedIds.has(qId) && !tailIds.has(qId)) {
                                tailIds.add(qId);
                            }
                            continue;
                        }
                        const qKey = `${itemPl}:${itemIdx}`;
                        const isManualEnqueue = (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(qKey));
                        if (isManualEnqueue) continue;
                        if (isObjItem && itemPl !== pl) {
                            tailClean = false;
                            break;
                        }
                        if (!eligibleUnplayedIds.has(qId) || tailIds.has(qId)) {
                            tailClean = false;
                            break;
                        }
                        tailIds.add(qId);
                    }
                    if (tailClean && tailIds.size === eligibleUnplayedIds.size) {
                        return;
                    }
                }
            }

            const forwardHistory = [];
            const forwardIds = new Set();
            const enqueuedTail = [];
            const existingTail = [];
            const usedIds = new Set(playedSet);
            if (currentId) usedIds.add(currentId);

            if (!resetPlayback && !forceResetIfExhausted && Array.isArray(playQueue) && queueIndex >= 0 && queueIndex < playQueue.length && queueBasePlaylist === pl) {
                let k = queueIndex + 1;
                if (isSameShuffleModeRebuild) {
                    playQueueFrontier = Math.max(playQueueFrontier, queueIndex);
                    while (k <= playQueueFrontier && k < playQueue.length) {
                        const qItem = playQueue[k];
                        const isObjItem = (typeof qItem === 'object' && qItem !== null);
                        const itemPl = isObjItem ? qItem.playlist : pl;
                        const itemIdx = isObjItem ? qItem.index : qItem;
                        const itemDb = isObjItem ? allDatabases[itemPl] : data;
                        if (typeof itemIdx === 'number' && itemIdx >= 0 && itemDb && itemIdx < itemDb.length && itemDb[itemIdx]) {
                            const qId = resolveCanonicalShuffleId(itemDb[itemIdx], itemPl, itemIdx);
                            if (qId !== currentId && !forwardIds.has(qId)) {
                                forwardHistory.push(qItem);
                                forwardIds.add(qId);
                                usedIds.add(qId);
                            }
                        }
                        k++;
                    }
                } else {
                    playQueueFrontier = -1;
                }
                while (k < playQueue.length) {
                    const qItem = playQueue[k];
                    const isObjItem = (typeof qItem === 'object' && qItem !== null);
                    const itemPl = isObjItem ? qItem.playlist : pl;
                    const itemIdx = isObjItem ? qItem.index : qItem;
                    const itemDb = isObjItem ? allDatabases[itemPl] : data;
                    if (typeof itemIdx !== 'number' || itemIdx < 0 || !itemDb || itemIdx >= itemDb.length || !itemDb[itemIdx]) break;
                    const qKey = `${itemPl}:${itemIdx}`;
                    if (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(qKey)) {
                        const qId = resolveCanonicalShuffleId(itemDb[itemIdx], itemPl, itemIdx);
                        if (!usedIds.has(qId)) {
                            enqueuedTail.push(qItem);
                            usedIds.add(qId);
                        }
                        k++;
                    } else {
                        break;
                    }
                }
                if (isSameShuffleModeRebuild) {
                    for (; k < playQueue.length; k++) {
                        const qItem = playQueue[k];
                        if (typeof qItem !== 'number' || qItem < 0 || qItem >= data.length || !data[qItem]) continue;
                        const qId = resolveCanonicalShuffleId(data[qItem], pl, qItem);
                        if (eligibleUnplayedIds.has(qId) && !usedIds.has(qId)) {
                            existingTail.push(uniqueById.get(qId));
                            usedIds.add(qId);
                        }
                    }
                }
            } else {
                playQueueFrontier = -1;
            }

            const newlyAdded = [];
            for (const [id, idx] of uniqueById.entries()) {
                if (eligibleUnplayedIds.has(id) && !usedIds.has(id)) {
                    newlyAdded.push(idx);
                    usedIds.add(id);
                }
            }

            let unplayedTail = [];
            if (existingTail.length === 0) {
                const savedDeckIds = (typeof window.getShuffleScopeSavedDeck === 'function')
                    ? window.getShuffleScopeSavedDeck(scopeKey)
                    : [];
                if (savedDeckIds.length > 0 && newlyAdded.length > 0) {
                    const newlyById = new Map();
                    for (let i = 0; i < newlyAdded.length; i++) {
                        newlyById.set(resolveCanonicalShuffleId(data[newlyAdded[i]], pl, newlyAdded[i]), newlyAdded[i]);
                    }
                    for (let i = 0; i < savedDeckIds.length; i++) {
                        const hit = newlyById.get(savedDeckIds[i]);
                        if (hit !== undefined) {
                            unplayedTail.push(hit);
                            newlyById.delete(savedDeckIds[i]);
                        }
                    }
                    const extras = orderFreshShuffleCandidates(Array.from(newlyById.values()), data, pl, true);
                    unplayedTail.push(...extras);
                } else if (newlyAdded.length > 0) {
                    unplayedTail = orderFreshShuffleCandidates(newlyAdded, data, pl, true);
                }
            } else if (newlyAdded.length > 0) {
                const shuffledNew = orderFreshShuffleCandidates(newlyAdded, data, pl, false);
                unplayedTail = existingTail.concat(shuffledNew);
            } else {
                unplayedTail = existingTail;
            }

            const isChunkPending = (window._chunkNormalizationInProgress === pl);
            if ((forceResetIfExhausted || !isChunkPending) && forwardHistory.length === 0 && unplayedTail.length === 0 && enqueuedTail.length === 0 && uniqueById.size > 0) {
                const guardId = (uniqueById.size > 1) ? currentId : null;
                const downloadedOnlyMode = (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly());
                const subsetReset = (requireCachedOverride && !downloadedOnlyMode) ? new Set(uniqueById.keys()) : null;
                if (typeof window.resetShuffleScopeCycle === 'function') {
                    window.resetShuffleScopeCycle(scopeKey, guardId, subsetReset);
                }
                const freshPool = [];
                for (const [id, idx] of uniqueById.entries()) {
                    if (!guardId || id !== guardId) {
                        freshPool.push(idx);
                    }
                }
                unplayedTail = orderFreshShuffleCandidates(freshPool, data, pl, true);
            }

            indices = forwardHistory.concat(enqueuedTail, unplayedTail);
            if (!resetPlayback && typeof currentOriginalIndex === 'number' && currentOriginalIndex >= 0) {
                indices.unshift(currentOriginalIndex);
                queueIndex = 0;
                playQueueFrontier = forwardHistory.length;
            } else if (!resetPlayback) {
                queueIndex = indices.length > 0 ? 0 : -1;
                playQueueFrontier = forwardHistory.length > 0 ? forwardHistory.length - 1 : -1;
            } else {
                playQueueFrontier = -1;
            }
            queueBasePlaylist = pl;
            if (typeof window.setShuffleScopeSavedDeck === 'function') {
                const tailSlice = resetPlayback ? indices : indices.slice(Math.max(0, queueIndex + 1));
                const savedIds = [];
                for (let s = 0; s < tailSlice.length; s++) {
                    const item = tailSlice[s];
                    if (typeof item === 'number' && data[item]) {
                        savedIds.push(resolveCanonicalShuffleId(data[item], pl, item));
                    }
                }
                window.setShuffleScopeSavedDeck(scopeKey, savedIds);
            }
        } else if (!resetPlayback && (queueIndex !== -1 || globalActiveOriginalIndex >= 0)) {
            playQueueFrontier = -1;
            const preservedEnqueued = [];
            if (Array.isArray(playQueue) && queueIndex >= 0 && queueIndex < playQueue.length && window.enqueuedTrackKeys && window.enqueuedTrackKeys.size > 0) {
                for (let k = queueIndex + 1; k < playQueue.length; k++) {
                    const qItem = playQueue[k];
                    const isObjItem = (typeof qItem === 'object' && qItem !== null);
                    const itemPl = isObjItem ? qItem.playlist : (queueBasePlaylist || pl);
                    const itemIdx = isObjItem ? qItem.index : qItem;
                    const qKey = `${itemPl}:${itemIdx}`;
                    if (window.enqueuedTrackKeys.has(qKey)) {
                        preservedEnqueued.push((itemPl === pl && typeof itemIdx === 'number') ? itemIdx : { playlist: itemPl, index: itemIdx });
                    }
                }
            }
            let currentOriginalIndex = (globalActivePlaylist === pl && globalActiveOriginalIndex >= 0 && globalActiveOriginalIndex < indices.length)
                ? globalActiveOriginalIndex
                : -1;
            if (currentOriginalIndex < 0 && playQueue && queueIndex >= 0 && queueIndex < playQueue.length) {
                const item = playQueue[queueIndex];
                currentOriginalIndex = (typeof item === 'object' && item !== null) ? item.index : item;
            }
            if (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackId && Array.isArray(data)) {
                const matchedIdx = data.findIndex(t => t.id === window._stagedLastPlayedTrack.trackId);
                if (matchedIdx !== -1) {
                    currentOriginalIndex = matchedIdx;
                }
            }

            if (typeof currentOriginalIndex === 'number' && currentOriginalIndex >= 0 && currentOriginalIndex < indices.length) {
                queueIndex = currentOriginalIndex;
            } else {
                queueIndex = 0;
            }
            if (preservedEnqueued.length > 0 && indices.length > 0) {
                for (let eIdx = preservedEnqueued.length - 1; eIdx >= 0; eIdx--) {
                    const eq = preservedEnqueued[eIdx];
                    if (typeof eq === 'number') {
                        const existingPos = indices.indexOf(eq);
                        if (existingPos !== -1 && existingPos !== queueIndex) {
                            indices.splice(existingPos, 1);
                            if (existingPos < queueIndex) queueIndex--;
                        }
                    }
                    indices.splice(Math.min(indices.length, queueIndex + 1), 0, eq);
                }
            }
            queueBasePlaylist = pl;
        } else {
            playQueueFrontier = -1;
            queueBasePlaylist = pl;
        }
        
        lastGeneratedShuffleMode = shuffleMode;
        playQueue = indices;
        if (resetPlayback) {
            queueIndex = -1;
            playQueueFrontier = -1;
            if (window.enqueuedTrackKeys) window.enqueuedTrackKeys.clear();
        }
    }

    // Helper for cross-playlist shuffle: switch playlist context and play a specific track
    // Helper for cross-playlist shuffle and history navigation: switch playlist context and play a specific track
    function playFromPlaylist(playlist, trackIndex, isHistoryNav = false) {
        if (searchDebounceTimer) {
            clearTimeout(searchDebounceTimer);
            searchDebounceTimer = null;
        }
        lastUserScrollTime = 0;
        isScrollingFast = false;
        if (playlist !== playlistSelect.value) {
            playlistSelect.value = playlist;
            if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = playlist;
            currentPlaylistData = allDatabases[playlist];
            const sInput = (typeof searchInput !== 'undefined' && searchInput) ? searchInput : document.getElementById('search-input');
            if (sInput) {
                sInput.value = '';
                if (typeof sInput.blur === 'function') sInput.blur();
            }
            filteredIndices = currentPlaylistData ? currentPlaylistData.map((_, i) => ({ playlist: playlist, index: i })) : [];
            trackList.style.height = `${filteredIndices.length * ITEM_HEIGHT}px`;
            poolInitialized = false;
            globalActivePlaylist = playlist;
            globalActiveOriginalIndex = trackIndex;
            queueBasePlaylist = playlist;
            if (shuffleMode === 2) {
                playQueueFrontier = -1;
                generateQueue(false, playlist);
            } else {
                playQueueFrontier = -1;
                playQueue = currentPlaylistData ? Array.from({length: currentPlaylistData.length}, (_, i) => i) : [];
            }
            if (shuffleMode !== 1 && window.enqueuedTrackKeys) window.enqueuedTrackKeys.clear();
        }
        globalActivePlaylist = playlist;
        globalActiveOriginalIndex = trackIndex;
        queueBasePlaylist = playlist;
        if (shuffleMode === 2 && Array.isArray(playQueue) && playQueue.length > 0) {
            const foundIdx = playQueue.findIndex(item => {
                if (typeof item === 'object' && item !== null) {
                    return item.playlist === playlist && item.index === trackIndex;
                }
                return item === trackIndex;
            });
            if (foundIdx !== -1) {
                queueIndex = foundIdx;
            } else {
                const safeAnchor = Math.max(0, Math.min(queueIndex, playQueue.length));
                const insertPos = (isHistoryNav && window.lastPlaybackDirection === -1)
                    ? safeAnchor
                    : Math.min(playQueue.length, Math.max(0, queueIndex + 1));
                const entryToInsert = (typeof playQueue[0] === 'object' && playQueue[0] !== null)
                    ? { playlist, index: trackIndex }
                    : trackIndex;
                playQueue.splice(insertPos, 0, entryToInsert);
                if (insertPos <= playQueueFrontier) playQueueFrontier++;
                queueIndex = insertPos;
            }
            if (!(isHistoryNav && window.lastPlaybackDirection === -1)) {
                playQueueFrontier = Math.max(playQueueFrontier, queueIndex);
            }
        } else {
            const plData = allDatabases[playlist] || currentPlaylistData;
            if (plData && (!Array.isArray(playQueue) || playQueue.length !== plData.length || playQueue[trackIndex] !== trackIndex)) {
                playQueue = Array.from({length: plData.length}, (_, i) => i);
            }
            playQueueFrontier = -1;
            queueIndex = trackIndex;
        }
        executePlayback(false, isHistoryNav, true);
    }

    window.playTrackSelection = playTrackSelection;

    window.queuePlayNext = function(playlist, originalIndex) {
        const prevNextTrack = getNextQueuedTrackForPreload();
        const hadActivePreloads = (typeof preloadedFetches !== 'undefined' && preloadedFetches.size > 0);
        const key = `${playlist}:${originalIndex}`;
        if (shuffleMode === 1) {
            // Cross-playlist shuffle mode
            const existingIdx = crossShuffleHistory.findIndex(t => t.playlist === playlist && t.index === originalIndex);
            const isEnqueued = (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(key)) || (existingIdx !== -1 && existingIdx === crossShufflePos + 1);
            if (isEnqueued && existingIdx !== -1) {
                crossShuffleHistory.splice(existingIdx, 1);
                if (existingIdx <= crossShufflePos) crossShufflePos--;
                if (existingIdx <= crossShuffleFrontier) crossShuffleFrontier--;
                if (window.enqueuedTrackKeys) window.enqueuedTrackKeys.delete(key);
                reconcileNextTrackPreload(prevNextTrack, hadActivePreloads);
                return { unqueued: true };
            }
            if (existingIdx !== -1) {
                crossShuffleHistory.splice(existingIdx, 1);
                if (existingIdx <= crossShufflePos) crossShufflePos--;
                if (existingIdx <= crossShuffleFrontier) crossShuffleFrontier--;
            }
            let insertPos = crossShufflePos + 1;
            while (insertPos < crossShuffleHistory.length) {
                const qItem = crossShuffleHistory[insertPos];
                const qKey = qItem ? `${qItem.playlist}:${qItem.index}` : '';
                if (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(qKey)) {
                    insertPos++;
                } else {
                    break;
                }
            }
            crossShuffleHistory.splice(insertPos, 0, { playlist, index: originalIndex });
            if (insertPos <= crossShuffleFrontier) crossShuffleFrontier++;
            if (window.enqueuedTrackKeys) window.enqueuedTrackKeys.add(key);
            reconcileNextTrackPreload(prevNextTrack, hadActivePreloads);
            return { unqueued: false };
        } else {
            // Single playlist mode
            const curPl = queueBasePlaylist || globalActivePlaylist || (playlistSelect ? playlistSelect.value : '');
            const isMatch = (item) => {
                if (typeof item === 'number') {
                    return item === originalIndex && playlist === curPl;
                } else if (item && typeof item === 'object') {
                    return item.playlist === playlist && item.index === originalIndex;
                }
                return false;
            };

            const existingIdx = playQueue.findIndex(isMatch);
            const insertPos = queueIndex >= 0 ? queueIndex + 1 : 0;
            const isEnqueued = (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(key)) || (existingIdx !== -1 && existingIdx === insertPos);
            if (isEnqueued && existingIdx !== -1) {
                playQueue.splice(existingIdx, 1);
                if (existingIdx <= queueIndex) {
                    queueIndex--;
                }
                if (existingIdx <= playQueueFrontier) {
                    playQueueFrontier--;
                }
                if (window.enqueuedTrackKeys) window.enqueuedTrackKeys.delete(key);
                reconcileNextTrackPreload(prevNextTrack, hadActivePreloads);
                return { unqueued: true };
            }

            if (existingIdx !== -1) {
                playQueue.splice(existingIdx, 1);
                if (existingIdx <= queueIndex) {
                    queueIndex--;
                }
                if (existingIdx <= playQueueFrontier) {
                    playQueueFrontier--;
                }
            }
            let targetPos = queueIndex >= 0 ? queueIndex + 1 : 0;
            while (targetPos < playQueue.length) {
                const qItem = playQueue[targetPos];
                const qPl = (qItem && typeof qItem === 'object') ? qItem.playlist : curPl;
                const qIdx = (qItem && typeof qItem === 'object') ? qItem.index : qItem;
                const qKey = `${qPl}:${qIdx}`;
                if (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(qKey)) {
                    targetPos++;
                } else {
                    break;
                }
            }
            const itemToQueue = (playlist === curPl) ? originalIndex : { playlist, index: originalIndex };
            playQueue.splice(targetPos, 0, itemToQueue);
            if (targetPos <= playQueueFrontier) {
                playQueueFrontier++;
            }
            if (window.enqueuedTrackKeys) window.enqueuedTrackKeys.add(key);
            reconcileNextTrackPreload(prevNextTrack, hadActivePreloads);
            return { unqueued: false };
        }
    };

    async function playTrackSelection(targetPlaylist, targetOriginalIndex, shouldScroll = false) {
        if (window.playbackMode === 'mode2' && typeof isMobileDevice !== 'undefined' && isMobileDevice) {
            if (typeof initLiveAudioAnchor === 'function') {
                initLiveAudioAnchor();
            }
            if (typeof primeFocusProbe === 'function') {
                primeFocusProbe();
            }
            const _anchor = document.getElementById("live-stream-anchor");
            if ((!_anchor || _anchor.paused) && typeof startLiveAudioAnchor === 'function') {
                startLiveAudioAnchor();
            }
        }
        if (searchDebounceTimer) {
            clearTimeout(searchDebounceTimer);
            searchDebounceTimer = null;
        }

        lastUserScrollTime = 0;
        isScrollingFast = false;
        const sInputPre = (typeof searchInput !== 'undefined' && searchInput) ? searchInput : document.getElementById('search-input');
        const wasSearchActive = !!(sInputPre && sInputPre.value.trim() !== "");
        const prevPlaylistView = playlistSelect ? playlistSelect.value : null;
        if (wasSearchActive || (prevPlaylistView && prevPlaylistView !== targetPlaylist)) {
            shouldScroll = true;
        }
        const prevQueueBasePlaylist = queueBasePlaylist;
        globalActivePlaylist = targetPlaylist;
        globalActiveOriginalIndex = targetOriginalIndex;
        queueBasePlaylist = targetPlaylist;

        if (!allDatabases[targetPlaylist]) {
            if (typeof getCachedPlaylistDatabase === 'function') {
                const cachedDb = await getCachedPlaylistDatabase(targetPlaylist).catch(() => null);
                if (Array.isArray(cachedDb) && cachedDb.length > 0 && typeof normalizePlaylistData === 'function') {
                    allDatabases[targetPlaylist] = normalizePlaylistData(cachedDb, targetPlaylist);
                }
            }
            if (typeof loadPlaylist === 'function') {
                await loadPlaylist(targetPlaylist);
            }
        }

        currentPlaylistData = allDatabases[targetPlaylist] || currentPlaylistData;

        // Auto-switch playlist dropdown and active dataset to the target playlist
        if (playlistSelect.value !== targetPlaylist) {
            playlistSelect.value = targetPlaylist;
            if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = targetPlaylist;
        }

        // If in cross-shuffle mode (mode 1), manage history deck
        if (shuffleMode === 1) {
            const clickedDb = allDatabases[targetPlaylist] || currentPlaylistData;
            const clickedTr = clickedDb && clickedDb[targetOriginalIndex];
            const clickedId = clickedTr ? resolveCanonicalShuffleId(clickedTr, targetPlaylist, targetOriginalIndex) : null;
            const existingIdx = crossShuffleHistory.findIndex(t => t.playlist === targetPlaylist && t.index === targetOriginalIndex);
            if (existingIdx !== -1) {
                crossShuffleHistory.splice(existingIdx, 1);
                if (existingIdx <= crossShufflePos) crossShufflePos--;
                if (existingIdx <= crossShuffleFrontier) crossShuffleFrontier--;
            }
            crossShuffleHistory.splice(crossShufflePos + 1, 0, { playlist: targetPlaylist, index: targetOriginalIndex });
            crossShufflePos++;
            if (crossShuffleFrontier >= crossShufflePos - 1) {
                crossShuffleFrontier++;
            } else {
                crossShuffleFrontier = crossShufflePos;
            }
            if (clickedId) {
                for (let k = crossShuffleHistory.length - 1; k > crossShufflePos; k--) {
                    const entry = crossShuffleHistory[k];
                    const eDb = entry && allDatabases[entry.playlist];
                    const eTr = eDb && eDb[entry.index];
                    const eId = eTr ? resolveCanonicalShuffleId(eTr, entry.playlist, entry.index) : null;
                    if (eId && eId === clickedId) {
                        crossShuffleHistory.splice(k, 1);
                        if (k <= crossShuffleFrontier) crossShuffleFrontier--;
                    }
                }
            }
            if (typeof window.recordShuffleTrackPlayed === 'function' && clickedTr) {
                window.recordShuffleTrackPlayed(clickedTr, targetPlaylist, 1, true);
            }
            if (typeof window.setShuffleScopeSavedDeck === 'function' && !window._crossShuffleNeedsFullMix) {
                const remIds = [];
                for (let k = crossShufflePos + 1; k < crossShuffleHistory.length; k++) {
                    const e = crossShuffleHistory[k];
                    const eTr = e && allDatabases[e.playlist] && allDatabases[e.playlist][e.index];
                    if (eTr) remIds.push(resolveCanonicalShuffleId(eTr, e.playlist, e.index));
                }
                window.setShuffleScopeSavedDeck('cross', remIds);
            }
        }

        selectedSearchIndex = -1;
        window.userInitiatedTrackSelection = true;
        window.consecutiveTrackErrors = 0;
        window.consecutiveDeadTrackSkips = 0;
        // If we are playing from a search, clear search input and reset list view
        if (searchInput.value.trim() !== "") {
            searchInput.value = "";
        }
        if (sInputPre && document.activeElement === sInputPre && typeof sInputPre.blur === 'function') {
            sInputPre.blur();
        }
        
        if (currentPlaylistData) {
            filteredIndices = currentPlaylistData.map((_, i) => ({ playlist: targetPlaylist, index: i }));
            trackList.style.height = `${filteredIndices.length * ITEM_HEIGHT}px`;
            trackList.style.display = 'block';
            playlistMessage.style.display = 'none';
            lastStartIndex = -1;
            renderVirtualTracks();
        }

        const totalTracks = currentPlaylistData ? currentPlaylistData.length : 0;

        if (shuffleMode === 2 && totalTracks > 0) {
            const targetTr = currentPlaylistData[targetOriginalIndex];
            const targetId = resolveCanonicalShuffleId(targetTr, targetPlaylist, targetOriginalIndex);
            const scopeKey = (typeof window.getShuffleScopeKey === 'function')
                ? window.getShuffleScopeKey(2, targetPlaylist)
                : ('pl:' + targetPlaylist);
            if (typeof window.recordShuffleTrackPlayed === 'function' && targetTr) {
                window.recordShuffleTrackPlayed(targetTr, targetPlaylist, 2, true);
            }

            let pool = Array.from({length: totalTracks}, (_, i) => i);
            if (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly()) {
                const downloadedIndices = [];
                for (let i = 0; i < totalTracks; i++) {
                    if (i === targetOriginalIndex || (typeof isTrackAudioCached === 'function' && isTrackAudioCached(currentPlaylistData[i]))) {
                        downloadedIndices.push(i);
                    }
                }
                if (downloadedIndices.length > 0) {
                    pool = downloadedIndices;
                }
            }

            const nonDeadPool = pool.filter(i => currentPlaylistData[i] && !currentPlaylistData[i].is_dead);
            const filteredPool = nonDeadPool.length > 0 ? nonDeadPool : pool;
            const uniqueById = new Map();
            for (let k = 0; k < filteredPool.length; k++) {
                const idx = filteredPool[k];
                const id = resolveCanonicalShuffleId(currentPlaylistData[idx], targetPlaylist, idx);
                const prev = uniqueById.get(id);
                if (
                    prev === undefined
                    || idx === targetOriginalIndex
                    || (
                        prev !== targetOriginalIndex
                        && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(currentPlaylistData[prev]))
                        && (typeof isTrackAudioCached === 'function' && isTrackAudioCached(currentPlaylistData[idx]))
                    )
                ) {
                    uniqueById.set(id, idx);
                }
            }

            const playedSet = (typeof window.getShuffleScopePlayedSet === 'function')
                ? window.getShuffleScopePlayedSet(scopeKey)
                : new Set();
            const usedIds = new Set(playedSet);
            usedIds.add(targetId);

            const preservedPrefix = [];
            const prefixIds = new Set();
            const rest = [];
            const restIds = new Set();
            let lastFrontierInRest = -1;
            const resolveEntryForSelection = (item) => {
                if (typeof item === 'object' && item !== null) {
                    const pl = item.playlist;
                    const idx = item.index;
                    const db = allDatabases[pl];
                    const tr = (typeof idx === 'number' && idx >= 0 && db) ? db[idx] : null;
                    return { pl, idx, tr, isObj: true };
                }
                if (typeof item === 'number' && item >= 0 && item < totalTracks && currentPlaylistData[item]) {
                    return { pl: targetPlaylist, idx: item, tr: currentPlaylistData[item], isObj: false };
                }
                return { pl: null, idx: -1, tr: null, isObj: false };
            };
            if (prevQueueBasePlaylist === targetPlaylist && Array.isArray(playQueue) && queueIndex >= 0 && queueIndex < playQueue.length) {
                for (let k = 0; k <= queueIndex; k++) {
                    const pItem = playQueue[k];
                    const { pl: pPl, idx: pIdx, tr: pTr } = resolveEntryForSelection(pItem);
                    if (pTr) {
                        const pId = resolveCanonicalShuffleId(pTr, pPl, pIdx);
                        if (pId !== targetId && !prefixIds.has(pId)) {
                            preservedPrefix.push(pItem);
                            prefixIds.add(pId);
                            usedIds.add(pId);
                        }
                    }
                }
                for (let k = queueIndex + 1; k < playQueue.length; k++) {
                    const qItem = playQueue[k];
                    const { pl: qPl, idx: qIdx, tr: qTr, isObj } = resolveEntryForSelection(qItem);
                    if (qTr) {
                        const qId = resolveCanonicalShuffleId(qTr, qPl, qIdx);
                        const isEnq = window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(`${qPl}:${qIdx}`);
                        const wasInFrontier = (k <= playQueueFrontier);
                        if ((isEnq || wasInFrontier || (!isObj && !usedIds.has(qId) && uniqueById.has(qId))) && qId !== targetId && !prefixIds.has(qId) && !restIds.has(qId)) {
                            rest.push((isEnq || wasInFrontier || isObj) ? qItem : uniqueById.get(qId));
                            restIds.add(qId);
                            usedIds.add(qId);
                            if (wasInFrontier) {
                                lastFrontierInRest = rest.length - 1;
                            }
                        }
                    }
                }
            } else {
                const savedDeckIds = (typeof window.getShuffleScopeSavedDeck === 'function')
                    ? window.getShuffleScopeSavedDeck(scopeKey)
                    : [];
                for (let i = 0; i < savedDeckIds.length; i++) {
                    const id = savedDeckIds[i];
                    if (!usedIds.has(id) && uniqueById.has(id)) {
                        rest.push(uniqueById.get(id));
                        restIds.add(id);
                        usedIds.add(id);
                    }
                }
            }

            const missingUnplayed = [];
            for (const [id, idx] of uniqueById.entries()) {
                if (!usedIds.has(id)) {
                    missingUnplayed.push(idx);
                    usedIds.add(id);
                }
            }
            if (missingUnplayed.length > 0) {
                const shuffledExtras = orderFreshShuffleCandidates(missingUnplayed, currentPlaylistData, targetPlaylist, rest.length === 0);
                rest.push(...shuffledExtras);
            }

            const isChunkPending = (window._chunkNormalizationInProgress === targetPlaylist);
            if (!isChunkPending && rest.length === 0 && uniqueById.size > 1) {
                if (typeof window.resetShuffleScopeCycle === 'function') {
                    window.resetShuffleScopeCycle(scopeKey, targetId);
                }
                const freshPool = [];
                for (const [id, idx] of uniqueById.entries()) {
                    if (id !== targetId) {
                        freshPool.push(idx);
                    }
                }
                rest.push(...orderFreshShuffleCandidates(freshPool, currentPlaylistData, targetPlaylist, true));
            }

            playQueue = [...preservedPrefix, targetOriginalIndex, ...rest];
            queueIndex = preservedPrefix.length;
            playQueueFrontier = (lastFrontierInRest >= 0) ? (queueIndex + 1 + lastFrontierInRest) : queueIndex;
            queueBasePlaylist = targetPlaylist;
            if (typeof window.setShuffleScopeSavedDeck === 'function') {
                window.setShuffleScopeSavedDeck(
                    scopeKey,
                    rest.filter(i => typeof i === 'number' && currentPlaylistData[i]).map(i => resolveCanonicalShuffleId(currentPlaylistData[i], targetPlaylist, i))
                );
            }
        } else if (totalTracks > 0) {
            playQueue = Array.from({length: totalTracks}, (_, i) => i);
            queueIndex = targetOriginalIndex;
            playQueueFrontier = -1;
        }

        executePlayback(false, false, shouldScroll, null, shouldScroll);
    }
    window.lastPlaybackDirection = 1;

    let lastRapidSkipAt = 0;
    let pendingSkipCommitTimer = null;
    let pendingSkipCommitFn = null;
    let pendingNextPrevSkipIntent = false;
    const SKIP_BURST_WINDOW_MS = 280;
    const SKIP_COALESCE_DELAY_MS = 140;

    function flushPendingSkipCommit(overrideResumePosition = null) {
        if (pendingSkipCommitTimer) {
            clearTimeout(pendingSkipCommitTimer);
            pendingSkipCommitTimer = null;
        }
        const fn = pendingSkipCommitFn;
        pendingSkipCommitFn = null;
        if (typeof fn === 'function') {
            fn(overrideResumePosition);
            return true;
        }
        return false;
    }
    if (typeof window !== 'undefined') {
        window.flushPendingSkipCommit = flushPendingSkipCommit;
    }

    function markNextPrevSkipIntent() {
        pendingNextPrevSkipIntent = true;
    }

    function playNext() {
        window.lastPlaybackDirection = 1;
        markNextPrevSkipIntent();

        // Ensure outgoing active track is marked played before advancing
        let outgoingTrack = null;
        let outgoingPl = globalActivePlaylist || (playlistSelect ? playlistSelect.value : '');
        let outgoingId = null;
        if (outgoingPl && allDatabases[outgoingPl] && globalActiveOriginalIndex >= 0) {
            outgoingTrack = allDatabases[outgoingPl][globalActiveOriginalIndex];
        } else if (currentPlaylistData && globalActiveOriginalIndex >= 0) {
            outgoingTrack = currentPlaylistData[globalActiveOriginalIndex];
        }
        if (outgoingTrack) {
            outgoingId = resolveCanonicalShuffleId(outgoingTrack, outgoingPl, globalActiveOriginalIndex);
            if (typeof window.recordShuffleTrackPlayed === 'function' && (shuffleMode === 1 || shuffleMode === 2)) {
                window.recordShuffleTrackPlayed(outgoingTrack, outgoingPl, shuffleMode, true);
            }
        }

        // Cross-playlist shuffle (mode 1)
        if (shuffleMode === 1) {
            const downloadedOnly = (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly());
            const playedSet = (typeof window.getShuffleScopePlayedSet === 'function')
                ? window.getShuffleScopePlayedSet('cross')
                : new Set();

            const findNextCrossIdx = (startPos) => {
                for (let idx = startPos; idx < crossShuffleHistory.length; idx++) {
                    const item = crossShuffleHistory[idx];
                    if (!item || !item.playlist) continue;
                    const tr = allDatabases[item.playlist] && allDatabases[item.playlist][item.index];
                    if (!tr) continue;
                    if (tr.is_dead) continue;
                    if (downloadedOnly && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr))) continue;
                    if (idx <= crossShuffleFrontier) {
                        return idx;
                    }
                    const key = `${item.playlist}:${item.index}`;
                    const isEnqueued = (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(key));
                    if (isEnqueued) return idx;
                    const id = resolveCanonicalShuffleId(tr, item.playlist, item.index);
                    if (id !== outgoingId && !playedSet.has(id)) {
                        return idx;
                    }
                }
                return -1;
            };

            let nextPos = findNextCrossIdx(crossShufflePos + 1);
            if (nextPos === -1) {
                if (typeof window.rebuildCrossShuffleDeck === 'function') {
                    window.rebuildCrossShuffleDeck(true, downloadedOnly);
                }
                const freshPlayed = (typeof window.getShuffleScopePlayedSet === 'function')
                    ? window.getShuffleScopePlayedSet('cross')
                    : new Set();
                for (let idx = crossShufflePos + 1; idx < crossShuffleHistory.length; idx++) {
                    const item = crossShuffleHistory[idx];
                    const tr = item && allDatabases[item.playlist] && allDatabases[item.playlist][item.index];
                    if (!tr || tr.is_dead) continue;
                    if (downloadedOnly && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr))) continue;
                    const id = resolveCanonicalShuffleId(tr, item.playlist, item.index);
                    if (!freshPlayed.has(id) || crossShuffleHistory.length === 1) {
                        nextPos = idx;
                        break;
                    }
                }
            }

            if (nextPos === -1) {
                if (crossShuffleHistory.length === 1 && crossShuffleHistory[0]) {
                    const single = crossShuffleHistory[0];
                    const singleTr = allDatabases[single.playlist] && allDatabases[single.playlist][single.index];
                    if (singleTr) {
                        crossShufflePos = 0;
                        playFromPlaylist(single.playlist, single.index, true);
                    }
                }
                return;
            }

            crossShufflePos = nextPos;
            crossShuffleFrontier = Math.max(crossShuffleFrontier, crossShufflePos);
            if (typeof window.setShuffleScopeSavedDeck === 'function' && !window._crossShuffleNeedsFullMix) {
                const remIds = [];
                for (let k = crossShufflePos + 1; k < crossShuffleHistory.length; k++) {
                    const e = crossShuffleHistory[k];
                    const eTr = e && allDatabases[e.playlist] && allDatabases[e.playlist][e.index];
                    if (eTr) remIds.push(resolveCanonicalShuffleId(eTr, e.playlist, e.index));
                }
                window.setShuffleScopeSavedDeck('cross', remIds);
            }
            const target = crossShuffleHistory[crossShufflePos];
            if (target && target.playlist) {
                playFromPlaylist(target.playlist, target.index, true);
            }
            return;
        }
        
        // If navigating forward in history (after user clicked prev)
        if (playbackHistoryIndex >= 0 && playbackHistoryIndex < playbackHistory.length - 1) {
            playbackHistoryIndex++;
            const nextEntry = playbackHistory[playbackHistoryIndex];
            playFromPlaylist(nextEntry.playlist, nextEntry.index, true);
            return;
        }

        if (playQueue.length === 0) return;

        if (shuffleMode === 2) {
            const curPl = queueBasePlaylist || globalActivePlaylist || (playlistSelect ? playlistSelect.value : '');
            const scopeKey = (typeof window.getShuffleScopeKey === 'function')
                ? window.getShuffleScopeKey(2, curPl)
                : ('pl:' + curPl);
            const playedSet = (typeof window.getShuffleScopePlayedSet === 'function')
                ? window.getShuffleScopePlayedSet(scopeKey)
                : new Set();
            const downloadedOnly = (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly());

            const resolveQueueItem = (qItem) => {
                if (typeof qItem === 'object' && qItem !== null) {
                    const tr = allDatabases[qItem.playlist] && allDatabases[qItem.playlist][qItem.index];
                    return { pl: qItem.playlist, idx: qItem.index, tr };
                }
                const tr = (allDatabases[curPl] && allDatabases[curPl][qItem]) || (currentPlaylistData ? currentPlaylistData[qItem] : null);
                return { pl: curPl, idx: qItem, tr };
            };

            let nextQueueIdx = -1;
            for (let k = queueIndex + 1; k < playQueue.length; k++) {
                const { pl: itemPl, idx: itemIdx, tr } = resolveQueueItem(playQueue[k]);
                if (!tr || tr.is_dead) continue;
                if (downloadedOnly && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr))) continue;
                if (k <= playQueueFrontier) {
                    nextQueueIdx = k;
                    break;
                }
                const key = `${itemPl}:${itemIdx}`;
                const isEnqueued = (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(key));
                if (isEnqueued) {
                    nextQueueIdx = k;
                    break;
                }
                const id = resolveCanonicalShuffleId(tr, itemPl, itemIdx);
                if (id !== outgoingId && !playedSet.has(id)) {
                    nextQueueIdx = k;
                    break;
                }
            }

            if (nextQueueIdx === -1) {
                generateQueue(false, curPl, true, downloadedOnly);
                if (playQueue.length > 1) {
                    let chosen = -1;
                    for (let k = 1; k < playQueue.length; k++) {
                        const { tr } = resolveQueueItem(playQueue[k]);
                        if (!tr || tr.is_dead) continue;
                        if (downloadedOnly && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr))) continue;
                        chosen = k;
                        break;
                    }
                    queueIndex = chosen !== -1 ? chosen : 1;
                } else {
                    queueIndex = 0;
                }
            } else {
                queueIndex = nextQueueIdx;
            }
            playQueueFrontier = Math.max(playQueueFrontier, queueIndex);

            if (typeof window.setShuffleScopeSavedDeck === 'function') {
                const remIds = [];
                for (let k = queueIndex + 1; k < playQueue.length; k++) {
                    const { pl: itemPl, idx: itemIdx, tr } = resolveQueueItem(playQueue[k]);
                    if (tr && itemPl === curPl) remIds.push(resolveCanonicalShuffleId(tr, itemPl, itemIdx));
                }
                window.setShuffleScopeSavedDeck(scopeKey, remIds);
            }
            executePlayback(false, false, true);
            return;
        }

        if (queueIndex + 1 < playQueue.length) {
            queueIndex++;
            executePlayback(false, false, true);
        } else {
            queueIndex = 0;
            executePlayback(false, false, true);
        }
    }

    function playPrev() {
        window.lastPlaybackDirection = -1;
        markNextPrevSkipIntent();
        if (typeof window.consecutiveTrackErrors !== 'undefined') window.consecutiveTrackErrors = 0;
        if (typeof window.consecutiveDeadTrackSkips !== 'undefined') window.consecutiveDeadTrackSkips = 0;

        function rewindCurrentTrack() {
            window.wasPausedByUser = false;
            if (audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
                audioPlayer._preventAutoplay = false;
            }
            audioPlayer.currentTime = 0;
            if (typeof updateTimeUI === 'function') updateTimeUI(0);
            if (typeof setPlayUI === 'function') setPlayUI(true);
            if (typeof lyricsActive !== 'undefined' && lyricsActive && typeof updateLyricsUI === 'function') {
                updateLyricsUI(0);
            }
            if (window.playbackMode === 'mode2' && typeof startLiveAudioAnchor === 'function') {
                const _anchor = document.getElementById("live-stream-anchor");
                if (!_anchor || _anchor.paused) {
                    startLiveAudioAnchor();
                }
            }
            if (typeof updateMediaSessionPosition === 'function') {
                const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                updateMediaSessionPosition(0, dur, 1.0, true);
            }
            if (typeof saveLastPlayedState === 'function') {
                saveLastPlayedState(0);
            }
            audioPlayer.play();
        }

        const prependHistoryEntry = (targetPl, targetIdx) => {
            if (typeof playbackHistory !== 'undefined' && Array.isArray(playbackHistory)) {
                const firstEntry = playbackHistory[0];
                if (!firstEntry || firstEntry.playlist !== targetPl || firstEntry.index !== targetIdx) {
                    playbackHistory.unshift({ playlist: targetPl, index: targetIdx });
                    if (playbackHistory.length > 300) playbackHistory.pop();
                }
                playbackHistoryIndex = 0;
            }
        };

        const prependCrossShuffleEntry = (targetPl, targetIdx) => {
            if (typeof crossShuffleHistory === 'undefined' || !Array.isArray(crossShuffleHistory)) return;
            const existingIdx = crossShuffleHistory.findIndex(t => t && t.playlist === targetPl && t.index === targetIdx);
            if (existingIdx === 0) return;
            if (existingIdx > 0) {
                crossShuffleHistory.splice(existingIdx, 1);
                if (existingIdx <= crossShuffleFrontier) {
                    crossShuffleFrontier--;
                }
            }
            crossShuffleHistory.unshift({ playlist: targetPl, index: targetIdx });
            crossShufflePos = 0;
            crossShuffleFrontier = Math.max(0, (crossShuffleFrontier >= 0 ? crossShuffleFrontier + 1 : 0));
        };

        const resolveQueueEntry = (rawItem) => {
            if (typeof rawItem === 'object' && rawItem !== null) {
                const pl = rawItem.playlist;
                const idx = rawItem.index;
                const tr = allDatabases[pl] && allDatabases[pl][idx];
                return { pl, idx, tr };
            }
            const pl = queueBasePlaylist || globalActivePlaylist || (playlistSelect ? playlistSelect.value : '');
            const tr = (allDatabases[pl] && allDatabases[pl][rawItem]) || (currentPlaylistData ? currentPlaylistData[rawItem] : null);
            return { pl, idx: rawItem, tr };
        };

        const jumpQueuePrev = (targetQueueIdx) => {
            if (shuffleMode === 2 && targetQueueIdx < queueIndex) {
                playQueueFrontier = Math.max(playQueueFrontier, queueIndex);
            }
            queueIndex = targetQueueIdx;
            const item = playQueue[queueIndex];
            const targetPl = (typeof item === 'object' && item !== null) ? item.playlist : (queueBasePlaylist || globalActivePlaylist || playlistSelect.value);
            const targetIdx = (typeof item === 'object' && item !== null) ? item.index : item;
            prependHistoryEntry(targetPl, targetIdx);
            if (shuffleMode === 1) {
                prependCrossShuffleEntry(targetPl, targetIdx);
            }
            executePlayback(false, true, true);
        };

        // Cross-playlist shuffle (mode 1): walk backward in shuffle history when available;
        // at crossShufflePos <= 0, fall through so Prev navigates back regardless of shuffle mode.
        if (shuffleMode === 1 && crossShufflePos > 0) {
            crossShufflePos--;
            const entry = crossShuffleHistory[crossShufflePos];
            playFromPlaylist(entry.playlist, entry.index, true);
            return;
        }

        // Reverse chronological playback history across playlists
        if (playbackHistoryIndex > 0) {
            playbackHistoryIndex--;
            const prevEntry = playbackHistory[playbackHistoryIndex];
            if (shuffleMode === 2 && prevEntry && queueIndex >= 0 && queueBasePlaylist === prevEntry.playlist) {
                playQueueFrontier = Math.max(playQueueFrontier, queueIndex);
            }
            if (shuffleMode === 1 && prevEntry) {
                prependCrossShuffleEntry(prevEntry.playlist, prevEntry.index);
            }
            playFromPlaylist(prevEntry.playlist, prevEntry.index, true);
            return;
        }

        if (playQueue.length > 0) {
            if (queueIndex > 0) {
                jumpQueuePrev(queueIndex - 1);
                return;
            }
            if (repeatMode === 1) {
                jumpQueuePrev(playQueue.length - 1);
                return;
            }
            if (shuffleMode === 2 && playQueue.length > 1) {
                let wrapIdx = -1;
                for (let k = playQueue.length - 1; k >= 1; k--) {
                    const { tr } = resolveQueueEntry(playQueue[k]);
                    if (!tr || tr.is_dead) continue;
                    wrapIdx = k;
                    break;
                }
                if (wrapIdx !== -1) {
                    jumpQueuePrev(wrapIdx);
                    return;
                }
            }
        }

        if (shuffleMode === 1 && typeof crossShuffleHistory !== 'undefined' && Array.isArray(crossShuffleHistory) && crossShuffleHistory.length > 1) {
            const downloadedOnly = (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly());
            for (let k = crossShuffleHistory.length - 1; k >= 1; k--) {
                const entry = crossShuffleHistory[k];
                const tr = entry && entry.playlist && allDatabases[entry.playlist] && allDatabases[entry.playlist][entry.index];
                if (!tr || tr.is_dead) continue;
                if (downloadedOnly && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr))) continue;
                prependCrossShuffleEntry(entry.playlist, entry.index);
                prependHistoryEntry(entry.playlist, entry.index);
                playFromPlaylist(entry.playlist, entry.index, true);
                return;
            }
        }

        if (playQueue.length === 0 && shuffleMode !== 1) return;

        if (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.src) {
            rewindCurrentTrack();
        }
    }
    let lastCommittedActiveKey = null;
    function executePlayback(preventAutoplay = false, isHistoryNav = false, forceScroll = false, resumePosition = null, allowScroll = true) {
        // preventAutoplay here acts as a uiOnly flag for restoring the last played track
        const uiOnly = preventAutoplay;
        const fromNextPrevSkip = Boolean(pendingNextPrevSkipIntent);
        pendingNextPrevSkipIntent = false;
        if (pendingSkipCommitTimer) {
            clearTimeout(pendingSkipCommitTimer);
            pendingSkipCommitTimer = null;
        }
        pendingSkipCommitFn = null;
        // Reset any previous offline error banner state for a fresh track execution
        window._offlineFailureUiActive = false;
        isSeeking = false;
        window._wasExternallyInterrupted = false;
        if (typeof lastRenderTime !== 'undefined') lastRenderTime = -1;
        const nowSkip = Date.now();
        const isRapidSkipBurst = Boolean(!uiOnly && fromNextPrevSkip && lastRapidSkipAt > 0 && (nowSkip - lastRapidSkipAt) < SKIP_BURST_WINDOW_MS);
        lastRapidSkipAt = (uiOnly || !fromNextPrevSkip) ? 0 : nowSkip;
        if (!isRapidSkipBurst && typeof window.invalidatePositionCache === 'function') {
            window.invalidatePositionCache();
        }
        
        // Set active playing intent on fresh track launch (fixes first-ever song load bug)
        if (!uiOnly) {
            window._coldStartPassiveHydration = false;
            window._pendingOnlineAutoResume = false;
            window.wasPausedByUser = false;
            // Always-on anchor in Mode 2 (idempotent start); Mode 1 stops.
            if (window.playbackMode === 'mode2') {
                if (typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
            } else if (typeof stopLiveAudioAnchor === 'function') {
                stopLiveAudioAnchor();
            }
            if (typeof cancelAutoKillWatchdog === 'function') cancelAutoKillWatchdog();
            setPlayUI(true);
            if (window.playbackMode === 'mode2' && typeof isMobileDevice !== 'undefined' && isMobileDevice && typeof initLiveAudioAnchor === 'function') {
                initLiveAudioAnchor();
            }
        }
        
        // Cancel any pending error auto-skip when user manually selects a track
        if (errorSkipTimer) {
            clearTimeout(errorSkipTimer);
            errorSkipTimer = null;
        }
        if (playQueue.length === 0) return;
        if (queueIndex < 0 || queueIndex >= playQueue.length) {
            queueIndex = Math.max(0, Math.min(queueIndex, playQueue.length - 1));
        }
        
        currentPlaybackSequence++;
        const sequenceId = currentPlaybackSequence;
        
        const rawQueueItem = playQueue[queueIndex];
        let originalIndex, targetPlaylist, track;

        if (typeof rawQueueItem === 'object' && rawQueueItem !== null) {
            originalIndex = rawQueueItem.index;
            targetPlaylist = rawQueueItem.playlist;
            track = (allDatabases[targetPlaylist] && allDatabases[targetPlaylist][originalIndex]);
        } else {
            originalIndex = rawQueueItem;
            targetPlaylist = queueBasePlaylist || globalActivePlaylist || playlistSelect.value;
            track = (allDatabases[targetPlaylist] && allDatabases[targetPlaylist][originalIndex]) 
                 || (currentPlaylistData ? currentPlaylistData[originalIndex] : null);
        }

        if (!track) {
            const fallbackItem = playQueue[0];
            const fallbackIdx = (typeof fallbackItem === 'object' && fallbackItem !== null) ? fallbackItem.index : fallbackItem;
            const fallbackPl = (typeof fallbackItem === 'object' && fallbackItem !== null) ? fallbackItem.playlist : (queueBasePlaylist || globalActivePlaylist || playlistSelect.value);
            track = (allDatabases[fallbackPl] && allDatabases[fallbackPl][fallbackIdx]) || (currentPlaylistData ? currentPlaylistData[fallbackIdx] : null);
            if (track) {
                queueIndex = 0;
                originalIndex = fallbackIdx;
                targetPlaylist = fallbackPl;
            } else if (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackSnapshot) {
                track = window._stagedLastPlayedTrack.trackSnapshot;
                originalIndex = (typeof window._stagedLastPlayedTrack.originalIndex === 'number' && window._stagedLastPlayedTrack.originalIndex >= 0) ? window._stagedLastPlayedTrack.originalIndex : 0;
                targetPlaylist = window._stagedLastPlayedTrack.playlist || targetPlaylist;
                queueIndex = (typeof window._stagedLastPlayedTrack.queueIndex === 'number' && window._stagedLastPlayedTrack.queueIndex >= 0) ? window._stagedLastPlayedTrack.queueIndex : originalIndex;
            } else {
                return;
            }
        }

        const nextTrackKey = `${targetPlaylist}:${originalIndex}`;
        globalActiveOriginalIndex = originalIndex;
        globalActivePlaylist = targetPlaylist;
        if (
            !uiOnly &&
            allowScroll !== false &&
            typeof nowPlaying !== 'undefined' && nowPlaying && nowPlaying.classList &&
            nowPlaying.classList.contains('expanded') &&
            lastCommittedActiveKey !== nextTrackKey
        ) {
            window._trackChangedWhileExpanded = true;
        }
        lastCommittedActiveKey = nextTrackKey;
        if (window.enqueuedTrackKeys) {
            window.enqueuedTrackKeys.delete(`${targetPlaylist}:${originalIndex}`);
        }
        if (!uiOnly && (!isHistoryNav || window.lastPlaybackDirection !== -1)) {
            if (typeof window.recordShuffleTrackPlayed === 'function') {
                window.recordShuffleTrackPlayed(track, targetPlaylist, shuffleMode, true);
            }
        }

        // Record into playback history stack for reverse chronological previous-track navigation
        if (!uiOnly && !isHistoryNav) {
            const currentEntry = playbackHistory[playbackHistoryIndex];
            if (!currentEntry || currentEntry.playlist !== targetPlaylist || currentEntry.index !== originalIndex) {
                if (playbackHistoryIndex >= 0 && playbackHistoryIndex < playbackHistory.length - 1) {
                    playbackHistory.splice(playbackHistoryIndex + 1);
                }
                playbackHistory.push({ playlist: targetPlaylist, index: originalIndex });
                if (playbackHistory.length > 300) {
                    playbackHistory.shift();
                }
                playbackHistoryIndex = playbackHistory.length - 1;
            }
        }

        // Auto-switch view to active playing playlist if user was viewing another playlist
        if (targetPlaylist && playlistSelect.value !== targetPlaylist) {
            playlistSelect.value = targetPlaylist;
            if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = targetPlaylist;
            if (allDatabases[targetPlaylist]) {
                currentPlaylistData = allDatabases[targetPlaylist];
                if (searchInput.value.trim() !== "") {
                    searchInput.value = "";
                }
                filteredIndices = currentPlaylistData.map((_, i) => ({ playlist: targetPlaylist, index: i }));
                trackList.style.height = `${filteredIndices.length * ITEM_HEIGHT}px`;
                trackList.style.display = 'block';
                playlistMessage.style.display = 'none';
                lastStartIndex = -1;
                renderVirtualTracks();
            }
        }

        if (track.is_dead) {
            currentTitle.textContent = "err " + track.title + " skipping...";
            currentTitle.style.color = "#ff5555";
            currentChannel.textContent = track.channel;
            scrollToTrack(originalIndex, forceScroll, allowScroll);
            
            // Mark the visual list item immediately
            Array.from(trackList.children).forEach(li => li.classList.remove('active'));
            const activeLi = Array.from(trackList.children).find(li => li.dataset.originalIndex == originalIndex);
            if (activeLi) {
                activeLi.classList.add('active');
            }

            if (hasMediaSession) {
                const fallbackIcon = typeof getPurpleNoteArtwork === 'function'
                    ? getPurpleNoteArtwork()
                    : "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='%238c73ff'%3E%3Cpath d='M12 3v10.55c-.59-.34-1.27-.55-2-.55-2.21 0-4 1.79-4 4s1.79 4 4 4 4-1.79 4-4V7h4V3h-6z'/%3E%3C/svg%3E";
                const hasSq = typeof artworkSquareCache !== 'undefined' && track && artworkSquareCache.has(track.id);
                const deadArtwork = hasSq
                    ? [{ src: artworkSquareCache.get(track.id), sizes: '256x256', type: 'image/jpeg' }]
                    : (typeof getPurpleNoteArtworkList === 'function' ? getPurpleNoteArtworkList() : [{ src: fallbackIcon, sizes: '256x256', type: 'image/png' }]);

                if (!navigator.mediaSession.metadata) {
                    navigator.mediaSession.metadata = new MediaMetadata({
                        title: "err " + track.title + " skipping...",
                        artist: track.channel,
                        artwork: deadArtwork
                    });
                } else {
                    navigator.mediaSession.metadata.title = "err " + track.title + " skipping...";
                    navigator.mediaSession.metadata.artist = track.channel;
                    navigator.mediaSession.metadata.artwork = deadArtwork;
                }
                navigator.mediaSession.playbackState = "playing";
            }

            if (!uiOnly && autoplayEnabled) {
                window.consecutiveDeadTrackSkips = (window.consecutiveDeadTrackSkips || 0) + 1;
                if (window.consecutiveDeadTrackSkips >= 3) {
                    if (errorSkipTimer) {
                        clearTimeout(errorSkipTimer);
                        errorSkipTimer = null;
                    }
                    audioPlayer.pause();
                    window.wasPausedByUser = true;
                    window._wasExternallyInterrupted = false;
                    setPlayUI(false);
                    currentTitle.textContent = "Playback stopped: tracks unavailable";
                    currentTitle.style.color = "#ff5555";
                    if (typeof showEphemeralToast === 'function') {
                        showEphemeralToast("Tracks unavailable - playback stopped", false);
                    }
                    if (hasMediaSession) {
                        navigator.mediaSession.playbackState = 'paused';
                    }
                    return;
                }
                // Instantly auto-skip to the next track if we are actively playing and autoplay is enabled
                errorSkipTimer = setTimeout(() => {
                    if (window.lastPlaybackDirection === -1) {
                        playPrev();
                    } else {
                        playNext();
                    }
                }, 1000);
            }
            return;
        }

        window.consecutiveDeadTrackSkips = 0;

        currentTitle.textContent = track.title;
        document.title = track.title.length > 20 ? track.title.substring(0, 20) + "..." : track.title;
        currentTitle.style.color = "#ffffff"; // Reset color in case it was red from an error
        currentChannel.textContent = track.channel;

        scrollToTrack(originalIndex, forceScroll, allowScroll);

        let parsedDuration = 0;
        if (track.duration) {
            parsedDuration = parseISODuration(track.duration);
            if (parsedDuration <= 0 && track.duration_seconds && !isNaN(track.duration_seconds)) {
                parsedDuration = parseInt(track.duration_seconds, 10);
            }
        } else if (track.duration_seconds && !isNaN(track.duration_seconds)) {
            parsedDuration = parseInt(track.duration_seconds, 10);
        } else if (track.length_seconds && !isNaN(track.length_seconds)) {
            parsedDuration = parseInt(track.length_seconds, 10);
        } else if (track.approxDurationMs && !isNaN(track.approxDurationMs)) {
            parsedDuration = Math.floor(parseInt(track.approxDurationMs, 10) / 1000);
        }
        if (parsedDuration <= 0) {
            if (track.duration_seconds && !isNaN(track.duration_seconds)) {
                parsedDuration = parseInt(track.duration_seconds, 10);
            } else if (track.length_seconds && !isNaN(track.length_seconds)) {
                parsedDuration = parseInt(track.length_seconds, 10);
            } else if (track.approxDurationMs && !isNaN(track.approxDurationMs)) {
                parsedDuration = Math.floor(parseInt(track.approxDurationMs, 10) / 1000);
            }
        }

        if (parsedDuration > 0) {
            seekBar.max = parsedDuration;
            totalTimeDisplay.textContent = formatTime(parsedDuration);
        } else {
            seekBar.max = 0; // Reset seekbar to prevent seeking before load
            totalTimeDisplay.textContent = "0:00";
        }

        if (uiOnly) {
            resumePosition = 0;
        }

        const initialPosition = (resumePosition !== null && resumePosition > 0 && (parsedDuration === 0 || resumePosition <= parsedDuration))
            ? resumePosition
            : 0;
        seekBar.value = initialPosition;
        updateTimeUI(initialPosition);

        let audioUrl = getAudioUrl(track);
        const thumbUrl = getThumbUrl(track);
        const cacheKey = `${baseUrl}/_cache/${track.id}`;
        
        const activeColor = (typeof getTrackColor === 'function') ? getTrackColor(track) : ((track.color && track.color !== '#000000') ? track.color : (dominantColorCache.get(track.id) || '#8c73ff'));
        document.documentElement.style.setProperty('--primary-color', activeColor);

        if (preloadedFetches.has(audioUrl)) {
            const controller = preloadedFetches.get(audioUrl);
            if (controller && controller.abort) controller.abort();
            preloadedFetches.delete(audioUrl);
        }
        if (preloadedFetches.has(cacheKey)) {
            const controller = preloadedFetches.get(cacheKey);
            if (controller && controller.abort) controller.abort();
            preloadedFetches.delete(cacheKey);
        }
        for (const [url, controller] of preloadedFetches.entries()) {
            if (controller && controller.abort) controller.abort();
            preloadedFetches.delete(url);
        }
        
        // Single source of truth for (re)publishing track metadata: fresh card
        // announcements (e.g. foreground resurrection after a steal evicted
        // the native session) must not drift from first-publish artwork logic.
        window.publishTrackMetadata = function(track, thumbUrl, originalIndex) {
            if (typeof hasMediaSession === 'undefined' || !hasMediaSession || !track) return;
            window.lastPublishedTrackKey = track.id || track.title || null;
            const publishedKey = window.lastPublishedTrackKey;
            const publishGen = (typeof window !== 'undefined' && window.thumbLoadGeneration) ? window.thumbLoadGeneration : 0;
            const fallbackIcon = typeof getPurpleNoteArtwork === 'function'
                ? getPurpleNoteArtwork()
                : "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='%238c73ff'%3E%3Cpath d='M12 3v10.55c-.59-.34-1.27-.55-2-.55-2.21 0-4 1.79-4 4s1.79 4 4 4 4-1.79 4-4V7h4V3h-6z'/%3E%3C/svg%3E";

            const thumbMime = (typeof getArtworkMimeType === 'function')
                ? getArtworkMimeType(thumbUrl)
                : 'image/webp';
            const detectDataUrlMime = (u) => {
                if (!u || typeof u !== 'string') return 'image/jpeg';
                if (u.startsWith('data:image/webp')) return 'image/webp';
                if (u.startsWith('data:image/png')) return 'image/png';
                if (u.startsWith('data:image/jpeg') || u.startsWith('data:image/jpg')) return 'image/jpeg';
                return thumbMime || 'image/webp';
            };
            const cachedRaw = (typeof artworkSquareCache !== 'undefined' && track.id && artworkSquareCache.has(track.id))
                ? artworkSquareCache.get(track.id)
                : null;
            const hasVerifiedSq = Boolean(
                cachedRaw &&
                typeof cachedRaw === 'string' &&
                cachedRaw.startsWith('data:image/') &&
                (!thumbsDisabled || (typeof isTrackThumbCached === 'function' && isTrackThumbCached(track)))
            );
            const fallbackList = (typeof getPurpleNoteArtworkList === 'function')
                ? getPurpleNoteArtworkList()
                : [{ src: fallbackIcon, sizes: '256x256', type: 'image/png' }];
            // Atomically publish ONLY a verified full data image OR Purple Note fallback (never partial/unverified HTTP URLs).
            const currentSq = hasVerifiedSq ? cachedRaw : fallbackIcon;
            const initialArtwork = hasVerifiedSq
                ? [{ src: cachedRaw, sizes: '256x256', type: detectDataUrlMime(cachedRaw) }]
                : fallbackList;

            const buildArtworkPayload = (sqDataUrl) => {
                return [{ src: sqDataUrl, sizes: '256x256', type: detectDataUrlMime(sqDataUrl) }];
            };

            const resolveTrackTotalDur = () => {
                let totalDur = (typeof window._pendingTrackInitialPos === 'number' && typeof parsedDuration === 'number' && parsedDuration > 0)
                    ? parsedDuration
                    : ((typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0);
                if (totalDur <= 0 && track) {
                    if (track.duration && typeof parseISODuration === 'function') {
                        totalDur = parseISODuration(track.duration);
                    }
                    if (totalDur <= 0 && track.duration_seconds && !isNaN(track.duration_seconds)) {
                        totalDur = parseInt(track.duration_seconds, 10);
                    }
                    if (totalDur <= 0 && track.length_seconds && !isNaN(track.length_seconds)) {
                        totalDur = parseInt(track.length_seconds, 10);
                    }
                    if (totalDur <= 0 && track.approxDurationMs && !isNaN(track.approxDurationMs)) {
                        totalDur = Math.floor(parseInt(track.approxDurationMs, 10) / 1000);
                    }
                    if (totalDur <= 0 && typeof parsedDuration !== 'undefined' && parsedDuration > 0) {
                        totalDur = parsedDuration;
                    }
                }
                return totalDur;
            };

            try {
                window._skipNextRepublishPositionSync = true;
                navigator.mediaSession.metadata = new MediaMetadata({
                    title: track.title,
                    artist: track.channel,
                    artwork: [{ src: currentSq, sizes: '256x256', type: hasVerifiedSq ? detectDataUrlMime(currentSq) : 'image/png' }].concat(
                        hasVerifiedSq ? [] : fallbackList.filter(item => item && item.src !== currentSq)
                    )
                });
                const shouldSyncPos = !(typeof window !== 'undefined' && window._suppressPublishPosSync);
                if (typeof window !== 'undefined') window._suppressPublishPosSync = false;
                if (shouldSyncPos) {
                    const curPos = (typeof window._pendingTrackInitialPos === 'number')
                        ? window._pendingTrackInitialPos
                        : ((typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.currentTime === 'number' && isFinite(audioPlayer.currentTime) && audioPlayer.currentTime >= 0) ? audioPlayer.currentTime : 0);
                    const totalDur = resolveTrackTotalDur();
                    if (totalDur > 0 && typeof updateMediaSessionPosition === 'function') {
                        updateMediaSessionPosition(curPos, totalDur, null, true);
                    }
                }
            } catch (e) { return; }

            if (!thumbsDisabled && thumbUrl) {
                if (!hasVerifiedSq) {
                    getSquareArtwork(thumbUrl, track.id, (sqUrl) => {
                        if (sqUrl && typeof sqUrl === 'string' && sqUrl.startsWith('data:image/') && hasMediaSession && !thumbsDisabled && currentPlaybackSequence === sequenceId && ((typeof window !== 'undefined' && (window.thumbLoadGeneration || 0)) === publishGen) && window.lastPublishedTrackKey === publishedKey && globalActiveOriginalIndex === originalIndex) {
                            try {
                                navigator.mediaSession.metadata = new MediaMetadata({
                                    title: track.title,
                                    artist: track.channel,
                                    artwork: buildArtworkPayload(sqUrl)
                                });
                                const curPos = (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.currentTime === 'number' && isFinite(audioPlayer.currentTime) && audioPlayer.currentTime >= 0) ? audioPlayer.currentTime : 0;
                                const totalDur = resolveTrackTotalDur();
                                if (totalDur > 0 && typeof updateMediaSessionPosition === 'function') {
                                    updateMediaSessionPosition(curPos, totalDur, null, true);
                                }
                            } catch (e) {}
                        }
                    });
                }
            } else if (thumbsDisabled && thumbUrl) {
                if (!hasVerifiedSq) {
                    getCachedSquareArtwork(track.id, thumbUrl, (sqUrl) => {
                        if (sqUrl && typeof sqUrl === 'string' && sqUrl.startsWith('data:image/') && hasMediaSession && currentPlaybackSequence === sequenceId && ((typeof window !== 'undefined' && (window.thumbLoadGeneration || 0)) === publishGen) && window.lastPublishedTrackKey === publishedKey && globalActiveOriginalIndex === originalIndex) {
                            try {
                                navigator.mediaSession.metadata = new MediaMetadata({
                                    title: track.title,
                                    artist: track.channel,
                                    artwork: buildArtworkPayload(sqUrl)
                                });
                                const curPos = (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.currentTime === 'number' && isFinite(audioPlayer.currentTime) && audioPlayer.currentTime >= 0) ? audioPlayer.currentTime : 0;
                                const totalDur = resolveTrackTotalDur();
                                if (totalDur > 0 && typeof updateMediaSessionPosition === 'function') {
                                    updateMediaSessionPosition(curPos, totalDur, null, true);
                                }
                            } catch (e) {}
                        }
                    });
                }
            }
        };

        const commitTrackTransition = (overrideResumePosition = null) => {
            if (currentPlaybackSequence !== sequenceId) return;
            const hasOverrideResume = (typeof overrideResumePosition === 'number' && isFinite(overrideResumePosition) && overrideResumePosition > 0);
            const effectiveResume = hasOverrideResume ? overrideResumePosition : resumePosition;
            const effectiveInitialPos = hasOverrideResume
                ? ((parsedDuration === 0 || overrideResumePosition <= parsedDuration) ? overrideResumePosition : Math.max(0, parsedDuration - 0.5))
                : initialPosition;
            if (hasOverrideResume && typeof updateTimeUI === 'function') {
                if (typeof lastRenderTime !== 'undefined') lastRenderTime = -1;
                updateTimeUI(effectiveInitialPos);
            }
            if (isRapidSkipBurst && typeof window.invalidatePositionCache === 'function') {
                window.invalidatePositionCache();
            }
            if (hasMediaSession) {
                if (typeof audioPlayer !== 'undefined' && audioPlayer) {
                    audioPlayer.switching = true;
                    if (parsedDuration > 0) audioPlayer._expectedDuration = parsedDuration;
                }
                window._pendingTrackInitialPos = effectiveInitialPos;
                window._suppressPublishPosSync = true;
                window.publishTrackMetadata(track, thumbUrl, originalIndex);

                // Mode 2 doctrine: paused declaration spoofs 'playing' (pin);
                // Mode 1 declares honestly.
                const shouldStayPaused = Boolean(preventAutoplay || uiOnly || (isRapidSkipBurst && window.wasPausedByUser));
                navigator.mediaSession.playbackState = shouldStayPaused
                    ? ((typeof window.declaredPausedState === 'function') ? window.declaredPausedState() : 'paused')
                    : "playing";

                // Initialize lock-screen seekbar once with known metadata duration at effectiveInitialPos (frozen during buffering)
                if ('setPositionState' in navigator.mediaSession && parsedDuration > 0 && typeof updateMediaSessionPosition === 'function') {
                    updateMediaSessionPosition(effectiveInitialPos, parsedDuration, 0.00001, true);
                }
            } else if (typeof audioPlayer !== 'undefined' && audioPlayer) {
                audioPlayer.switching = true;
                if (parsedDuration > 0) audioPlayer._expectedDuration = parsedDuration;
            }

            if (!thumbsDisabled && thumbUrl) {
                if (typeof window !== 'undefined' && typeof window.setPlayerAlbumArtSource === 'function') {
                    window.setPlayerAlbumArtSource(thumbUrl, null, false);
                } else {
                    if (albumArtContainer) albumArtContainer.classList.remove('no-art');
                    if (thumbToggleHint) thumbToggleHint.style.display = 'none';
                    albumArt.style.display = 'block';
                    albumArt.onerror = function() {
                        this.removeAttribute('src');
                        this.style.display = 'none';
                        if (albumArtContainer) albumArtContainer.classList.add('no-art');
                        if (typeof nowPlaying !== 'undefined' && nowPlaying) nowPlaying.style.removeProperty('--art-width');
                    };
                    albumArt.src = thumbUrl;
                }
            } else {
                if (typeof window !== 'undefined' && typeof window.clearPendingArtBox === 'function') {
                    window.clearPendingArtBox();
                }
                albumArt.removeAttribute('src');
                albumArt.style.display = 'none';
                if (albumArtContainer) {
                    albumArtContainer.classList.add('no-art');
                    if (albumArtContainer.dataset) delete albumArtContainer.dataset.thumbLoadFailed;
                }
                if (typeof nowPlaying !== 'undefined' && nowPlaying) nowPlaying.style.removeProperty('--art-width');
                if (thumbsDisabled && thumbToggleHint) {
                    thumbToggleHint.style.display = 'inline-flex';
                    thumbToggleHint.innerHTML = '<svg viewBox="0 0 24 24"><path d="M12 4.5C7.3 4.5 3.2 7.4 1.5 11.5c1.7 4.1 5.8 7 10.5 7s8.8-2.9 10.5-7C20.8 7.4 16.7 4.5 12 4.5zm0 11.5c-2.5 0-4.5-2-4.5-4.5S9.5 7 12 7s4.5 2 4.5 4.5-2 4.5-4.5 4.5zm0-7c-1.4 0-2.5 1.1-2.5 2.5S10.6 14 12 14s2.5-1.1 2.5-2.5S13.4 9 12 9z"/></svg>Show thumbnails';
                }
            }

            audioPlayer.switchTrack(audioUrl, Boolean(preventAutoplay || uiOnly || (isRapidSkipBurst && window.wasPausedByUser)), parsedDuration, effectiveResume, hasMediaSession && parsedDuration > 0);
        };

        if (isRapidSkipBurst) {
            if (typeof audioPlayer !== 'undefined' && audioPlayer) {
                audioPlayer.switching = true;
                if (!uiOnly && !window.wasPausedByUser) {
                    audioPlayer._preventAutoplay = false;
                    audioPlayer._playPending = true;
                }
                if (audioPlayer._streamAbortController) {
                    try { audioPlayer._streamAbortController.abort(); } catch (e) {}
                }
                if (typeof audioPlayer._streamId === 'number') {
                    audioPlayer._streamId++;
                }
            }
            if (hasMediaSession && !window.wasPausedByUser && !uiOnly) {
                try {
                    navigator.mediaSession.playbackState = 'playing';
                } catch (e) {}
            }
            pendingSkipCommitFn = commitTrackTransition;
            pendingSkipCommitTimer = setTimeout(() => {
                pendingSkipCommitTimer = null;
                pendingSkipCommitFn = null;
                commitTrackTransition();
            }, SKIP_COALESCE_DELAY_MS);
        } else {
            commitTrackTransition();
        }

        const upcomingPrewarmTrack = (typeof getNextQueuedTrackForPreload === 'function') ? getNextQueuedTrackForPreload() : null;
        if (upcomingPrewarmTrack && typeof window.prewarmCachedSquareArtwork === 'function') {
            window.prewarmCachedSquareArtwork(upcomingPrewarmTrack);
        }

        if (!uiOnly && typeof saveLastPlayedState === 'function') {
            saveLastPlayedState(0);
        }

        if (typeof window !== 'undefined' && typeof window.resetLyricsForTrackSwitch === 'function') {
            window.resetLyricsForTrackSwitch(track);
        }
        if (window.lyricsActive) {
            loadLyrics(track);
        }
    }

    function getNextTrackBufferThreshold() {
        if (typeof window !== 'undefined' && typeof window.isSlowNetwork === 'function' && window.isSlowNetwork()) {
            return 0.75;
        }
        return 0.95;
    }

    function hasReachedNextTrackBufferThreshold() {
        if (typeof audioPlayer === 'undefined' || !audioPlayer) return false;
        if (audioPlayer._streamDone) return true;
        const dur = (audioPlayer.duration && isFinite(audioPlayer.duration) && audioPlayer.duration > 0)
            ? audioPlayer.duration
            : (audioPlayer._expectedDuration || 0);
        if (!dur || dur <= 0) return false;
        const buffered = audioPlayer.buffered;
        if (!buffered || buffered.length === 0) return false;
        const buffEnd = buffered.end(buffered.length - 1);
        return buffEnd >= dur * getNextTrackBufferThreshold();
    }

    function getNextQueuedTrackForPreload() {
        const isOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);
        if (isOffline) return null;
        const downloadedOnly = (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly());
        const isPlayable = (tr) => {
            if (!tr || tr.is_dead) return false;
            if (downloadedOnly && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr))) return false;
            return true;
        };

        if (shuffleMode === 1) {
            const playedSet = (typeof window.getShuffleScopePlayedSet === 'function')
                ? window.getShuffleScopePlayedSet('cross')
                : new Set();
            let activePl = globalActivePlaylist || (playlistSelect ? playlistSelect.value : '');
            let activeIdx = globalActiveOriginalIndex;
            let activeTr = (activePl && allDatabases[activePl] && activeIdx >= 0)
                ? allDatabases[activePl][activeIdx]
                : null;
            if (!activeTr && crossShufflePos >= 0 && crossShuffleHistory[crossShufflePos]) {
                const curEntry = crossShuffleHistory[crossShufflePos];
                activePl = curEntry.playlist;
                activeIdx = curEntry.index;
                activeTr = (activePl && allDatabases[activePl]) ? allDatabases[activePl][activeIdx] : null;
            }
            const activeId = (activeTr && typeof resolveCanonicalShuffleId === 'function')
                ? resolveCanonicalShuffleId(activeTr, activePl, activeIdx)
                : null;
            for (let idx = crossShufflePos + 1; idx < crossShuffleHistory.length; idx++) {
                const entry = crossShuffleHistory[idx];
                const tr = entry && entry.playlist && allDatabases[entry.playlist] && allDatabases[entry.playlist][entry.index];
                if (!isPlayable(tr)) continue;
                if (idx <= crossShuffleFrontier) return tr;
                const key = `${entry.playlist}:${entry.index}`;
                if (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(key)) return tr;
                const id = (typeof resolveCanonicalShuffleId === 'function')
                    ? resolveCanonicalShuffleId(tr, entry.playlist, entry.index)
                    : null;
                if ((id === null || id !== activeId) && (!id || !playedSet.has(id))) return tr;
            }
            return null;
        }

        if (typeof playbackHistoryIndex === 'number' && playbackHistoryIndex >= 0 && typeof playbackHistory !== 'undefined' && playbackHistoryIndex < playbackHistory.length - 1) {
            const nextHist = playbackHistory[playbackHistoryIndex + 1];
            const histTr = nextHist && allDatabases[nextHist.playlist] && allDatabases[nextHist.playlist][nextHist.index];
            if (isPlayable(histTr)) return histTr;
        }

        if (playQueue.length > 0) {
            const basePl = queueBasePlaylist || globalActivePlaylist || (playlistSelect ? playlistSelect.value : '');
            if (shuffleMode === 2) {
                const scopeKey = (typeof window.getShuffleScopeKey === 'function')
                    ? window.getShuffleScopeKey(2, basePl)
                    : ('pl:' + basePl);
                const playedSet = (typeof window.getShuffleScopePlayedSet === 'function')
                    ? window.getShuffleScopePlayedSet(scopeKey)
                    : new Set();
                let activePl = globalActivePlaylist || basePl;
                let activeIdx = globalActiveOriginalIndex;
                let activeTr = (activePl && allDatabases[activePl] && activeIdx >= 0)
                    ? allDatabases[activePl][activeIdx]
                    : null;
                if (!activeTr && queueIndex >= 0 && queueIndex < playQueue.length) {
                    const curItem = playQueue[queueIndex];
                    if (typeof curItem === 'object' && curItem !== null) {
                        activePl = curItem.playlist;
                        activeIdx = curItem.index;
                        activeTr = allDatabases[activePl] && allDatabases[activePl][activeIdx];
                    } else {
                        activePl = basePl;
                        activeIdx = curItem;
                        activeTr = (allDatabases[basePl] && allDatabases[basePl][curItem]) || (currentPlaylistData && currentPlaylistData[curItem]);
                    }
                }
                const activeId = (activeTr && typeof resolveCanonicalShuffleId === 'function')
                    ? resolveCanonicalShuffleId(activeTr, activePl, activeIdx)
                    : null;
                for (let k = queueIndex + 1; k < playQueue.length; k++) {
                    const nItem = playQueue[k];
                    const itemPl = (typeof nItem === 'object' && nItem !== null) ? nItem.playlist : basePl;
                    const itemIdx = (typeof nItem === 'object' && nItem !== null) ? nItem.index : nItem;
                    const tr = (typeof nItem === 'object' && nItem !== null)
                        ? (allDatabases[nItem.playlist] && allDatabases[nItem.playlist][nItem.index])
                        : ((allDatabases[basePl] && allDatabases[basePl][nItem]) || (currentPlaylistData && currentPlaylistData[nItem]));
                    if (!isPlayable(tr)) continue;
                    if (k <= playQueueFrontier) return tr;
                    const key = `${itemPl}:${itemIdx}`;
                    if (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(key)) return tr;
                    const id = (typeof resolveCanonicalShuffleId === 'function')
                        ? resolveCanonicalShuffleId(tr, itemPl, itemIdx)
                        : null;
                    if ((id === null || id !== activeId) && (!id || !playedSet.has(id))) return tr;
                }
                return null;
            }

            const total = playQueue.length;
            const startIdx = queueIndex + 1;
            const limit = (repeatMode === 1) ? total : Math.max(0, total - startIdx);
            for (let offset = 0; offset < limit; offset++) {
                const nIdx = (startIdx + offset) % total;
                const nItem = playQueue[nIdx];
                const tr = (typeof nItem === 'object' && nItem !== null)
                    ? (allDatabases[nItem.playlist] && allDatabases[nItem.playlist][nItem.index])
                    : ((allDatabases[basePl] && allDatabases[basePl][nItem]) || (currentPlaylistData && currentPlaylistData[nItem]));
                if (isPlayable(tr)) return tr;
            }
        }
        return null;
    }

    function reconcileNextTrackPreload(prevNextTrack = null, hadActivePreloadsBefore = false) {
        const newNextTrack = getNextQueuedTrackForPreload();
        const newNextAudioUrl = newNextTrack ? getAudioUrl(newNextTrack) : null;
        const prevNextAudioUrl = prevNextTrack ? getAudioUrl(prevNextTrack) : null;
        const prevNextThumbUrl = prevNextTrack ? getThumbUrl(prevNextTrack) : null;
        const newNextThumbUrl = newNextTrack ? getThumbUrl(newNextTrack) : null;

        let activeTrack = null;
        if (globalActivePlaylist && allDatabases[globalActivePlaylist] && globalActiveOriginalIndex >= 0) {
            activeTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
        } else if (currentPlaylistData && globalActiveOriginalIndex >= 0) {
            activeTrack = currentPlaylistData[globalActiveOriginalIndex];
        }
        const activeAudioUrl = activeTrack ? getAudioUrl(activeTrack) : null;
        const activeThumbUrl = activeTrack ? getThumbUrl(activeTrack) : null;

        let strippedWrongPreload = Boolean(hadActivePreloadsBefore);
        if (typeof preloadedFetches !== 'undefined') {
            for (const [url, controller] of Array.from(preloadedFetches.entries())) {
                if (url !== newNextAudioUrl && url !== activeAudioUrl) {
                    if (controller && controller.abort) {
                        try { controller.abort(); } catch (_) {}
                    }
                    preloadedFetches.delete(url);
                    strippedWrongPreload = true;
                }
            }
        }
        if (prevNextAudioUrl && prevNextAudioUrl !== newNextAudioUrl && prevNextAudioUrl !== activeAudioUrl && typeof preloadedFetches !== 'undefined') {
            const oldCtrl = preloadedFetches.get(prevNextAudioUrl);
            if (oldCtrl) {
                if (oldCtrl.abort) {
                    try { oldCtrl.abort(); } catch (_) {}
                }
                preloadedFetches.delete(prevNextAudioUrl);
                strippedWrongPreload = true;
            }
        }

        if (prevNextThumbUrl && prevNextThumbUrl !== newNextThumbUrl && prevNextThumbUrl !== activeThumbUrl && typeof window.abortInFlightThumbUrl === 'function') {
            window.abortInFlightThumbUrl(prevNextThumbUrl);
        }

        const thresholdReached = hasReachedNextTrackBufferThreshold();
        if (newNextTrack && (thresholdReached || strippedWrongPreload)) {
            triggerPreloads();
        } else if (newNextTrack && typeof window.prewarmCachedSquareArtwork === 'function') {
            window.prewarmCachedSquareArtwork(newNextTrack);
        }
    }

    if (typeof window !== 'undefined') {
        window.getNextTrackBufferThreshold = getNextTrackBufferThreshold;
        window.hasReachedNextTrackBufferThreshold = hasReachedNextTrackBufferThreshold;
        window.getNextQueuedTrackForPreload = getNextQueuedTrackForPreload;
        window.reconcileNextTrackPreload = reconcileNextTrackPreload;
    }

    const preloadFlushPromises = new Map();
    if (typeof window !== 'undefined') {
        window.awaitPreloadFlush = function(url) {
            const pending = preloadFlushPromises.get(url);
            if (!pending) return Promise.resolve();
            return Promise.race([
                pending.catch(() => {}),
                new Promise(resolve => setTimeout(resolve, 1500))
            ]);
        };
    }

    function mergePreloadChunks(chunks, totalLength) {
        const merged = new Uint8Array(totalLength);
        let offset = 0;
        for (let i = 0; i < chunks.length; i++) {
            merged.set(chunks[i], offset);
            offset += chunks[i].byteLength;
        }
        return merged;
    }

    function triggerPreloads() {
        const nextTrack = getNextQueuedTrackForPreload();
        if (nextTrack && typeof window.prewarmCachedSquareArtwork === 'function') {
            window.prewarmCachedSquareArtwork(nextTrack);
        }
        
        const nextCacheKey = nextTrack ? getAudioUrl(nextTrack) : null;
        let currentTrack = null;
        if (globalActivePlaylist && allDatabases[globalActivePlaylist] && globalActiveOriginalIndex >= 0) {
            currentTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
        } else if (currentPlaylistData && globalActiveOriginalIndex >= 0) {
            currentTrack = currentPlaylistData[globalActiveOriginalIndex];
        }
        const currentCacheKey = currentTrack ? getAudioUrl(currentTrack) : null;

        // Cleanup stale preloads
        for (const [url, controller] of preloadedFetches.entries()) {
            if (url !== nextCacheKey && url !== currentCacheKey) {
                if (controller && controller.abort) controller.abort();
                preloadedFetches.delete(url);
            }
        }

        if (nextTrack && (typeof navigator === 'undefined' || navigator.onLine !== false)) {
            const audioUrl = getAudioUrl(nextTrack);
            if (!preloadedFetches.has(audioUrl)) {
                const controller = new AbortController();
                let resolveFlush = null;
                const flushPromise = new Promise(resolve => { resolveFlush = resolve; });
                preloadFlushPromises.set(audioUrl, flushPromise);

                const fetchPromise = caches.open('yt-player-media').then(async cache => {
                    try {
                        const match = await cache.match(audioUrl, { ignoreSearch: true });
                        if (match && match.headers.get('X-Partial-Cached') !== 'true') {
                            if (typeof window.markTrackAudioCached === 'function') window.markTrackAudioCached(audioUrl);
                            return;
                        }

                        let existingBuf = null;
                        let existingOffset = 0;
                        if (match) {
                            try {
                                existingBuf = await match.arrayBuffer();
                                existingOffset = existingBuf ? existingBuf.byteLength : 0;
                            } catch (e) {}
                        }

                        // Bypass Service Worker cloning so partial preloads flush cleanly without zombie SW reads
                        const fetchUrl = audioUrl + (audioUrl.includes('?') ? '&' : '?') + 'bypass=true';
                        const fetchOpts = { signal: controller.signal, priority: 'low' };
                        if (existingOffset > 0) {
                            fetchOpts.headers = { 'Range': `bytes=${existingOffset}-` };
                        }
                        const response = await fetch(fetchUrl, fetchOpts);
                        if (!response || (!response.ok && response.status !== 206)) return;

                        const contentType = response.headers.get('Content-Type') || (audioUrl.includes('.opus') ? 'audio/ogg; codecs=opus' : (audioUrl.includes('.m4a') ? 'audio/mp4' : 'audio/webm'));
                        const isResumed206 = existingOffset > 0 && response.status === 206;
                        const reportedLen = response.headers.get('Content-Length') ? parseInt(response.headers.get('Content-Length'), 10) : 0;
                        let effectiveReportedLen = reportedLen;
                        if (isResumed206) {
                            const cr = response.headers.get('Content-Range') || '';
                            const crMatch = /\/(\d+)$/.exec(cr);
                            effectiveReportedLen = crMatch ? parseInt(crMatch[1], 10) : (reportedLen > 0 ? existingOffset + reportedLen : 0);
                        }

                        if (response.body && typeof response.body.getReader === 'function') {
                            const reader = response.body.getReader();
                            const chunks = [];
                            let receivedBytes = 0;
                            if (isResumed206 && existingBuf && existingOffset > 0) {
                                chunks.push(new Uint8Array(existingBuf));
                                receivedBytes = existingOffset;
                            }
                            let lastFlushedBytes = existingOffset;
                            let lastFlushedAt = Date.now();
                            let streamCompleted = false;
                            let writeChain = Promise.resolve();

                            const enqueueCacheWrite = (isFinalComplete) => {
                                if (chunks.length === 0 || receivedBytes <= 0) return;
                                if (!isFinalComplete && receivedBytes <= existingOffset) return;
                                const snapChunks = chunks.slice();
                                const snapBytes = receivedBytes;
                                lastFlushedBytes = snapBytes;
                                lastFlushedAt = Date.now();
                                writeChain = writeChain.then(async () => {
                                    try {
                                        const payload = (typeof Blob === 'function')
                                            ? new Blob(snapChunks, { type: contentType })
                                            : mergePreloadChunks(snapChunks, snapBytes).buffer;
                                        const res = new Response(payload, {
                                            status: 200,
                                            headers: {
                                                'Content-Type': contentType,
                                                'Content-Length': snapBytes.toString(),
                                                'X-Partial-Cached': isFinalComplete ? 'false' : 'true'
                                            }
                                        });
                                        await cache.put(audioUrl, res);
                                        if (typeof window.markTrackAudioCached === 'function') window.markTrackAudioCached(audioUrl);
                                    } catch (e) {}
                                });
                            };

                            const onAbort = () => {
                                try { reader.cancel().catch(() => {}); } catch (e) {}
                            };
                            controller.signal.addEventListener('abort', onAbort, { once: true });

                            try {
                                while (true) {
                                    const { done, value } = await reader.read();
                                    if (done) {
                                        if (!controller.signal.aborted) {
                                            streamCompleted = true;
                                        }
                                        break;
                                    }
                                    if (value && value.byteLength > 0) {
                                        chunks.push(value);
                                        receivedBytes += value.byteLength;
                                        if ((receivedBytes - lastFlushedBytes >= 262144) || ((Date.now() - lastFlushedAt >= 2000) && receivedBytes > lastFlushedBytes)) {
                                            enqueueCacheWrite(false);
                                        }
                                    }
                                }
                            } catch (readErr) {
                            } finally {
                                controller.signal.removeEventListener('abort', onAbort);
                                const isCleanComplete = streamCompleted && !controller.signal.aborted &&
                                    (effectiveReportedLen > 0 ? receivedBytes >= effectiveReportedLen : receivedBytes > 100000);
                                if (receivedBytes > existingOffset && (receivedBytes > lastFlushedBytes || isCleanComplete)) {
                                    enqueueCacheWrite(isCleanComplete);
                                }
                                await writeChain;
                            }
                            return;
                        } else {
                            const buf = await response.arrayBuffer();
                            if (controller.signal.aborted) return;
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
                                await cache.put(audioUrl, partialRes);
                                if (typeof window.markTrackAudioCached === 'function') window.markTrackAudioCached(audioUrl);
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
                            await cache.put(audioUrl, fullRes);
                            if (typeof window.markTrackAudioCached === 'function') window.markTrackAudioCached(audioUrl);
                        }
                    } finally {
                        if (preloadedFetches.get(audioUrl) === controller) {
                            preloadedFetches.delete(audioUrl);
                        }
                        if (preloadFlushPromises.get(audioUrl) === flushPromise) {
                            preloadFlushPromises.delete(audioUrl);
                        }
                        if (resolveFlush) resolveFlush();
                    }
                });
                fetchPromise.catch(e => {
                    if (preloadedFetches.get(audioUrl) === controller) {
                        preloadedFetches.delete(audioUrl);
                    }
                    if (preloadFlushPromises.get(audioUrl) === flushPromise) {
                        preloadFlushPromises.delete(audioUrl);
                    }
                    if (resolveFlush) resolveFlush();
                });
                preloadedFetches.set(audioUrl, controller);
            }
        }
    }

    let isDownloadingPlaylist = false;
    let playlistDownloadController = null;

    function showDownloadToast(text, isSuccess = false) {
        const toast = document.getElementById("download-toast");
        const toastText = document.getElementById("download-toast-text");
        if (!toast || !toastText) return;
        if (typeof window !== "undefined" && typeof window.innerWidth === "number" && window.innerWidth > 800) {
            toast.style.display = "none";
            return;
        }

        toastText.textContent = text;
        if (isSuccess) toast.classList.add("success");
        else toast.classList.remove("success");

        toast.style.display = "flex";
    }

    function hideDownloadToast() {
        const toast = document.getElementById("download-toast");
        if (toast) toast.style.display = "none";
    }

    const isSiteUpdating = () => typeof isUpdatingSite !== "undefined" && isUpdatingSite;

    /**
     * Synchronize #btn-download-playlist icons and spin state ('idle' | 'active' | 'done').
     */
    function setDownloadButtonState(state, titleText = null) {
        const btn = document.getElementById("btn-download-playlist");
        const iconIdle = document.getElementById("icon-download-idle");
        const iconActive = document.getElementById("icon-download-active");
        const iconDone = document.getElementById("icon-download-done");

        if (state === "active") {
            if (iconIdle) iconIdle.style.display = "none";
            if (iconDone) iconDone.style.display = "none";
            if (iconActive) {
                iconActive.classList.add("spin-animation");
                iconActive.style.display = "block";
            }
            if (btn) btn.title = titleText || "Cancel playlist download";
        } else if (state === "done") {
            if (iconIdle) iconIdle.style.display = "none";
            if (iconActive) {
                iconActive.classList.remove("spin-animation");
                iconActive.style.display = "none";
            }
            if (iconDone) iconDone.style.display = "block";
            if (btn) btn.title = titleText || "Playlist fully downloaded for offline playback!";
        } else {
            if (iconActive) {
                iconActive.classList.remove("spin-animation");
                iconActive.style.display = "none";
            }
            if (iconDone) iconDone.style.display = "none";
            if (iconIdle) iconIdle.style.display = "block";
            if (btn) btn.title = titleText || "Download playlist for offline playback";
        }
    }
    if (typeof window !== "undefined") {
        window.setDownloadButtonState = setDownloadButtonState;
    }

    async function downloadActivePlaylist() {
        // Cancel toggle
        if (isDownloadingPlaylist) {
            isDownloadingPlaylist = false;
            if (playlistDownloadController) {
                playlistDownloadController.abort();
                playlistDownloadController = null;
            }
            setDownloadButtonState("idle");
            showDownloadToast("Download cancelled");
            setTimeout(hideDownloadToast, 2000);
            return;
        }

        if (typeof window !== 'undefined' && window.cfBlockedUntil && Date.now() < window.cfBlockedUntil) {
            const waitSec = Math.ceil((window.cfBlockedUntil - Date.now()) / 1000);
            setDownloadButtonState("idle", `Rate limited by Cloudflare - retry in ${waitSec}s`);
            showDownloadToast(`Rate limited by Cloudflare - retry in ${waitSec}s`);
            setTimeout(hideDownloadToast, 3000);
            return;
        }

        if (typeof caches === 'undefined') {
            showDownloadToast("Offline storage unavailable");
            setTimeout(hideDownloadToast, 3000);
            return;
        }

        const currentPl = playlistSelect.value;
        const tracks = (allDatabases && allDatabases[currentPl]) || currentPlaylistData || [];
        if (tracks.length === 0) return;

        const btn = document.getElementById("btn-download-playlist");
        isDownloadingPlaylist = true;
        playlistDownloadController = new AbortController();
        const signal = playlistDownloadController.signal;

        setDownloadButtonState("active", `0 / ${tracks.length} - Click to cancel`);

        showDownloadToast(`${currentPl} - 0 / ${tracks.length}`);

        let savedCount = 0;
        let failedCount = 0;
        try {
            const mediaCache = await caches.open('yt-player-media');
            const thumbsCache = await caches.open('yt-player-thumbs');

            const fetchWithRetry = async (url, options = {}, maxRetries = 3) => {
                let delay = 300;
                for (let attempt = 1; attempt <= maxRetries; attempt++) {
                    try {
                        const res = await fetch(url, options);
                        if (res && res.status === 429) {
                            if (typeof window !== 'undefined') window.cfBlockedUntil = Date.now() + 10000;
                            return res;
                        }
                        if (res && (res.ok || res.type === 'opaque' || res.status === 404 || res.status === 410)) return res;
                        if (attempt === maxRetries) return res;
                    } catch (err) {
                        if (options.signal && options.signal.aborted) throw err;
                        if (attempt === maxRetries) return null;
                    }
                    await new Promise(r => setTimeout(r, delay));
                    delay *= 2;
                }
                return null;
            };

            const total = tracks.length;
            const CONCURRENCY = 5;
            const effectiveConcurrency = (typeof window !== 'undefined' && typeof window.isSlowNetwork === 'function' && window.isSlowNetwork()) ? 3 : CONCURRENCY;

            const createConcurrencyPool = (limit) => {
                let active = 0;
                const queue = [];
                const next = () => {
                    while (active < limit && queue.length > 0) {
                        const item = queue.shift();
                        if (signal.aborted || !isDownloadingPlaylist) {
                            item.reject(new Error('Aborted'));
                            continue;
                        }
                        active++;
                        const startTask = async () => {
                            if (typeof window !== 'undefined' && typeof window.waitForInitialAudioFetch === 'function') {
                                await window.waitForInitialAudioFetch(2500);
                            }
                            if (signal.aborted || !isDownloadingPlaylist) {
                                throw new Error('Aborted');
                            }
                            return item.fn();
                        };
                        Promise.resolve()
                            .then(startTask)
                            .then(item.resolve, item.reject)
                            .finally(() => {
                                active--;
                                next();
                            });
                    }
                };
                return (fn) => new Promise((resolve, reject) => {
                    if (signal.aborted || !isDownloadingPlaylist) {
                        reject(new Error('Aborted'));
                        return;
                    }
                    queue.push({ fn, resolve, reject });
                    next();
                });
            };

            const runPooled = createConcurrencyPool(effectiveConcurrency);
            let rateLimited429 = false;

            const handleRateLimit429 = () => {
                if (rateLimited429) return;
                rateLimited429 = true;
                isDownloadingPlaylist = false;
                if (playlistDownloadController) {
                    try { playlistDownloadController.abort(); } catch (_) {}
                }
                setDownloadButtonState("idle", 'Rate limited by Cloudflare - retry in 10s');
                showDownloadToast('Rate limited by Cloudflare - retry in 10s');
                setTimeout(hideDownloadToast, 4000);
            };

            const TOMBSTONE_STORAGE_KEY = 'yt_asset_tombstones_v1';
            const MAX_TOMBSTONE_ENTRIES = 5000;
            const assetTombstones = (() => {
                const set = new Set();
                try {
                    if (typeof localStorage !== 'undefined') {
                        const raw = localStorage.getItem(TOMBSTONE_STORAGE_KEY);
                        if (raw) {
                            const parsed = JSON.parse(raw);
                            if (Array.isArray(parsed)) {
                                for (let i = 0; i < parsed.length; i++) {
                                    if (typeof parsed[i] === 'string' && parsed[i]) set.add(parsed[i]);
                                }
                            }
                        }
                    }
                } catch (_) {}
                return set;
            })();

            const persistTombstones = () => {
                try {
                    if (typeof localStorage !== 'undefined') {
                        localStorage.setItem(TOMBSTONE_STORAGE_KEY, JSON.stringify(Array.from(assetTombstones)));
                    }
                } catch (_) {}
            };

            const isAssetTombstoned = (key) => Boolean(key && assetTombstones.has(key));
            const markAssetTombstone = (key) => {
                if (!key || assetTombstones.has(key)) return;
                if (assetTombstones.size >= MAX_TOMBSTONE_ENTRIES) {
                    const oldest = assetTombstones.values().next().value;
                    if (oldest !== undefined) assetTombstones.delete(oldest);
                }
                assetTombstones.add(key);
                persistTombstones();
            };
            const clearAssetTombstone = (key) => {
                if (!key || !assetTombstones.has(key)) return;
                assetTombstones.delete(key);
                persistTombstones();
            };

            const normalizeThumbKey = (u) => {
                if (!u || typeof u !== 'string') return '';
                const clean = (typeof window !== 'undefined' && typeof window.normalizeThumbUrlKey === 'function')
                    ? window.normalizeThumbUrlKey(u)
                    : u.split('?')[0];
                return `thumb:${clean.split('?')[0]}`;
            };

            const resolveTrackLrcMeta = (track) => {
                if (!track || !track.file_path || !track.id) {
                    return { hasKey: false, lyricsUrl: null, candidates: [], tombKey: null };
                }
                const rawCandidates = (typeof getLyricsCandidates === 'function')
                    ? getLyricsCandidates(track)
                    : ((typeof window !== 'undefined' && typeof window.getLyricsCandidates === 'function')
                        ? window.getLyricsCandidates(track)
                        : []);
                const parts = String(track.file_path || "").replace(/\\/g, '/').split('/').filter(Boolean);
                const lyricsUrl = `${baseUrl}/${encodeURIComponent(parts[0])}/lyrics/${encodeURIComponent(track.id)}.lrc`;
                const candidates = [];
                const seen = new Set();
                const pushUrl = (u) => {
                    const clean = u ? String(u).split('?')[0] : '';
                    if (clean && !seen.has(clean)) {
                        seen.add(clean);
                        candidates.push(clean);
                    }
                };
                pushUrl(lyricsUrl);
                if (Array.isArray(rawCandidates)) {
                    for (let i = 0; i < rawCandidates.length; i++) pushUrl(rawCandidates[i]);
                }
                return {
                    hasKey: true,
                    lyricsUrl,
                    candidates,
                    tombKey: `lrc:${String(track.id)}`
                };
            };

            const isTrackAudioComplete = async (track, cachedRes) => {
                if (!cachedRes) return false;
                if (cachedRes.headers.get('X-Partial-Cached') === 'true' || cachedRes.status === 206) {
                    return false;
                }
                const clHeader = cachedRes.headers.get('Content-Length');
                if (clHeader === '0') return false;
                if (track && track.duration) {
                    const durSec = (typeof parseISODuration === 'function') ? parseISODuration(track.duration) : 0;
                    const len = clHeader ? parseInt(clHeader, 10) : 0;
                    if (durSec > 0 && len > 0 && len < durSec * 4000) {
                        return false;
                    }
                }
                return true;
            };

            const isTrackAudioSatisfied = async (track) => {
                const audioUrl = getAudioUrl(track);
                if (!audioUrl) return true; // Null-asset invariant
                const aTombKey = `audio:${audioUrl.split('?')[0]}`;
                const existingAudio = await mediaCache.match(audioUrl);
                if (await isTrackAudioComplete(track, existingAudio)) {
                    clearAssetTombstone(aTombKey);
                    return true;
                }
                return isAssetTombstoned(aTombKey);
            };

            const isTrackThumbSatisfied = async (track) => {
                const thumbUrl = getThumbUrl(track);
                if (!thumbUrl) return true; // Null-asset invariant
                const tTombKey = normalizeThumbKey(thumbUrl);
                const cachedThumb = await thumbsCache.match(thumbUrl, { ignoreSearch: true });
                if (cachedThumb) {
                    let isValidThumb = false;
                    if (typeof window !== 'undefined' && typeof window.validateCachedThumbResponse === 'function') {
                        const validBlob = await window.validateCachedThumbResponse(thumbsCache, thumbUrl, cachedThumb);
                        isValidThumb = Boolean(validBlob);
                    } else if (cachedThumb.ok && cachedThumb.status === 200 && cachedThumb.type !== 'opaque' && cachedThumb.headers.get('X-Partial-Cached') !== 'true') {
                        const cLen = cachedThumb.headers.get('Content-Length') ? parseInt(cachedThumb.headers.get('Content-Length'), 10) : 0;
                        const cBuf = await cachedThumb.clone().arrayBuffer();
                        isValidThumb = Boolean(cBuf && cBuf.byteLength > 0 && (cLen === 0 || cBuf.byteLength >= cLen)
                            && (typeof window === 'undefined' || typeof window.isValidImageBytes !== 'function' || window.isValidImageBytes(cBuf)));
                        if (!isValidThumb && typeof thumbsCache.delete === 'function') {
                            await thumbsCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                        }
                    }
                    if (isValidThumb) {
                        clearAssetTombstone(tTombKey);
                        if (typeof window.markTrackThumbCached === 'function') window.markTrackThumbCached(thumbUrl);
                        return true;
                    }
                }
                return isAssetTombstoned(tTombKey);
            };

            const isTrackLrcSatisfied = async (track, precomputedMeta = null) => {
                const meta = precomputedMeta || resolveTrackLrcMeta(track);
                if (!meta.hasKey) return true; // Null-asset invariant
                const cachedMatches = await Promise.all(
                    meta.candidates.map(u => mediaCache.match(u, { ignoreSearch: true }).catch(() => null))
                );
                for (let i = 0; i < meta.candidates.length; i++) {
                    const cachedLrc = cachedMatches[i];
                    if (cachedLrc && cachedLrc.ok && cachedLrc.status === 200 && cachedLrc.headers.get('X-Partial-Cached') !== 'true') {
                        const lrcText = await cachedLrc.clone().text().catch(() => '');
                        if (lrcText && lrcText.trim().length > 0) {
                            clearAssetTombstone(meta.tombKey);
                            if (typeof window !== 'undefined' && typeof window.markTrackLyricsCached === 'function') {
                                window.markTrackLyricsCached(meta.candidates[i]);
                                window.markTrackLyricsCached(meta.lyricsUrl);
                            }
                            return true;
                        }
                    }
                }
                return isAssetTombstoned(meta.tombKey);
            };

            const isTrackCompositeCached = async (track) => {
                const [audioOk, thumbOk, lrcOk] = await Promise.all([
                    isTrackAudioSatisfied(track),
                    isTrackThumbSatisfied(track),
                    isTrackLrcSatisfied(track)
                ]);
                return Boolean(audioOk && thumbOk && lrcOk);
            };

            const downloadTrackAssets = async (track, options = {}) => {
                const audioRetries = options.audioRetries || 3;
                const forceAudioFetch = Boolean(options.forceAudioFetch);
                const audioUrl = getAudioUrl(track);
                const thumbUrl = getThumbUrl(track);
                const lrcMeta = resolveTrackLrcMeta(track);

                const fetchAudioAsset = async () => {
                    if (signal.aborted || !isDownloadingPlaylist) return false;
                    if (!audioUrl) return true; // Null-asset invariant
                    const aTombKey = `audio:${audioUrl.split('?')[0]}`;
                    if (!forceAudioFetch) {
                        const existingAudio = await mediaCache.match(audioUrl);
                        if (await isTrackAudioComplete(track, existingAudio)) {
                            clearAssetTombstone(aTombKey);
                            return true;
                        }
                        if (isAssetTombstoned(aTombKey)) return true;
                    }
                    const fetchUrl = audioUrl.includes('?') ? `${audioUrl}&bypass=true` : `${audioUrl}?bypass=true`;
                    const res = await runPooled(() => fetchWithRetry(fetchUrl, { signal }, audioRetries));
                    if (signal.aborted || !isDownloadingPlaylist) return false;
                    if (res && res.ok) {
                        const reportedLen = res.headers.get('Content-Length') ? parseInt(res.headers.get('Content-Length'), 10) : 0;
                        const buf = await res.arrayBuffer();
                        if (signal.aborted || !isDownloadingPlaylist) return false;
                        if (buf.byteLength === 0 || (reportedLen > 0 && buf.byteLength < reportedLen)) {
                            throw new Error('Truncated audio response');
                        }
                        const contentType = res.headers.get('Content-Type') || (audioUrl.includes('.opus') ? 'audio/ogg; codecs=opus' : (audioUrl.includes('.m4a') ? 'audio/mp4' : 'audio/webm'));
                        const fullRes = new Response(buf, {
                            status: 200,
                            headers: {
                                'Content-Type': contentType,
                                'Content-Length': buf.byteLength.toString(),
                                'X-Partial-Cached': 'false'
                            }
                        });
                        await mediaCache.put(audioUrl, fullRes);
                        clearAssetTombstone(aTombKey);
                        if (typeof window.markTrackAudioCached === 'function') window.markTrackAudioCached(audioUrl);
                        return true;
                    }
                    if (res && res.status === 429) {
                        handleRateLimit429();
                        return false;
                    }
                    if (res && (res.status === 404 || res.status === 410)) {
                        markAssetTombstone(aTombKey);
                        return true;
                    }
                    return false;
                };

                const fetchThumbAsset = async () => {
                    if (signal.aborted || !isDownloadingPlaylist) return false;
                    if (!thumbUrl) return true; // Null-asset invariant
                    if (await isTrackThumbSatisfied(track)) {
                        return true;
                    }
                    const tTombKey = normalizeThumbKey(thumbUrl);
                    const canonKey = (typeof window !== 'undefined' && typeof window.normalizeThumbUrlKey === 'function')
                        ? window.normalizeThumbUrlKey(thumbUrl)
                        : thumbUrl;

                    for (let attempt = 1; attempt <= 2; attempt++) {
                        if (signal.aborted || !isDownloadingPlaylist) return false;
                        const res = await runPooled(() => (
                            (typeof window.fetchAndCacheValidThumb === 'function')
                                ? window.fetchAndCacheValidThumb(null, thumbUrl, signal, track && track.id)
                                : fetchWithRetry(thumbUrl, { signal }, 2).catch(() => null)
                        ));
                        if (signal.aborted || !isDownloadingPlaylist) return false;
                        if (res && res.ok && res.type !== 'opaque') {
                            await thumbsCache.put(thumbUrl, res);
                            clearAssetTombstone(tTombKey);
                            if (typeof window.markTrackThumbCached === 'function') window.markTrackThumbCached(thumbUrl);
                            return true;
                        }
                        const lastStatus = (res && typeof res.status === 'number')
                            ? res.status
                            : ((typeof window !== 'undefined' && window._lastThumbHttpStatusMap && window._lastThumbHttpStatusMap.has(canonKey))
                                ? window._lastThumbHttpStatusMap.get(canonKey)
                                : 0);
                        if (lastStatus === 429) {
                            handleRateLimit429();
                            return false;
                        }
                        if (lastStatus === 404 || lastStatus === 410) {
                            markAssetTombstone(tTombKey);
                            return true;
                        }
                        if (attempt < 2) {
                            await new Promise(r => setTimeout(r, 300 * attempt));
                        }
                    }
                    return false;
                };

                const fetchLyricsAsset = async () => {
                    if (signal.aborted || !isDownloadingPlaylist) return false;
                    if (!lrcMeta.hasKey) return true; // Null-asset invariant
                    if (await isTrackLrcSatisfied(track, lrcMeta)) {
                        return true;
                    }
                    const lyricsUrl = lrcMeta.lyricsUrl;
                    let sawTransientError = false;
                    for (const candUrl of lrcMeta.candidates) {
                        if (signal.aborted || !isDownloadingPlaylist) return false;
                        const res = await runPooled(() => fetchWithRetry(candUrl, { signal }, 2).catch(() => null));
                        if (signal.aborted || !isDownloadingPlaylist) return false;
                        if (res && res.status === 429) {
                            handleRateLimit429();
                            return false;
                        }
                        if (res && res.ok) {
                            const lrcText = await res.clone().text().catch(() => '');
                            if (lrcText && lrcText.trim().length > 0) {
                                await mediaCache.put(lyricsUrl, res.clone());
                                await mediaCache.put(candUrl, res);
                                clearAssetTombstone(lrcMeta.tombKey);
                                if (typeof window !== 'undefined' && typeof window.markTrackLyricsCached === 'function') {
                                    window.markTrackLyricsCached(lyricsUrl);
                                    window.markTrackLyricsCached(candUrl);
                                }
                                return true;
                            }
                            continue;
                        }
                        if (res && (res.status === 404 || res.status === 410)) {
                            continue;
                        }
                        sawTransientError = true;
                    }
                    if (!sawTransientError && lrcMeta.candidates.length > 0) {
                        markAssetTombstone(lrcMeta.tombKey);
                        return true;
                    }
                    return false;
                };

                const [audioOutcome, thumbOutcome, lrcOutcome] = await Promise.allSettled([
                    fetchAudioAsset(),
                    fetchThumbAsset(),
                    fetchLyricsAsset()
                ]);
                return (
                    audioOutcome.status === 'fulfilled' && Boolean(audioOutcome.value)
                    && thumbOutcome.status === 'fulfilled' && Boolean(thumbOutcome.value)
                    && lrcOutcome.status === 'fulfilled' && Boolean(lrcOutcome.value)
                );
            };

            const updateDownloadProgressUI = () => {
                if (rateLimited429) return;
                const titleText = failedCount > 0 
                    ? `${savedCount} / ${total} (${failedCount} failed) - Click to cancel`
                    : `${savedCount} / ${total} - Click to cancel`;
                if (btn) btn.title = titleText;
                const toastText = failedCount > 0 
                    ? `${currentPl} - ${savedCount} / ${total} (${failedCount} failed)`
                    : `${currentPl} - ${savedCount} / ${total}`;
                showDownloadToast(toastText);
            };

            const runTrackBatchPool = async (trackList, onTrackDone, options = {}) => {
                let nextIdx = 0;
                const workerCount = Math.min(CONCURRENCY, trackList.length);
                const trackWorker = async () => {
                    while (nextIdx < trackList.length && !signal.aborted && isDownloadingPlaylist) {
                        const track = trackList[nextIdx++];
                        if (!track) continue;
                        const trackSuccess = await downloadTrackAssets(track, options);
                        if (signal.aborted || !isDownloadingPlaylist) break;
                        onTrackDone(trackSuccess);
                    }
                };
                await Promise.allSettled(Array.from({ length: workerCount }, trackWorker));
            };

            await runTrackBatchPool(tracks, (trackSuccess) => {
                if (trackSuccess) {
                    savedCount++;
                } else {
                    failedCount++;
                }
                updateDownloadProgressUI();
            }, { audioRetries: 3, forceAudioFetch: false });

            if (!signal.aborted && !rateLimited429 && isDownloadingPlaylist) {
                if (btn) btn.title = `Verifying ${currentPl} offline storage...`;
                showDownloadToast(`Verifying ${currentPl} offline storage...`);
                let verifiedCount = 0;
                const missingTracks = [];
                for (const t of tracks) {
                    if (await isTrackCompositeCached(t)) {
                        verifiedCount++;
                    } else {
                        missingTracks.push(t);
                    }
                }

                // Automatic parallel delta retry pass: hydrates ONLY missing/invalid sub-resources (Audio / Thumbnail / LRC)
                if (missingTracks.length > 0 && !signal.aborted && !rateLimited429 && isDownloadingPlaylist) {
                    if (btn) btn.title = `Retrying ${missingTracks.length} incomplete tracks...`;
                    showDownloadToast(`Retrying ${missingTracks.length} incomplete tracks...`);
                    await runTrackBatchPool(missingTracks, (retrySuccess) => {
                        if (retrySuccess) {
                            savedCount++;
                        }
                    }, { audioRetries: 2, forceAudioFetch: false });

                    verifiedCount = 0;
                    for (const t of tracks) {
                        if (await isTrackCompositeCached(t)) {
                            verifiedCount++;
                        }
                    }
                }

                if (!signal.aborted && !rateLimited429 && isDownloadingPlaylist) {
                    if (verifiedCount === total) {
                        setDownloadButtonState("done", `${currentPl} verified (${verifiedCount}/${total} saved offline)`);
                        showDownloadToast(`[OK] ${currentPl} verified (${verifiedCount}/${total} saved offline)`, true);
                    } else if (verifiedCount > 0) {
                        const missingCount = total - verifiedCount;
                        setDownloadButtonState("idle", `${currentPl} incomplete (${verifiedCount}/${total} verified, ${missingCount} missing assets)`);
                        showDownloadToast(`${currentPl} incomplete (${verifiedCount}/${total} verified, ${missingCount} missing)`);
                    } else {
                        setDownloadButtonState("idle", `${currentPl} download failed (0/${total} saved)`);
                        showDownloadToast(`${currentPl} download failed (0/${total} saved)`);
                    }
                    if (typeof refreshCachedAudioUrls === 'function') {
                        refreshCachedAudioUrls();
                    }
                    if (typeof refreshCachedThumbUrls === 'function') {
                        refreshCachedThumbUrls().then(() => {
                            if (typeof window.syncCachedThumbUI === 'function') {
                                window.syncCachedThumbUI();
                            }
                        });
                    }

                    setTimeout(() => {
                        if (!isSiteUpdating()) setDownloadButtonState("idle");
                        hideDownloadToast();
                    }, 3500);
                }
            }
        } catch (e) {
            if (!signal.aborted) {
                console.warn("Playlist download failed:", e);
                showDownloadToast("Playlist download failed");
                setTimeout(hideDownloadToast, 3000);
            }
            if (!isSiteUpdating()) setDownloadButtonState("idle");
        } finally {
            isDownloadingPlaylist = false;
            if (savedCount > 0 && typeof refreshCachedAudioUrls === 'function') {
                refreshCachedAudioUrls();
            }
            const iconActiveEl = document.getElementById("icon-download-active");
            if (iconActiveEl && !isSiteUpdating()) {
                iconActiveEl.classList.remove("spin-animation");
            }
        }
    }

    async function downloadSingleTrack(playlist, index) {
        if (!window.caches) return;
        const tracks = (allDatabases && allDatabases[playlist]) || (playlist === (playlistSelect && playlistSelect.value) ? currentPlaylistData : null) || [];
        const track = tracks[index];
        if (!track) return;

        if (typeof window !== 'undefined' && window.cfBlockedUntil && Date.now() < window.cfBlockedUntil) {
            const waitSec = Math.ceil((window.cfBlockedUntil - Date.now()) / 1000);
            showDownloadToast(`Rate limited by Cloudflare - retry in ${waitSec}s`);
            setTimeout(hideDownloadToast, 3000);
            return;
        }

        const audioUrl = getAudioUrl(track);
        const thumbUrl = getThumbUrl(track);
        const downloadKey = audioUrl;

        window.activeDownloadAbortControllers = window.activeDownloadAbortControllers || new Map();

        // If currently downloading (in-flight): cancel the download
        if (window.activeDownloadAbortControllers.has(downloadKey)) {
            const existingCtrl = window.activeDownloadAbortControllers.get(downloadKey);
            window.activeDownloadAbortControllers.delete(downloadKey);
            if (existingCtrl) {
                existingCtrl.abort();
            }
            showDownloadToast(`Cancelled download: ${track.title || 'track'}`);
            setTimeout(hideDownloadToast, 3000);
            return { cancelled: true };
        }

        let abortController = null;
        try {
            const mediaCache = await caches.open('yt-player-media');
            const thumbsCache = (!thumbsDisabled && typeof caches !== 'undefined') ? await caches.open('yt-player-thumbs') : null;

            // 1. Audio Cache
            const existingAudio = await mediaCache.match(audioUrl);
            let isPartial = existingAudio && (existingAudio.headers.get('X-Partial-Cached') === 'true' || existingAudio.status === 206);
            if (existingAudio && !isPartial && track.duration) {
                const durSec = (typeof parseISODuration === 'function') ? parseISODuration(track.duration) : 0;
                const len = existingAudio.headers.get('Content-Length') ? parseInt(existingAudio.headers.get('Content-Length'), 10) : 0;
                if (durSec > 0 && len > 0 && len < durSec * 4000) {
                    isPartial = true;
                }
            }

            // De-confirmation rule: If download is already done, don't do anything
            if (existingAudio && !isPartial) {
                return { alreadyDownloaded: true };
            }

            abortController = new AbortController();
            window.activeDownloadAbortControllers.set(downloadKey, abortController);

            showDownloadToast(`Downloading: ${track.title || 'track'}...`);

            if (!existingAudio || isPartial) {
                const fetchUrl = audioUrl.includes('?') ? `${audioUrl}&bypass=true` : `${audioUrl}?bypass=true`;
                const res = await fetch(fetchUrl, { signal: abortController.signal });
                if (res && res.status === 429) {
                    if (typeof window !== 'undefined') window.cfBlockedUntil = Date.now() + 10000;
                    showDownloadToast("Rate limited by Cloudflare - retry in 10s");
                    setTimeout(hideDownloadToast, 3000);
                    return;
                }
                if (res && res.ok) {
                    const reportedLen = res.headers.get('Content-Length') ? parseInt(res.headers.get('Content-Length'), 10) : 0;
                    const buf = await res.arrayBuffer();
                    if (buf.byteLength === 0 || (reportedLen > 0 && buf.byteLength < reportedLen)) {
                        throw new Error("Truncated audio download");
                    }
                    const contentType = res.headers.get('Content-Type') || (audioUrl.includes('.opus') ? 'audio/ogg; codecs=opus' : (audioUrl.includes('.m4a') ? 'audio/mp4' : 'audio/webm'));
                    const fullRes = new Response(buf, {
                        status: 200,
                        headers: {
                            'Content-Type': contentType,
                            'Content-Length': buf.byteLength.toString(),
                            'X-Partial-Cached': 'false'
                        }
                    });
                    await mediaCache.put(audioUrl, fullRes);
                    if (typeof window.markTrackAudioCached === 'function') window.markTrackAudioCached(audioUrl);
                } else {
                    throw new Error("Audio fetch failed");
                }
            }

            // 2. Thumbnail Cache (only when thumbnails are enabled; verified full bytes, aborted immediately if thumbsDisabled toggles)
            if (!thumbsDisabled && thumbsCache && thumbUrl && !(await thumbsCache.match(thumbUrl, { ignoreSearch: true }))) {
                const tRes = (typeof window.fetchAndCacheValidThumb === 'function')
                    ? await window.fetchAndCacheValidThumb(null, thumbUrl, abortController.signal, track && track.id)
                    : await fetch(thumbUrl, { signal: abortController.signal }).catch(() => {});
                if (!thumbsDisabled && tRes && tRes.ok && tRes.type !== 'opaque') {
                    await thumbsCache.put(thumbUrl, tRes);
                    if (typeof window.markTrackThumbCached === 'function') window.markTrackThumbCached(thumbUrl);
                } else if (thumbsDisabled && typeof thumbsCache.delete === 'function') {
                    await thumbsCache.delete(thumbUrl, { ignoreSearch: true }).catch(() => {});
                }
            }

            // 3. Lyrics Cache (audio-only swipe download when thumbs are disabled)
            if (!thumbsDisabled && track.file_path && track.id) {
                const candidates = (typeof getLyricsCandidates === 'function')
                    ? getLyricsCandidates(track)
                    : ((typeof window !== 'undefined' && typeof window.getLyricsCandidates === 'function')
                        ? window.getLyricsCandidates(track)
                        : []);
                const parts = (track.file_path || "").replace(/\\/g, '/').split('/').filter(Boolean);
                const lyricsUrl = `${baseUrl}/${encodeURIComponent(parts[0])}/lyrics/${encodeURIComponent(track.id)}.lrc`;
                if (!candidates.includes(lyricsUrl)) candidates.unshift(lyricsUrl);
                for (const candUrl of candidates) {
                    if (!(await mediaCache.match(candUrl, { ignoreSearch: true }))) {
                        const lRes = await fetch(candUrl, { signal: abortController.signal }).catch(() => {});
                        if (lRes && lRes.ok) {
                            await mediaCache.put(lyricsUrl, lRes.clone());
                            await mediaCache.put(candUrl, lRes);
                            if (typeof window !== 'undefined' && typeof window.markTrackLyricsCached === 'function') {
                                window.markTrackLyricsCached(lyricsUrl);
                                window.markTrackLyricsCached(candUrl);
                            }
                            break;
                        }
                    } else {
                        break;
                    }
                }
            }

            if (typeof refreshCachedAudioUrls === 'function') {
                refreshCachedAudioUrls();
            }

            showDownloadToast(`[OK] Saved offline: ${track.title || 'track'}`, true);
            setTimeout(hideDownloadToast, 3000);
        } catch (e) {
            if (e && (e.name === 'AbortError' || (abortController && abortController.signal && abortController.signal.aborted))) {
                try {
                    const mediaCache = await caches.open('yt-player-media');
                    await mediaCache.delete(audioUrl);
                } catch (_) {}
                return { cancelled: true };
            }
            showDownloadToast(`Download failed: ${track.title || 'track'}`);
            setTimeout(hideDownloadToast, 3000);
        } finally {
            if (abortController && window.activeDownloadAbortControllers && window.activeDownloadAbortControllers.get(downloadKey) === abortController) {
                window.activeDownloadAbortControllers.delete(downloadKey);
            }
        }
    }

    function saveLastPlayedState(forcedPosition = null) {
        try {
            const targetPlaylist = queueBasePlaylist || globalActivePlaylist || (typeof playlistSelect !== 'undefined' ? playlistSelect.value : null);
            if (!targetPlaylist) return;

            let track = null;
            if (allDatabases[targetPlaylist] && globalActiveOriginalIndex >= 0 && allDatabases[targetPlaylist][globalActiveOriginalIndex]) {
                track = allDatabases[targetPlaylist][globalActiveOriginalIndex];
            } else if (currentPlaylistData && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                track = currentPlaylistData[globalActiveOriginalIndex];
            } else if (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackSnapshot) {
                track = window._stagedLastPlayedTrack.trackSnapshot;
            }

            if (!track || !track.id) return;

            let pos = (forcedPosition !== null && typeof forcedPosition === 'number') 
                ? forcedPosition 
                : (typeof audioPlayer !== 'undefined' && audioPlayer ? (audioPlayer.currentTime || 0) : 0);
            
            let totalDur = 0;
            if (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.duration && !isNaN(audioPlayer.duration) && audioPlayer.duration > 0) {
                totalDur = audioPlayer.duration;
            } else if (track.duration) {
                totalDur = typeof parseISODuration === 'function' ? parseISODuration(track.duration) : 0;
            }

            // If track played to completion or near completion (within 1.5s), reset playhead to 0
            if (totalDur > 0 && pos >= totalDur - 1.5) {
                pos = 0;
            } else {
                pos = 0;
            }

            const payload = {
                playlist: targetPlaylist,
                trackId: track.id,
                originalIndex: globalActiveOriginalIndex >= 0 ? globalActiveOriginalIndex : 0,
                queueIndex: queueIndex >= 0 ? queueIndex : (globalActiveOriginalIndex >= 0 ? globalActiveOriginalIndex : 0),
                currentTime: 0,
                duration: totalDur,
                trackSnapshot: {
                    id: track.id,
                    title: track.title || '',
                    channel: track.channel || '',
                    file_path: track.file_path || '',
                    thumbnail_path: track.thumbnail_path || (track.id && targetPlaylist ? `${targetPlaylist}/thumbnails/${track.id}.webp` : ''),
                    duration: track.duration || '',
                    color: track.color || ''
                },
                shuffleMode: typeof shuffleMode === 'number' ? shuffleMode : 0,
                repeatMode: typeof repeatMode === 'number' ? repeatMode : 0,
                timestamp: Date.now()
            };

            // Steady-state storage churn elimination: skip invariant writes during playback
            const currentSignature = `${targetPlaylist}:${track.id}:${globalActiveOriginalIndex}:${queueIndex}:${typeof shuffleMode === 'number' ? shuffleMode : 0}:${typeof repeatMode === 'number' ? repeatMode : 0}`;
            if (forcedPosition === null && window._lastSavedSignature === currentSignature) {
                return;
            }
            window._lastSavedSignature = currentSignature;

            if (typeof localStorage !== 'undefined' && localStorage) {
                localStorage.setItem('yt_last_played', JSON.stringify(payload));
            }
            if (typeof saveLastPlayedToIDB === 'function') {
                saveLastPlayedToIDB(payload).catch(() => {});
            }
            window._stagedLastPlayedTrack = payload;
        } catch (e) {
            // Silently tolerate storage errors
        }
    }

    function loadLastPlayedState() {
        try {
            if (typeof localStorage !== 'undefined' && localStorage) {
                const val = localStorage.getItem('yt_last_played');
                if (val) {
                    const parsed = JSON.parse(val);
                    if (parsed && parsed.trackId && parsed.trackSnapshot && parsed.playlist) {
                        return parsed;
                    }
                }
            }
        } catch (e) {}
        return null;
    }

    function restoreLastPlayedTrack(lastPlayed) {
        if (!lastPlayed || !lastPlayed.trackId || !lastPlayed.trackSnapshot || !lastPlayed.playlist) return;
        window._stagedLastPlayedTrack = lastPlayed;
        window._stagedLastPlayedTrackScrolled = false;
        globalActivePlaylist = lastPlayed.playlist;
        const parsedOrig = parseInt(lastPlayed.originalIndex, 10);
        globalActiveOriginalIndex = (!isNaN(parsedOrig) && parsedOrig >= 0) ? parsedOrig : ((typeof lastPlayed.originalIndex === 'number' && lastPlayed.originalIndex >= 0) ? lastPlayed.originalIndex : 0);
        const parsedQueue = parseInt(lastPlayed.queueIndex, 10);
        queueIndex = (!isNaN(parsedQueue) && parsedQueue >= 0) ? parsedQueue : globalActiveOriginalIndex;
        queueBasePlaylist = lastPlayed.playlist;
        playQueue = [globalActiveOriginalIndex];
        playQueueFrontier = -1;
        window.wasPausedByUser = true;
        window._wasExternallyInterrupted = false;
        const resumePos = 0;
        if (typeof setPlayUI === 'function') {
            setPlayUI(false);
        }
        if (playbackHistory.length === 0) {
            playbackHistory.push({ playlist: lastPlayed.playlist, index: globalActiveOriginalIndex });
            playbackHistoryIndex = 0;
        }
        window._coldStartPassiveHydration = true;
        window._pendingOnlineAutoResume = (typeof navigator === 'undefined' || navigator.onLine === false);
        executePlayback(true, false, false, resumePos);
    }

    window.saveLastPlayedState = saveLastPlayedState;
    window.loadLastPlayedState = loadLastPlayedState;
    window.restoreLastPlayedTrack = restoreLastPlayedTrack;
    window.downloadSingleTrack = downloadSingleTrack;
