    // Environment Feature Checks
    var hasMediaSession = 'mediaSession' in navigator;
    var hasTouch = 'ontouchstart' in window || (navigator.maxTouchPoints > 0);
    var isMobileDevice = /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent);
    var isMobileClient = function () {
        return Boolean(
            (typeof isMobileDevice !== 'undefined' && isMobileDevice) ||
            (typeof window !== 'undefined' && typeof window.innerWidth === 'number' && window.innerWidth <= 800)
        );
    };

    const GOOGLE_SANS_FONT_URL = 'assets/fonts/GoogleSansFlex-Latin.woff2';
    async function loadGoogleSansFont() {
        if (typeof window === 'undefined' || typeof FontFace === 'undefined' || typeof document === 'undefined') return false;
        if (window._googleSansLoaded) return true;
        if (window._googleSansLoadPromise) return window._googleSansLoadPromise;
        window._googleSansLoadPromise = (async () => {
            try {
                const face = new FontFace(
                    'Google Sans Flex',
                    `url('${GOOGLE_SANS_FONT_URL}') format('woff2')`,
                    { style: 'normal', weight: '100 1000', display: 'swap' }
                );
                const loaded = await face.load();
                if (document.fonts && typeof document.fonts.add === 'function') {
                    document.fonts.add(loaded);
                }
                window._googleSansLoaded = true;
                if (document.documentElement) {
                    document.documentElement.classList.add('use-google-sans');
                }
                return true;
            } catch (_) {
                window._googleSansLoadPromise = null;
                return false;
            }
        })();
        return window._googleSansLoadPromise;
    }

    function getNetworkSpeedProfile(measuredSample) {
        const conn = (typeof navigator !== 'undefined')
            ? (navigator.connection || navigator.mozConnection || navigator.webkitConnection)
            : null;
        const saveData = Boolean(conn && conn.saveData === true);
        const effectiveType = (conn && typeof conn.effectiveType === 'string') ? conn.effectiveType : '';
        const downlink = (conn && typeof conn.downlink === 'number' && conn.downlink > 0) ? conn.downlink : 0;

        let bestMbps = 0;
        if (typeof performance !== 'undefined' && typeof performance.getEntriesByType === 'function') {
            const entries = []
                .concat(performance.getEntriesByType('resource') || [])
                .concat(performance.getEntriesByType('navigation') || []);
            for (let i = 0; i < entries.length; i++) {
                const e = entries[i];
                const bytes = (e && typeof e.transferSize === 'number') ? e.transferSize : 0;
                const durMs = (e && e.responseEnd && e.responseStart && e.responseEnd >= e.responseStart)
                    ? Math.max(0.5, e.responseEnd - e.responseStart)
                    : 0;
                if (bytes >= 8192 && durMs > 0) {
                    const mbps = (bytes * 8) / (durMs * 1000);
                    if (mbps > bestMbps) bestMbps = mbps;
                }
            }
        }
        if (bestMbps === 0 && measuredSample && measuredSample.bytes >= 8192 && measuredSample.durationMs > 0) {
            bestMbps = (measuredSample.bytes * 8) / (measuredSample.durationMs * 1000);
        }

        const isSlowType = (effectiveType === 'slow-2g' || effectiveType === '2g' || effectiveType === '3g');
        const isSlowDownlink = (downlink > 0 && downlink < 10);
        const isSlowMeasured = (bestMbps > 0 && bestMbps <= 10);
        const isSlow = Boolean(saveData || isSlowType || isSlowDownlink || (downlink === 0 && isSlowMeasured));
        return { isSlow, mbps: bestMbps, saveData, effectiveType, downlink };
    }

    function isSlowNetwork(measuredSample) {
        try {
            return getNetworkSpeedProfile(measuredSample).isSlow;
        } catch (_) {
            return false;
        }
    }

    async function evaluateMobileGoogleSansFont(measuredSample) {
        try {
            if (!isMobileClient()) return loadGoogleSansFont();
            if (typeof window !== 'undefined' && window._googleSansLoaded) return true;
            if (typeof caches !== 'undefined') {
                try {
                    const cached = await caches.match(GOOGLE_SANS_FONT_URL, { ignoreSearch: true });
                    if (cached && cached.ok) return loadGoogleSansFont();
                } catch (_) {}
            }
            if (typeof navigator !== 'undefined' && navigator.onLine === false) return false;
            const profile = getNetworkSpeedProfile(measuredSample);
            if (profile.saveData || profile.effectiveType === 'slow-2g' || profile.effectiveType === '2g' || profile.effectiveType === '3g') {
                return false;
            }
            if (profile.downlink > 0 && profile.downlink < 10) {
                return false;
            }
            const bestMbps = profile.mbps;
            if (bestMbps > 10) {
                return loadGoogleSansFont();
            }
            return false;
        } catch (_) {
            return false;
        }
    }

    if (typeof window !== 'undefined') {
        window.isMobileClient = isMobileClient;
        window.getNetworkSpeedProfile = getNetworkSpeedProfile;
        window.isSlowNetwork = isSlowNetwork;
        window.loadGoogleSansFont = loadGoogleSansFont;
        window.evaluateMobileGoogleSansFont = evaluateMobileGoogleSansFont;
        if (!isMobileClient()) {
            loadGoogleSansFont();
        }
    }

    const ALL_PLAYLISTS = ["Gym", "Driving", "Songs"];
    let allDatabases = {
        Gym: null,
        Driving: null,
        Songs: null
    };
    let currentPlaylistData = [];
    let filteredIndices = []; // Stores objects { playlist, index }
    let selectedSearchIndex = -1;
    
    let playQueue = [];     
    let queueIndex = -1;    
    let queueBasePlaylist = null;
    let globalActiveOriginalIndex = -1; 
    let globalActivePlaylist = null;
    let lastUserScrollTime = 0;
    
    let shuffleMode = 0;
    let repeatMode = 0; 
    let autoplayEnabled = true; 
    
    const dominantColorCache = new Map();

    let isSeeking = false;
    let crossShuffleHistory = [];
    let crossShufflePos = -1;
    let crossShuffleFrontier = -1;
    let playQueueFrontier = -1;
    let playbackHistory = [];
    let playbackHistoryIndex = -1;
    
    // Lyrics State
    window.lyricsActive = false;
    let currentLyrics = []; // Array of { time: float, text: string }
    let currentLyricsIsUnsynced = false;
    let fetchingLyrics = false;
    
    // UI Throttling & Queue Management
    let lastRenderTime = -1;
    let searchDebounceTimer = null;
    let errorSkipTimer = null;
    let thumbsDisabled = isMobileDevice;
    let currentPlaybackSequence = 0;
    window.wasPausedByUser = true;
    window.wasPlayingBeforeCall = false;
    window._wasExternallyInterrupted = false;
    window.lastCallEndTime = 0;
    window.isCallActive = false;
    window.isBtDisconnected = false;
    // Temporary flag: route Mode 2 call and external-video interrupts through honest pause
    // while keeping playbackMode in 'mode2' and resuming normally once the interrupt ends.
    window.mode2HonestInterruptPause = true;
    window._extInterruptAnchorDeferUntil = 0;
    window._extInterruptAnchorAwaitingForeground = false;
    window.mediaSessionDestroyed = false;
    window.isPlaybackUiIdle = false;
    const preloadedFetches = new Map(); // audioUrl -> Promise

    // Virtual Scroller state
    const ITEM_HEIGHT = 48;
    let lastStartIndex = -1;
    let lastEndIndex = -1;
    let isRendering = false;
    let poolInitialized = false;

    // Settings State & Persistence
    function getStoredSetting(key, defaultValue) {
        try {
            if (typeof localStorage !== 'undefined' && localStorage !== null) {
                const val = localStorage.getItem(key);
                return (val !== null && val !== '') ? val : defaultValue;
            }
        } catch (e) {
            // Fallback if localStorage is restricted or throws
        }
        return defaultValue;
    }

    function setStoredSetting(key, value) {
        try {
            if (typeof localStorage !== 'undefined' && localStorage !== null) {
                localStorage.setItem(key, value);
            }
        } catch (e) {
            // Silently fail if localStorage is restricted
        }
    }

    window.getStoredSetting = getStoredSetting;
    window.setStoredSetting = setStoredSetting;

    // Post-call quarantine: car BT head units blast rogue AVRCP PLAY within
    // ~2.5s of hangup even if paused before the call. Single helper so the
    // window lives in one place (rogue-vs-drawer-tap are identical bare
    // ACTION_PLAY, so wall-clock gating is unavoidable).
    window.isPostCallQuarantine = function() {
        return (typeof window.lastCallEndTime === 'number' && Date.now() - window.lastCallEndTime < 2500 && window.wasPlayingBeforeCall === false);
    };

    // Mode 2 doctrine: playbackState is ALWAYS 'playing' while paused so the
    // OS never strips the card (pin comes from declared state + live anchor).
    // Mode 1 declares honestly; Mode 2 pins 'playing' unless Bluetooth disconnected
    // or paused mid-interrupt under mode2HonestInterruptPause. Single choke-point for all pause paths.
    window.declaredPausedState = function() {
        const isHonestMode2Interrupt = Boolean(
            window.mode2HonestInterruptPause &&
            window._wasExternallyInterrupted &&
            !window.wasPausedByUser
        );
        return (window.playbackMode === 'mode2' && !window.isBtDisconnected && !isHonestMode2Interrupt)
            ? 'playing'
            : 'paused';
    };

    window.playbackMode = 'mode1';
    var _playbackModeVal = 'mode1';

    try {
        Object.defineProperty(window, 'playbackMode', {
            get: function() {
                const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
                return isMobile ? _playbackModeVal : 'mode1';
            },
            set: function(val) {
                const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
                _playbackModeVal = (isMobile && val === 'mode2') ? 'mode2' : 'mode1';
            },
            configurable: true,
            enumerable: true
        });
    } catch (e) {}
    window.btTimeoutMins = getStoredSetting('yt_bt_timeout_mins', '3');
    window.btSleepTimer = null;
    window.cachedAudioUrlSet = new Set();
    window.cachedAudioFilePaths = new Set();
    window.cachedLyricsRawUrlMap = new Map();
    window._mediaCacheKeysIndexed = false;
    window.cachedThumbUrlSet = new Set();
    window.cachedThumbFilePaths = new Set();
    window.enqueuedTrackKeys = new Set();

    function isShuffleDownloadedOnly() {
        const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
        if (!isMobile) return false;
        const stored = (typeof window.getStoredSetting === 'function')
            ? window.getStoredSetting('yt_shuffle_downloaded_only', 'false')
            : ((typeof localStorage !== 'undefined' && localStorage.getItem('yt_shuffle_downloaded_only')) || 'false');
        return stored === 'true' || stored === true;
    }
    window.isShuffleDownloadedOnly = isShuffleDownloadedOnly;

    const SHUFFLE_STATE_STORAGE_KEY = 'yt_shuffle_state_v1';
    const SHUFFLE_RECENT_LIMIT = 25;
    let _shuffleStateCache = null;
    const _cryptoRandomBuffer = (typeof Uint32Array !== 'undefined') ? new Uint32Array(1) : null;

    function getCanonicalTrackId(track, playlist = '', index = -1) {
        if (track && typeof track === 'object') {
            if (typeof track.id === 'string' && track.id.trim()) return track.id.trim();
            if (track.id != null && String(track.id).trim()) return String(track.id).trim();
            if (typeof track.file_path === 'string' && track.file_path.trim()) return track.file_path.trim();
        } else if (typeof track === 'string' && track.trim()) {
            return track.trim();
        }
        return `${playlist || ''}:${index}`;
    }
    window.getCanonicalTrackId = getCanonicalTrackId;

    function getSecureRandomInt(maxExclusive) {
        if (maxExclusive <= 1) return 0;
        if (_cryptoRandomBuffer && typeof window !== 'undefined' && window.crypto && typeof window.crypto.getRandomValues === 'function') {
            const limit = Math.floor(0x100000000 / maxExclusive) * maxExclusive;
            let r;
            do {
                window.crypto.getRandomValues(_cryptoRandomBuffer);
                r = _cryptoRandomBuffer[0];
            } while (r >= limit);
            return r % maxExclusive;
        }
        return Math.floor(Math.random() * maxExclusive);
    }
    window.getSecureRandomInt = getSecureRandomInt;

    function cryptoShuffleArray(arr, startIdx = 0, endIdx = -1) {
        if (!Array.isArray(arr) || arr.length <= 1) return arr;
        const start = Math.max(0, startIdx);
        const end = (endIdx >= 0 && endIdx < arr.length) ? endIdx : (arr.length - 1);
        for (let i = end; i > start; i--) {
            const j = start + getSecureRandomInt(i - start + 1);
            const tmp = arr[i];
            arr[i] = arr[j];
            arr[j] = tmp;
        }
        return arr;
    }
    window.cryptoShuffleArray = cryptoShuffleArray;

    function loadShuffleState() {
        if (_shuffleStateCache) return _shuffleStateCache;
        const blank = { v: 1, recent: [], scopes: {} };
        try {
            if (typeof localStorage !== 'undefined' && localStorage !== null) {
                const raw = localStorage.getItem(SHUFFLE_STATE_STORAGE_KEY);
                if (raw) {
                    const parsed = JSON.parse(raw);
                    if (parsed && typeof parsed === 'object') {
                        blank.recent = Array.isArray(parsed.recent) ? parsed.recent.filter(Boolean).slice(-SHUFFLE_RECENT_LIMIT) : [];
                        if (parsed.scopes && typeof parsed.scopes === 'object') {
                            for (const [k, sc] of Object.entries(parsed.scopes)) {
                                if (sc && typeof sc === 'object') {
                                    blank.scopes[k] = {
                                        played: Array.isArray(sc.played) ? Array.from(new Set(sc.played.filter(Boolean))) : [],
                                        deck: Array.isArray(sc.deck) ? Array.from(new Set(sc.deck.filter(Boolean))) : []
                                    };
                                }
                            }
                        }
                    }
                }
            }
        } catch (e) {}
        _shuffleStateCache = blank;
        return _shuffleStateCache;
    }

    function persistShuffleState() {
        if (!_shuffleStateCache) return;
        try {
            if (typeof localStorage !== 'undefined' && localStorage !== null) {
                localStorage.setItem(SHUFFLE_STATE_STORAGE_KEY, JSON.stringify(_shuffleStateCache));
            }
        } catch (e) {}
    }

    function ensureShuffleScope(scopeKey) {
        const st = loadShuffleState();
        if (!st.scopes[scopeKey]) {
            st.scopes[scopeKey] = { played: [], deck: [] };
        }
        return st.scopes[scopeKey];
    }

    function getShuffleScopeKey(mode, playlist) {
        if (mode === 1) return 'cross';
        if (mode === 2 && playlist) return 'pl:' + playlist;
        return null;
    }
    window.getShuffleScopeKey = getShuffleScopeKey;

    function getShuffleScopePlayedSet(scopeKey) {
        if (!scopeKey) return new Set();
        const sc = ensureShuffleScope(scopeKey);
        return new Set(sc.played);
    }
    window.getShuffleScopePlayedSet = getShuffleScopePlayedSet;

    function getShuffleScopeSavedDeck(scopeKey) {
        if (!scopeKey) return [];
        const sc = ensureShuffleScope(scopeKey);
        return sc.deck.slice();
    }
    window.getShuffleScopeSavedDeck = getShuffleScopeSavedDeck;

    function setShuffleScopeSavedDeck(scopeKey, idList) {
        if (!scopeKey || !Array.isArray(idList)) return;
        const sc = ensureShuffleScope(scopeKey);
        const deduped = [];
        const seen = new Set();
        for (let i = 0; i < idList.length; i++) {
            const id = idList[i];
            if (id && !seen.has(id)) {
                seen.add(id);
                deduped.push(id);
            }
        }
        if (sc.deck.length === deduped.length) {
            let same = true;
            for (let i = 0; i < deduped.length; i++) {
                if (sc.deck[i] !== deduped[i]) {
                    same = false;
                    break;
                }
            }
            if (same) return;
        }
        sc.deck = deduped;
        persistShuffleState();
    }
    window.setShuffleScopeSavedDeck = setShuffleScopeSavedDeck;

    function getShuffleRecentIds() {
        return loadShuffleState().recent.slice();
    }
    window.getShuffleRecentIds = getShuffleRecentIds;

    function recordShuffleTrackPlayed(trackOrId, playlist = '', mode = 0, includeRecent = true) {
        const id = getCanonicalTrackId(trackOrId, playlist, -1);
        if (!id || id === ':-1' || id.endsWith(':-1')) return;
        const st = loadShuffleState();
        let dirty = false;

        if (includeRecent) {
            const lastRecent = st.recent.length > 0 ? st.recent[st.recent.length - 1] : null;
            if (lastRecent !== id) {
                st.recent = st.recent.filter(x => x !== id);
                st.recent.push(id);
                if (st.recent.length > SHUFFLE_RECENT_LIMIT) {
                    st.recent.splice(0, st.recent.length - SHUFFLE_RECENT_LIMIT);
                }
                dirty = true;
            }
        }

        if (mode === 1 || mode === 2) {
            const keysToUpdate = ['cross'];
            if (playlist) keysToUpdate.push('pl:' + playlist);
            for (let k = 0; k < keysToUpdate.length; k++) {
                const sc = ensureShuffleScope(keysToUpdate[k]);
                if (!sc.played.includes(id)) {
                    sc.played.push(id);
                    dirty = true;
                }
                const deckIdx = sc.deck.indexOf(id);
                if (deckIdx !== -1) {
                    sc.deck.splice(deckIdx, 1);
                    dirty = true;
                }
            }
        }

        if (dirty) {
            persistShuffleState();
        }
    }
    window.recordShuffleTrackPlayed = recordShuffleTrackPlayed;

    function resetShuffleScopeCycle(scopeKey, currentId = null, resetOnlyIdSet = null) {
        if (!scopeKey) return;
        const sc = ensureShuffleScope(scopeKey);
        if (resetOnlyIdSet instanceof Set) {
            const retained = sc.played.filter(id => id === currentId || !resetOnlyIdSet.has(id));
            if (currentId && !retained.includes(currentId)) {
                retained.push(currentId);
            }
            sc.played = retained;
            sc.deck = sc.deck.filter(id => !resetOnlyIdSet.has(id));
        } else {
            sc.played = currentId ? [currentId] : [];
            sc.deck = [];
        }
        persistShuffleState();
    }
    window.resetShuffleScopeCycle = resetShuffleScopeCycle;

    function orderCandidatesWithRecentCooldown(items, getIdFn, applyCooldown = true) {
        if (!Array.isArray(items) || items.length <= 1) return Array.isArray(items) ? items.slice() : [];
        if (!applyCooldown) {
            return cryptoShuffleArray(items.slice(), 0, items.length - 1);
        }
        const itemIdSet = new Set();
        for (let i = 0; i < items.length; i++) {
            itemIdSet.add(getIdFn(items[i]));
        }
        const eligibleRecent = getShuffleRecentIds().filter(id => itemIdSet.has(id));
        const cooldownCount = Math.min(eligibleRecent.length, Math.floor(items.length / 2));
        if (cooldownCount <= 0) {
            return cryptoShuffleArray(items.slice(), 0, items.length - 1);
        }
        const tailRecentSet = new Set(eligibleRecent.slice(-cooldownCount));
        const cool = [];
        const warm = [];
        for (let i = 0; i < items.length; i++) {
            const id = getIdFn(items[i]);
            if (tailRecentSet.has(id)) {
                warm.push(items[i]);
            } else {
                cool.push(items[i]);
            }
        }
        cryptoShuffleArray(cool, 0, cool.length - 1);
        cryptoShuffleArray(warm, 0, warm.length - 1);
        return cool.concat(warm);
    }
    window.orderCandidatesWithRecentCooldown = orderCandidatesWithRecentCooldown;

    function resolveCanonicalCrossEntry(item) {
        if (!item || !item.playlist) return null;
        const db = allDatabases[item.playlist];
        const tr = db && db[item.index];
        return {
            playlist: item.playlist,
            index: item.index,
            track: tr || null,
            id: getCanonicalTrackId(tr, item.playlist, item.index)
        };
    }

    window.rebuildCrossShuffleDeck = function(forceResetIfExhausted = false, requireCachedOverride = false) {
        if (shuffleMode !== 1) return;

        let activeItem = null;
        if (crossShufflePos >= 0 && crossShufflePos < crossShuffleHistory.length && crossShuffleHistory[crossShufflePos]) {
            activeItem = crossShuffleHistory[crossShufflePos];
        } else if (globalActivePlaylist && globalActiveOriginalIndex >= 0 && allDatabases[globalActivePlaylist] && allDatabases[globalActivePlaylist][globalActiveOriginalIndex]) {
            activeItem = { playlist: globalActivePlaylist, index: globalActiveOriginalIndex };
        } else if (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackId) {
            const stagedId = String(window._stagedLastPlayedTrack.trackId).trim();
            for (const pl of ALL_PLAYLISTS) {
                const db = allDatabases[pl];
                if (db) {
                    const idx = db.findIndex(t => getCanonicalTrackId(t, pl, -1) === stagedId);
                    if (idx !== -1) {
                        activeItem = { playlist: pl, index: idx };
                        break;
                    }
                }
            }
        }

        const activeEntry = activeItem ? resolveCanonicalCrossEntry(activeItem) : null;
        const activeId = activeEntry ? activeEntry.id : null;
        const downloadedOnly = isShuffleDownloadedOnly();
        const requireCached = Boolean(downloadedOnly || requireCachedOverride);

        const uniqueById = new Map();
        const entryPriority = (pl, idx, tr) => {
            if (activeItem && pl === activeItem.playlist && idx === activeItem.index) return 4;
            if (typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr)) return 3;
            if (pl === globalActivePlaylist) return 2;
            return 1;
        };

        let nonDeadCount = 0;
        for (const pl of ALL_PLAYLISTS) {
            const db = allDatabases[pl];
            if (!db) continue;
            for (let i = 0; i < db.length; i++) {
                const tr = db[i];
                if (!tr) continue;
                if (requireCached && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr))) continue;
                if (!tr.is_dead) nonDeadCount++;
            }
        }

        for (const pl of ALL_PLAYLISTS) {
            const db = allDatabases[pl];
            if (!db) continue;
            for (let i = 0; i < db.length; i++) {
                const tr = db[i];
                if (!tr) continue;
                if (nonDeadCount > 0 && tr.is_dead) continue;
                if (requireCached && !(typeof isTrackAudioCached === 'function' && isTrackAudioCached(tr))) continue;
                const id = getCanonicalTrackId(tr, pl, i);
                const score = entryPriority(pl, i, tr);
                const prev = uniqueById.get(id);
                if (!prev || score > prev.score) {
                    uniqueById.set(id, { playlist: pl, index: i, track: tr, id, score });
                }
            }
        }

        const playedSet = getShuffleScopePlayedSet('cross');
        const savedDeckIds = getShuffleScopeSavedDeck('cross');

        const prefix = [];
        const forwardHistory = [];
        const enqueuedTail = [];
        const usedIds = new Set(playedSet);
        if (activeId) usedIds.add(activeId);
        let tailStartIdx = crossShuffleHistory.length;

        if (crossShufflePos >= 0 && crossShuffleHistory.length > 0) {
            for (let i = 0; i <= crossShufflePos && i < crossShuffleHistory.length; i++) {
                const entry = resolveCanonicalCrossEntry(crossShuffleHistory[i]);
                if (entry) {
                    prefix.push(entry);
                    usedIds.add(entry.id);
                }
            }
            crossShufflePos = prefix.length - 1;
            crossShuffleFrontier = Math.max(crossShuffleFrontier, crossShufflePos);

            let idx = crossShufflePos + 1;
            while (idx <= crossShuffleFrontier && idx < crossShuffleHistory.length) {
                const entry = resolveCanonicalCrossEntry(crossShuffleHistory[idx]);
                if (entry) {
                    forwardHistory.push(entry);
                    usedIds.add(entry.id);
                }
                idx++;
            }
            while (idx < crossShuffleHistory.length) {
                const rawItem = crossShuffleHistory[idx];
                const key = rawItem ? `${rawItem.playlist}:${rawItem.index}` : '';
                if (window.enqueuedTrackKeys && window.enqueuedTrackKeys.has(key)) {
                    const entry = resolveCanonicalCrossEntry(rawItem);
                    if (entry && !usedIds.has(entry.id)) {
                        enqueuedTail.push(entry);
                        usedIds.add(entry.id);
                    }
                    idx++;
                } else {
                    break;
                }
            }
            tailStartIdx = idx;
        } else {
            if (activeEntry) {
                prefix.push(activeEntry);
                crossShufflePos = 0;
                crossShuffleFrontier = 0;
            } else {
                crossShufflePos = -1;
                crossShuffleFrontier = -1;
            }
            tailStartIdx = crossShuffleHistory.length;
        }

        const existingTail = [];
        for (let i = tailStartIdx; i < crossShuffleHistory.length; i++) {
            const entry = resolveCanonicalCrossEntry(crossShuffleHistory[i]);
            if (entry && uniqueById.has(entry.id) && !usedIds.has(entry.id)) {
                existingTail.push(uniqueById.get(entry.id));
                usedIds.add(entry.id);
            }
        }

        const newlyDiscovered = [];
        for (const entry of uniqueById.values()) {
            if (!usedIds.has(entry.id)) {
                newlyDiscovered.push(entry);
                usedIds.add(entry.id);
            }
        }

        const chunkInProgress = Boolean(typeof window !== 'undefined' && window._chunkNormalizationInProgress);
        const isMobileCtx = (typeof isMobileClient === 'function')
            ? isMobileClient()
            : (typeof isMobileDevice !== 'undefined' && isMobileDevice);
        const isOnlineCtx = (typeof navigator === 'undefined') ? true : (navigator.onLine !== false);
        const warmFailed = (typeof window !== 'undefined' && window._crossShuffleWarmFailed instanceof Set)
            ? window._crossShuffleWarmFailed
            : null;
        const missingDesktopPlaylists = !isMobileCtx && isOnlineCtx && ALL_PLAYLISTS.some(pl => !allDatabases[pl] && !(warmFailed && warmFailed.has(pl)));
        const isPartialLoad = Boolean(chunkInProgress || missingDesktopPlaylists);
        const wasPartialLoad = Boolean(typeof window !== 'undefined' && window._crossShuffleNeedsFullMix);

        let unplayedTail = [];
        if (existingTail.length === 0 || wasPartialLoad) {
            const candidatePool = existingTail.concat(newlyDiscovered);
            if (savedDeckIds.length > 0 && candidatePool.length > 0) {
                const candidateById = new Map();
                for (let i = 0; i < candidatePool.length; i++) {
                    candidateById.set(candidatePool[i].id, candidatePool[i]);
                }
                for (let i = 0; i < savedDeckIds.length; i++) {
                    const hit = candidateById.get(savedDeckIds[i]);
                    if (hit) {
                        unplayedTail.push(hit);
                        candidateById.delete(savedDeckIds[i]);
                    }
                }
                const extras = orderCandidatesWithRecentCooldown(Array.from(candidateById.values()), e => e.id, true);
                unplayedTail.push(...extras);
            } else if (candidatePool.length > 0) {
                unplayedTail = orderCandidatesWithRecentCooldown(candidatePool, e => e.id, true);
            }
        } else if (newlyDiscovered.length > 0) {
            const shuffledNew = orderCandidatesWithRecentCooldown(newlyDiscovered, e => e.id, true);
            unplayedTail = existingTail.concat(shuffledNew);
        } else {
            unplayedTail = existingTail;
        }

        if (forceResetIfExhausted && unplayedTail.length === 0 && enqueuedTail.length === 0 && uniqueById.size > 0) {
            const guardId = (uniqueById.size > 1) ? activeId : null;
            const subsetReset = (requireCachedOverride && !downloadedOnly) ? new Set(uniqueById.keys()) : null;
            resetShuffleScopeCycle('cross', guardId, subsetReset);
            const freshPool = [];
            for (const entry of uniqueById.values()) {
                if (!guardId || entry.id !== guardId) {
                    freshPool.push(entry);
                }
            }
            unplayedTail = orderCandidatesWithRecentCooldown(freshPool, e => e.id, true);
        }

        const merged = prefix.concat(forwardHistory, enqueuedTail, unplayedTail);
        crossShuffleHistory = merged.map(e => ({ playlist: e.playlist, index: e.index }));
        if (typeof window !== 'undefined') {
            window._crossShuffleNeedsFullMix = isPartialLoad;
        }
        if (!isPartialLoad) {
            setShuffleScopeSavedDeck('cross', unplayedTail.map(e => e.id));
        }
    };

    // Temporary mobile interrupt / volume-0 / Reddit-vs-Twitter diagnostics.
    // Remove after mobile console capture.
    (function setupInterruptDiag() {
        const MAX_ENTRIES = 180;
        let lastTs = 0;
        let watchTimer = null;
        window._interruptDiagLog = window._interruptDiagLog || [];

        const safeCaller = () => {
            try {
                const stack = String((new Error()).stack || '').split('\n');
                return stack
                    .slice(2, 6)
                    .map(s => s.trim().replace(/^at\s+/, ''))
                    .filter(s => s && !s.includes('_logInterruptDiag') && !s.includes('safeCaller'))
                    .slice(0, 3)
                    .join(' <- ');
            } catch (_) {
                return null;
            }
        };

        const buildSnap = (ev, extra) => {
            const now = Date.now();
            const dt = lastTs > 0 ? (now - lastTs) : 0;
            lastTs = now;
            const ap = (typeof audioPlayer !== 'undefined' && audioPlayer) ? audioPlayer : null;
            const el = (ap && ap.active) ? ap.active : ap;
            const anchorEl = (typeof document !== 'undefined' && document.getElementById) ? document.getElementById('live-stream-anchor') : null;
            const probeEl = (typeof document !== 'undefined' && document.getElementById) ? document.getElementById('focus-probe') : null;
            const ms = (typeof navigator !== 'undefined' && navigator.mediaSession) ? navigator.mediaSession : null;
            let liveCtxState = null;
            try {
                if (typeof window._getLiveAudioContextState === 'function') {
                    liveCtxState = window._getLiveAudioContextState();
                }
            } catch (_) {}
            const rec = {
                t: new Date(now).toISOString().slice(11, 23),
                dt,
                ev,
                mode: window.playbackMode || null,
                msState: ms ? ms.playbackState : null,
                wpbu: Boolean(window.wasPausedByUser),
                ext: Boolean(window._wasExternallyInterrupted),
                wpbc: Boolean(window.wasPlayingBeforeCall),
                call: Boolean(window.isCallActive),
                btDisc: Boolean(window.isBtDisconnected),
                btAgo: (typeof window.lastBtDisconnectTime === 'number' && window.lastBtDisconnectTime > 0) ? (now - window.lastBtDisconnectTime) : -1,
                destr: Boolean(window.mediaSessionDestroyed),
                honest: Boolean(window.mode2HonestInterruptPause),
                awaitFg: Boolean(window._extInterruptAnchorAwaitingForeground),
                deferMs: Math.max(0, (window._extInterruptAnchorDeferUntil || 0) - now),
                hidden: (typeof document !== 'undefined') ? Boolean(document.hidden) : null,
                docFocus: (typeof document !== 'undefined' && typeof document.hasFocus === 'function') ? document.hasFocus() : null,
                elPaused: el ? Boolean(el.paused) : null,
                elCt: (el && typeof el.currentTime === 'number' && isFinite(el.currentTime)) ? Number(el.currentTime.toFixed(3)) : null,
                elRate: (el && typeof el.playbackRate === 'number') ? el.playbackRate : null,
                elVol: (el && typeof el.volume === 'number') ? el.volume : null,
                elMuted: el ? Boolean(el.muted) : null,
                elReady: (el && typeof el.readyState === 'number') ? el.readyState : null,
                sw: ap ? Boolean(ap.switching) : null,
                pendPlay: ap ? Boolean(ap._playPending) : null,
                pendSeek: ap ? ap._pendingSeek : null,
                prevAuto: ap ? Boolean(ap._preventAutoplay) : null,
                deferPause: ap ? (ap._pendingDeferredPauseEvents || 0) : null,
                gState: (ap && ap._gainCtx) ? ap._gainCtx.state : null,
                gVal: (ap && ap._gainNode && ap._gainNode.gain && typeof ap._gainNode.gain.value === 'number') ? Number(ap._gainNode.gain.value.toFixed(4)) : null,
                gSil: ap ? (ap._gainSilenced || false) : null,
                lState: liveCtxState,
                aPaused: anchorEl ? Boolean(anchorEl.paused) : null,
                aSrcObj: anchorEl ? Boolean(anchorEl.srcObject) : null,
                pPaused: probeEl ? Boolean(probeEl.paused) : null,
                pHasSrc: probeEl ? Boolean(probeEl.getAttribute('src')) : null,
            };
            if (extra && typeof extra === 'object') {
                const keys = Object.keys(extra);
                for (let i = 0; i < keys.length; i++) {
                    rec[keys[i]] = extra[keys[i]];
                }
            }
            return rec;
        };

        window._interruptDiagCaller = safeCaller;
        window._logInterruptDiag = function(ev, extra) {
            try {
                const rec = buildSnap(ev, extra);
                window._interruptDiagLog.push(rec);
                while (window._interruptDiagLog.length > MAX_ENTRIES) {
                    window._interruptDiagLog.shift();
                }
                if (typeof console !== 'undefined' && typeof console.log === 'function') {
                    console.log('[interruptDiag] ' + ev, JSON.stringify(rec));
                }
                return rec;
            } catch (_) {
                return null;
            }
        };

        window.interruptDiagMark = function(label) {
            return window._logInterruptDiag('mark:' + String(label || 'manual'));
        };

        window.interruptDiagClear = function() {
            window._interruptDiagLog = [];
            lastTs = 0;
            if (typeof console !== 'undefined' && typeof console.log === 'function') {
                console.log('[interruptDiag] cleared');
            }
        };

        window.interruptDiag = function() {
            const snap = buildSnap('dump');
            const out = { snap, count: window._interruptDiagLog.length, events: window._interruptDiagLog };
            if (typeof console !== 'undefined' && typeof console.log === 'function') {
                console.log('[interruptDiag:dump]', JSON.stringify(out));
            }
            return JSON.stringify(out, null, 2);
        };
        window._dumpInterruptDiag = window.interruptDiag;

        window.interruptDiagSnap = function(label) {
            const tag = String(label || 'snap');
            const r0 = window._logInterruptDiag('snap:' + tag + ':t0');
            const ap = (typeof audioPlayer !== 'undefined' && audioPlayer) ? audioPlayer : null;
            const el = (ap && ap.active) ? ap.active : ap;
            const ct0 = (el && typeof el.currentTime === 'number' && isFinite(el.currentTime)) ? el.currentTime : null;
            const p0 = el ? Boolean(el.paused) : null;
            setTimeout(() => {
                const ct1 = (el && typeof el.currentTime === 'number' && isFinite(el.currentTime)) ? el.currentTime : null;
                const p1 = el ? Boolean(el.paused) : null;
                const deltaCt = (ct0 !== null && ct1 !== null) ? Number((ct1 - ct0).toFixed(3)) : null;
                window._logInterruptDiag('snap:' + tag + ':t1000', {
                    ct0: ct0 !== null ? Number(ct0.toFixed(3)) : null,
                    ct1: ct1 !== null ? Number(ct1.toFixed(3)) : null,
                    deltaCt,
                    p0,
                    p1,
                    advancing: deltaCt !== null ? (deltaCt > 0.05) : null,
                });
            }, 1000);
            return r0;
        };

        window.interruptDiagWatch = function(durationMs) {
            if (watchTimer) {
                clearInterval(watchTimer);
                watchTimer = null;
            }
            const ms = (typeof durationMs === 'number' && durationMs > 0) ? Math.min(durationMs, 120000) : 20000;
            const endAt = Date.now() + ms;
            let prevCt = null;
            window._logInterruptDiag('watch:start', { durationMs: ms });
            watchTimer = setInterval(() => {
                const ap = (typeof audioPlayer !== 'undefined' && audioPlayer) ? audioPlayer : null;
                const el = (ap && ap.active) ? ap.active : ap;
                const ct = (el && typeof el.currentTime === 'number' && isFinite(el.currentTime)) ? el.currentTime : null;
                const deltaCt = (prevCt !== null && ct !== null) ? Number((ct - prevCt).toFixed(3)) : null;
                prevCt = ct;
                window._logInterruptDiag('watch:tick', { deltaCt });
                if (Date.now() >= endAt) {
                    clearInterval(watchTimer);
                    watchTimer = null;
                    window._logInterruptDiag('watch:stop');
                }
            }, 1000);
            return 'watch started for ' + ms + 'ms';
        };
    })();


