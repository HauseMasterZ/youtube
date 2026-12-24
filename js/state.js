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

    // Temporary /dev-only telemetry for cold-start mediaCard pause RCA
    window._coldPauseDiagBuf = [];
    window._coldPauseDiag = function(tag, extra) {
        try {
            if (typeof location === 'undefined' || !location.pathname || location.pathname.indexOf('/dev') !== 0) return;
            const ap = (typeof audioPlayer !== 'undefined') ? audioPlayer : null;
            const act = ap && ap.active ? ap.active : null;
            const ms = (typeof navigator !== 'undefined' && navigator.mediaSession) ? navigator.mediaSession : null;
            const u = (ap && typeof ap._currentUrl === 'string') ? ap._currentUrl.slice(-24) : '';
            const rec = {
                t: (typeof performance !== 'undefined' && performance.now) ? Math.round(performance.now()) : Date.now(),
                tag: tag,
                mode: window.playbackMode || '?',
                hidden: (typeof document !== 'undefined') ? !!document.hidden : null,
                msState: ms ? ms.playbackState : 'none',
                wp: !!window.wasPausedByUser,
                ei: !!window._wasExternallyInterrupted,
                btOff: !!window.isBtDisconnected,
                sw: ap ? !!ap.switching : null,
                pp: ap ? !!ap._playPending : null,
                pa: ap ? !!ap._preventAutoplay : null,
                ap: act ? !!act.paused : null,
                p: ap ? !!ap.paused : null,
                rs: act ? act.readyState : null,
                sk: ap ? ap._pendingSeek : null,
                seq: ap ? ap._playSeq : null,
                sid: ap ? ap._streamId : null,
                url: u
            };
            if (extra && typeof extra === 'object') {
                for (const k in extra) rec[k] = extra[k];
            }
            window._coldPauseDiagBuf.push(rec);
            if (window._coldPauseDiagBuf.length > 120) window._coldPauseDiagBuf.shift();
            if (typeof console !== 'undefined' && console.log) {
                console.log('[COLD-PAUSE-DIAG]', JSON.stringify(rec));
            }
        } catch (e) {}
    };
    window.dumpColdPauseDiag = function() {
        return JSON.stringify(window._coldPauseDiagBuf || [], null, 2);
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

        let unplayedTail = [];
        if (existingTail.length === 0) {
            if (savedDeckIds.length > 0 && newlyDiscovered.length > 0) {
                const newlyById = new Map();
                for (let i = 0; i < newlyDiscovered.length; i++) {
                    newlyById.set(newlyDiscovered[i].id, newlyDiscovered[i]);
                }
                for (let i = 0; i < savedDeckIds.length; i++) {
                    const hit = newlyById.get(savedDeckIds[i]);
                    if (hit) {
                        unplayedTail.push(hit);
                        newlyById.delete(savedDeckIds[i]);
                    }
                }
                const extras = orderCandidatesWithRecentCooldown(Array.from(newlyById.values()), e => e.id, true);
                for (let i = 0; i < extras.length; i++) {
                    const insertAt = getSecureRandomInt(unplayedTail.length + 1);
                    unplayedTail.splice(insertAt, 0, extras[i]);
                }
            } else if (newlyDiscovered.length > 0) {
                unplayedTail = orderCandidatesWithRecentCooldown(newlyDiscovered, e => e.id, true);
            }
        } else if (newlyDiscovered.length > 0) {
            unplayedTail = existingTail.concat(newlyDiscovered);
            cryptoShuffleArray(unplayedTail, 0, unplayedTail.length - 1);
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
        setShuffleScopeSavedDeck('cross', unplayedTail.map(e => e.id));
    };

