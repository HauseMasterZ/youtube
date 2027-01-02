document.addEventListener("DOMContentLoaded", () => {
    // Strip the cache-busting update marker from the address bar after a forced site update
    try {
        const updateParams = new URLSearchParams(window.location.search);
        if (updateParams.has('v') && /^\d+$/.test(updateParams.get('v') || '')) {
            updateParams.delete('v');
            const cleanQuery = updateParams.toString();
            window.history.replaceState(null, '', window.location.pathname + (cleanQuery ? '?' + cleanQuery : '') + window.location.hash);
        }
        if (window.history && 'scrollRestoration' in window.history) {
            window.history.scrollRestoration = 'manual';
        }
    } catch (e) {}

    let searchMode = 'local'; // 'local' | 'ephemeral'
    let remoteSearchAbortController = null;
    let lastTimeupdateFire = 0;
    let lastTimeupdateWall = 0;

    // Activity-Based Idle Detection & Presentation Suspension
    window.isPlaybackUiIdle = false;
    let userActivityDebounceTimer = null;
    const PLAYBACK_IDLE_TIMEOUT_MS = 2500;

    function schedulePlaybackIdleCheck() {
        if (userActivityDebounceTimer) {
            clearTimeout(userActivityDebounceTimer);
            userActivityDebounceTimer = null;
        }
        if (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused && !document.hidden) {
            userActivityDebounceTimer = setTimeout(() => {
                if (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused && !document.hidden) {
                    window.isPlaybackUiIdle = true;
                }
            }, PLAYBACK_IDLE_TIMEOUT_MS);
        }
    }

    function markUserActive(event) {
        if (event && event.type === 'pointermove' && typeof event.movementX === 'number' && typeof event.movementY === 'number' && event.movementX === 0 && event.movementY === 0) {
            return;
        }
        const wasIdle = !!window.isPlaybackUiIdle;
        window.isPlaybackUiIdle = false;

        if (userActivityDebounceTimer) {
            clearTimeout(userActivityDebounceTimer);
            userActivityDebounceTimer = null;
        }

        // Instant interaction resynchronization with 0ms latency
        if (wasIdle) {
            lastRenderTime = -1;
            if (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused) {
                updateTimeUI(audioPlayer.currentTime);
                if (typeof updateBufferProgress === 'function') updateBufferProgress();
            }
        }

        schedulePlaybackIdleCheck();
    }
    window.markUserActive = markUserActive;
    window.schedulePlaybackIdleCheck = schedulePlaybackIdleCheck;

    const userActivityEvents = ['pointermove', 'pointerdown', 'touchstart', 'keydown', 'wheel'];
    userActivityEvents.forEach(evt => {
        window.addEventListener(evt, markUserActive, { passive: true });
    });
    function clearActiveLinkHighlightOverlay() {
        const active = (typeof document !== 'undefined') ? document.activeElement : null;
        if (!active || active === document.body) return;
        if (active.closest && (active.closest('#settings-modal') || active.closest('[aria-modal="true"]'))) return;
        if (active.matches && active.matches('a.yt-link-icon, a.ephemeral-action-btn, .ephemeral-close-btn')) {
            try { active.blur(); } catch (err) {}
        }
    }

    window.addEventListener('focus', markUserActive);
    window.addEventListener('focus', () => {
        clearActiveLinkHighlightOverlay();
        if (typeof isMobileDevice !== 'undefined' && isMobileDevice && !document.hidden && typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused && !audioPlayer.switching) {
            if (typeof resyncMediaSessionOnForeground === 'function') {
                resyncMediaSessionOnForeground('focus-playing');
            }
        }
    });
    window.addEventListener('blur', () => {
        if (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused) {
            window.isPlaybackUiIdle = true;
        }
    });

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function showEphemeralToast(text, isSuccess = true) {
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
        setTimeout(() => {
            if (toast) toast.style.display = "none";
        }, 2800);
    }

    function exitEphemeralSearch() {
        if (searchMode !== 'ephemeral') return;
        searchMode = 'local';
        if (remoteSearchAbortController) {
            remoteSearchAbortController.abort();
            remoteSearchAbortController = null;
        }
        if (iconSearchGlass) iconSearchGlass.style.display = 'block';
        if (iconSearchSpinner) {
            iconSearchSpinner.classList.remove('spin-animation');
            iconSearchSpinner.style.display = 'none';
        }
        if (ephemeralSearchContainer) {
            ephemeralSearchContainer.style.display = 'none';
            ephemeralSearchContainer.innerHTML = '';
        }
        if (filteredIndices && filteredIndices.length > 0) {
            trackList.style.height = `${filteredIndices.length * ITEM_HEIGHT}px`;
            trackList.style.display = 'block';
            playlistMessage.style.display = 'none';
        } else {
            trackList.style.display = 'none';
            playlistMessage.style.display = 'block';
            playlistMessage.textContent = searchInput && searchInput.value.trim() ? 'No results found.' : '';
            playlistMessage.style.color = 'var(--text-secondary)';
        }
        lastStartIndex = -1;
        renderVirtualTracks();
    }

    function renderEphemeralError(query, message) {
        if (!ephemeralSearchContainer) return;
        ephemeralSearchContainer.innerHTML = `
            <div class="ephemeral-header">
                <span class="ephemeral-title">Search: <strong>${escapeHtml(query)}</strong></span>
                <button class="ephemeral-close-btn" id="btn-ephemeral-close">Back to Playlist</button>
            </div>
            <div class="ephemeral-empty-state">
                <p style="margin-bottom: 12px; color: var(--text-secondary);">${escapeHtml(message)}</p>
                <button class="ephemeral-action-btn" id="btn-ephemeral-retry" style="margin: 0 auto;">Retry</button>
            </div>
        `;
        const closeBtn = document.getElementById('btn-ephemeral-close');
        if (closeBtn) closeBtn.addEventListener('click', () => exitEphemeralSearch());
        const retryBtn = document.getElementById('btn-ephemeral-retry');
        if (retryBtn) retryBtn.addEventListener('click', () => performRemoteSearch(query));
    }

    function renderEphemeralResults(query, results) {
        if (!ephemeralSearchContainer) return;
        if (!results || results.length === 0) {
            ephemeralSearchContainer.innerHTML = `
                <div class="ephemeral-header">
                    <span class="ephemeral-title">Search: <strong>${escapeHtml(query)}</strong></span>
                    <button class="ephemeral-close-btn" id="btn-ephemeral-close">Back to Playlist</button>
                </div>
                <div class="ephemeral-empty-state">
                    <p>No online topic tracks found for "${escapeHtml(query)}".</p>
                </div>
            `;
            const closeBtn = document.getElementById('btn-ephemeral-close');
            if (closeBtn) closeBtn.addEventListener('click', () => exitEphemeralSearch());
            return;
        }

        ephemeralSearchContainer.innerHTML = `
            <div class="ephemeral-header">
                <span class="ephemeral-title">YouTube Results for: <strong>${escapeHtml(query)}</strong> (${results.length})</span>
                <button class="ephemeral-close-btn" id="btn-ephemeral-close">Back to Playlist</button>
            </div>
            <ul class="ephemeral-track-list">
                ${results.map((item) => {
                    const vid = item.video_id;
                    const thumbStyle = item.thumbnail_url ? `background-image: url('${escapeHtml(item.thumbnail_url)}');` : '';
                    const artistsStr = (item.artists && item.artists.length > 0) ? item.artists.join(', ') : (item.channel_name || '');
                    const durStr = item.duration || (item.duration_seconds ? `${Math.floor(item.duration_seconds / 60)}:${String(item.duration_seconds % 60).padStart(2, '0')}` : '');
                    const ytUrl = `https://www.youtube.com/watch?v=${encodeURIComponent(vid)}`;
                    return `
                        <li class="ephemeral-track-item" data-vid="${escapeHtml(vid)}">
                            <div class="ephemeral-thumb" style="${thumbStyle}"></div>
                            <div class="ephemeral-meta">
                                <div class="ephemeral-meta-title">${escapeHtml(item.title)}</div>
                                <div class="ephemeral-meta-sub">
                                    <span>${escapeHtml(artistsStr)}</span>
                                    ${durStr ? `<span>• ${escapeHtml(durStr)}</span>` : ''}
                                    ${item.is_topic ? '<span class="ephemeral-tag-topic">TOPIC</span>' : ''}
                                </div>
                            </div>
                            <div class="ephemeral-actions">
                                <a class="ephemeral-action-btn" href="${escapeHtml(ytUrl)}" target="_blank" rel="noopener noreferrer" title="Open on YouTube" aria-label="Open track on YouTube">
                                    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><path d="M3.9 12c0-1.71 1.39-3.1 3.1-3.1h4V7H7c-2.76 0-5 2.24-5 5s2.24 5 5 5h4v-1.9H7c-1.71 0-3.1-1.39-3.1-3.1zM8 13h8v-2H8v2zm9-6h-4v1.9h4c1.71 0 3.1 1.39 3.1 3.1s-1.39 3.1-3.1 3.1h-4V17h4c2.76 0 5-2.24 5-5s-2.24-5-5-5z"/></svg>
                                </a>
                            </div>
                        </li>
                    `;
                }).join('')}
            </ul>
        `;

        const closeBtn = document.getElementById('btn-ephemeral-close');
        if (closeBtn) closeBtn.addEventListener('click', () => exitEphemeralSearch());
    }

    function hasWhitelistedInlineSearchFlags(rawQuery) {
        if (!rawQuery || typeof rawQuery !== 'string') return false;
        return /(?:^|\s)(?:-[amnly]|--(?:artist|movie|album|language|lang|year|limit|order|strict))(?:=|\s|$)/.test(rawQuery);
    }

    async function performRemoteSearch(rawQuery) {
        const query = (rawQuery || '').trim().replace(/[\x00-\x1f\x7f]+/g, '');
        if (!query || query.length < 2) {
            if (searchInput) searchInput.focus();
            return;
        }

        if (remoteSearchAbortController) {
            remoteSearchAbortController.abort();
            remoteSearchAbortController = null;
        }
        remoteSearchAbortController = new AbortController();
        const signal = remoteSearchAbortController.signal;

        searchMode = 'ephemeral';
        trackList.style.display = 'none';
        playlistMessage.style.display = 'none';
        if (iconSearchGlass) iconSearchGlass.style.display = 'none';
        if (iconSearchSpinner) {
            iconSearchSpinner.classList.add('spin-animation');
            iconSearchSpinner.style.display = 'block';
        }

        if (ephemeralSearchContainer) {
            ephemeralSearchContainer.style.display = 'block';
            ephemeralSearchContainer.innerHTML = `
                <div class="ephemeral-header">
                    <span class="ephemeral-title">Searching YouTube for: <strong>${escapeHtml(query)}</strong></span>
                    <button class="ephemeral-close-btn" id="btn-ephemeral-close">Back to Playlist</button>
                </div>
                <div class="ephemeral-track-list">
                    ${Array.from({ length: 5 }).map(() => `
                        <div class="ephemeral-skeleton-row">
                            <div class="ephemeral-thumb"></div>
                            <div class="ephemeral-meta">
                                <div class="ephemeral-meta-title" style="width: 60%; height: 12px; background: rgba(255,255,255,0.08); border-radius: 3px;"></div>
                                <div class="ephemeral-meta-sub" style="width: 35%; height: 10px; background: rgba(255,255,255,0.05); border-radius: 3px; margin-top: 4px;"></div>
                            </div>
                        </div>
                    `).join('')}
                </div>
            `;
            const closeBtn = document.getElementById('btn-ephemeral-close');
            if (closeBtn) {
                closeBtn.addEventListener('click', () => exitEphemeralSearch());
            }
        }

        try {
            const apiBase = (typeof baseUrl !== 'undefined' && baseUrl) ? baseUrl : '';
            const searchUrl = `${apiBase}/api/search?q=${encodeURIComponent(query)}&limit=5`;
            const res = await fetch(searchUrl, {
                method: 'GET',
                signal: signal,
                headers: { 'Accept': 'application/json' }
            });

            if (signal.aborted) return;

            if (iconSearchGlass) iconSearchGlass.style.display = 'block';
            if (iconSearchSpinner) {
                iconSearchSpinner.classList.remove('spin-animation');
                iconSearchSpinner.style.display = 'none';
            }

            if (!res.ok) {
                const errData = await res.json().catch(() => ({}));
                const errMsg = errData.message || (res.status === 429 ? 'Rate limit reached. Please wait.' : 'Search failed.');
                renderEphemeralError(query, errMsg);
                return;
            }

            const data = await res.json();
            const results = (data && Array.isArray(data.results)) ? data.results : [];
            renderEphemeralResults(query, results);
        } catch (err) {
            if (signal.aborted) return;
            if (iconSearchGlass) iconSearchGlass.style.display = 'block';
            if (iconSearchSpinner) {
                iconSearchSpinner.classList.remove('spin-animation');
                iconSearchSpinner.style.display = 'none';
            }
            const isOffline = !navigator.onLine;
            const msg = isOffline ? 'You are offline. Reconnect to search YouTube.' : (err.message || 'Network error.');
            renderEphemeralError(query, msg);
        }
    }

    if (btnRemoteSearch) {
        btnRemoteSearch.addEventListener('click', () => {
            const q = searchInput ? searchInput.value.trim() : '';
            performRemoteSearch(q);
        });
    }

    function snapToSearch(char) {
        if (!searchInput) return;
        if (document.activeElement !== searchInput) {
            if (document.activeElement && typeof document.activeElement.blur === 'function') {
                document.activeElement.blur();
            }
            searchInput.focus();
        }
        if (char && char.length === 1) {
            const start = searchInput.selectionStart ?? searchInput.value.length;
            const end = searchInput.selectionEnd ?? searchInput.value.length;
            const val = searchInput.value || '';
            searchInput.value = val.slice(0, start) + char + val.slice(end);
            const newPos = start + char.length;
            if (typeof searchInput.setSelectionRange === 'function') {
                searchInput.setSelectionRange(newPos, newPos);
            }
            searchInput.dispatchEvent(new Event('input', { bubbles: true }));
        }
    }
    window.snapToSearch = snapToSearch;

    searchInput.addEventListener("focus", () => {
        if (typeof warmRemainingPlaylists === 'function') {
            warmRemainingPlaylists(playlistSelect.value);
        }
    });

    let pendingSearchFlush = null;

    function restoreFullPlaylistFromSearch(targetPl) {
        const currentPl = targetPl || (playlistSelect ? playlistSelect.value : '');
        const listData = (currentPlaylistData && currentPlaylistData.length > 0)
            ? currentPlaylistData
            : ((typeof allDatabases !== 'undefined' && allDatabases && allDatabases[currentPl]) || []);
        filteredIndices = listData.map((_, i) => ({ playlist: currentPl, index: i }));
        if (filteredIndices.length > 0) {
            trackList.style.height = `${filteredIndices.length * ITEM_HEIGHT}px`;
            trackList.style.display = 'block';
            playlistMessage.style.display = 'none';
        } else {
            trackList.style.display = 'none';
            playlistMessage.style.display = 'block';
            playlistMessage.textContent = '';
            playlistMessage.style.color = 'var(--text-secondary)';
        }
        lastStartIndex = -1;
        lastEndIndex = -1;
        if (typeof scrollToTrack === 'function' && globalActivePlaylist === currentPl && globalActiveOriginalIndex >= 0 && globalActiveOriginalIndex < filteredIndices.length) {
            scrollToTrack(globalActiveOriginalIndex, true, true);
        } else {
            if (typeof isRootScrollMode === 'function' && isRootScrollMode() && typeof scrollPlaylistTo === 'function') {
                scrollPlaylistTo(0);
            } else {
                playlistContainer.scrollTop = 0;
            }
            renderVirtualTracks();
        }
    }

    searchInput.addEventListener("input", (e) => {
        if (searchMode === 'ephemeral') {
            exitEphemeralSearch();
        }
        clearTimeout(searchDebounceTimer);
        searchDebounceTimer = null;
        const executeFilter = () => {
            searchDebounceTimer = null;
            pendingSearchFlush = null;
            selectedSearchIndex = -1;
            const query = searchInput ? searchInput.value.toLowerCase().trim() : (e.target && e.target.value ? e.target.value.toLowerCase().trim() : '');
            const currentPl = playlistSelect.value;
            
            if (!query) {
                restoreFullPlaylistFromSearch(currentPl);
                return;
            }

            const scoredResults = [];
            
            // 1. Current playlist matches (with a slight current playlist bias of +50)
            if (currentPlaylistData) {
                for (let i = 0; i < currentPlaylistData.length; i++) {
                    const track = currentPlaylistData[i];
                    const score = calculateFuzzyScore(query, track.title, track.channel);
                    if (score > 0) {
                        scoredResults.push({ playlist: currentPl, index: i, score: score + 50 });
                    }
                }
            }
            
            // 2. Global matches (other playlists)
            for (const pl of ALL_PLAYLISTS) {
                if (pl !== currentPl && allDatabases[pl]) {
                    const data = allDatabases[pl];
                    for (let i = 0; i < data.length; i++) {
                        const track = data[i];
                        const score = calculateFuzzyScore(query, track.title, track.channel);
                        if (score > 0) {
                            scoredResults.push({ playlist: pl, index: i, score: score });
                        }
                    }
                }
            }

            // Rank by highest relevance score
            scoredResults.sort((a, b) => b.score - a.score);
            filteredIndices = scoredResults.map(item => ({ playlist: item.playlist, index: item.index }));
            
            if (filteredIndices.length > 0) {
                trackList.style.height = `${filteredIndices.length * ITEM_HEIGHT}px`;
                trackList.style.display = 'block';
                playlistMessage.style.display = 'none';
            } else {
                trackList.style.display = 'none';
                playlistMessage.style.display = 'block';
                playlistMessage.textContent = 'No results found.';
                playlistMessage.style.color = 'var(--text-secondary)';
            }
            
            if (typeof isRootScrollMode === 'function' && isRootScrollMode() && typeof scrollPlaylistTo === 'function') {
                scrollPlaylistTo(0);
            } else {
                playlistContainer.scrollTop = 0;
            }
            
            lastStartIndex = -1;
            lastEndIndex = -1;
            renderVirtualTracks();
        };
        const rawQuery = searchInput ? searchInput.value.trim() : (e.target && e.target.value ? e.target.value.trim() : '');
        if (!rawQuery) {
            executeFilter();
            return;
        }
        pendingSearchFlush = executeFilter;
        searchDebounceTimer = setTimeout(executeFilter, 150);
    });

    function scrollSearchSelectionIntoView() {
        const vpH = (typeof getPlaylistViewportHeight === 'function') ? getPlaylistViewportHeight() : playlistContainer.clientHeight;
        const navTarget = Math.max(0, (selectedSearchIndex * ITEM_HEIGHT) - (vpH / 2) + (ITEM_HEIGHT / 2));
        if (typeof isRootScrollMode === 'function' && isRootScrollMode() && typeof scrollPlaylistTo === 'function') {
            window.isProgrammaticPlaylistScroll = true;
            if (window._progScrollTimer) clearTimeout(window._progScrollTimer);
            window._progScrollTimer = setTimeout(() => {
                window.isProgrammaticPlaylistScroll = false;
            }, 150);
            scrollPlaylistTo(navTarget + (typeof getTrackListTopOffset === 'function' ? getTrackListTopOffset() : 0));
        } else {
            playlistContainer.scrollTop = navTarget;
        }
    }

    searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            e.preventDefault();
            clearTimeout(searchDebounceTimer);
            searchDebounceTimer = null;
            pendingSearchFlush = null;
            exitEphemeralSearch();
            searchInput.value = "";
            selectedSearchIndex = -1;
            restoreFullPlaylistFromSearch(playlistSelect ? playlistSelect.value : '');
            searchInput.blur();
            return;
        }
        if ((e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter") && searchDebounceTimer && typeof pendingSearchFlush === 'function') {
            clearTimeout(searchDebounceTimer);
            searchDebounceTimer = null;
            pendingSearchFlush();
        }
        if (e.key === "Enter" && (!filteredIndices || filteredIndices.length === 0 || (selectedSearchIndex < 0 && hasWhitelistedInlineSearchFlags(searchInput ? searchInput.value : '')))) {
            e.preventDefault();
            const q = searchInput ? searchInput.value.trim() : '';
            if (q) performRemoteSearch(q);
            return;
        }

        if (filteredIndices.length === 0) return;
        
        if (e.key === "ArrowDown") {
            e.preventDefault();
            selectedSearchIndex = Math.min(filteredIndices.length - 1, selectedSearchIndex + 1);
            scrollSearchSelectionIntoView();
            lastStartIndex = -1; // force render
            renderVirtualTracks();
        } else if (e.key === "ArrowUp") {
            e.preventDefault();
            selectedSearchIndex = Math.max(0, selectedSearchIndex - 1);
            scrollSearchSelectionIntoView();
            lastStartIndex = -1; // force render
            renderVirtualTracks();
        } else if (e.key === "Enter") {
            e.preventDefault();
            const targetIdx = selectedSearchIndex >= 0 ? selectedSearchIndex : (filteredIndices.length > 0 ? 0 : -1);
            if (targetIdx >= 0 && targetIdx < filteredIndices.length) {
                if (searchDebounceTimer) {
                    clearTimeout(searchDebounceTimer);
                    searchDebounceTimer = null;
                }
                const item = filteredIndices[targetIdx];
                playTrackSelection(item.playlist, item.index, true);
                searchInput.blur();
                if (typeof isRootScrollMode === 'function' && isRootScrollMode()) {
                    setTimeout(() => {
                        if (typeof scrollToTrack === 'function' && globalActiveOriginalIndex >= 0) {
                            scrollToTrack(globalActiveOriginalIndex, true, true);
                        }
                    }, 220);
                }
            }
        }
    });

    let scrollRafId = null;
    function scheduleVirtualRender() {
        if (scrollRafId !== null) return;
        scrollRafId = window.requestAnimationFrame(() => {
            scrollRafId = null;
            renderVirtualTracks();
        });
    }

    let lastKnownPlaylistScrollTop = 0;
    let wasRootScrollMode = (typeof isRootScrollMode === 'function') ? isRootScrollMode() : false;
    if (typeof window !== 'undefined') {
        window._trackChangedWhileExpanded = false;
        window._pendingCollapseRecenter = false;
        window._collapseRecenterAt = 0;
        window.syncLastKnownPlaylistScrollTop = function (top) {
            lastKnownPlaylistScrollTop = Math.max(0, Number(top) || 0);
        };
    }

    function onUserScrollGesture() {
        lastUserScrollTime = Date.now();
        isScrollingFast = true;
        clearTimeout(scrollSettleTimer);
        scrollSettleTimer = setTimeout(() => {
            isScrollingFast = false;
            lastStartIndex = -1;
            lastEndIndex = -1;
            renderVirtualTracks();
        }, 120);

        scheduleVirtualRender();
    }

    playlistContainer.addEventListener("scroll", () => {
        if (typeof getPlaylistScrollTop === 'function' && (!isRootScrollMode || !isRootScrollMode())) {
            lastKnownPlaylistScrollTop = playlistContainer.scrollTop;
        }
        if (typeof window !== 'undefined' && window.isProgrammaticPlaylistScroll) {
            scheduleVirtualRender();
            return;
        }
        lastUserScrollTime = Date.now();
        isScrollingFast = true;
        clearTimeout(scrollSettleTimer);
        scrollSettleTimer = setTimeout(() => {
            isScrollingFast = false;
            lastStartIndex = -1;
            lastEndIndex = -1;
            renderVirtualTracks();
        }, 120);

        scheduleVirtualRender();
    }, { passive: true });

    function isOverlayBlockingRootScroll() {
        const expOpen = Boolean(typeof nowPlaying !== 'undefined' && nowPlaying && nowPlaying.classList.contains('expanded'));
        const lyrOpen = Boolean(typeof window !== 'undefined' && window.lyricsActive);
        const setEl = (typeof settingsModal !== 'undefined' && settingsModal) || (typeof document !== 'undefined' ? document.getElementById('settings-modal') : null);
        const setOpen = Boolean(setEl && setEl.style && setEl.style.display && setEl.style.display !== 'none');
        return expOpen || lyrOpen || setOpen;
    }

    function isRootScrollAllowedTarget(target) {
        if (!target || !target.closest) return false;
        if (target.closest('.header, .player-container, #now-playing, #lyrics-container, #settings-modal, #settings-backdrop, .fast-scroller, .playlist-scroll-arrow, #download-toast')) {
            return false;
        }
        return Boolean(target.closest('#playlist-container'));
    }
    if (typeof window !== 'undefined') {
        window.isRootScrollAllowedTarget = isRootScrollAllowedTarget;
    }

    function shouldAllowOverlayInternalScroll(target, deltaY, lyrContentEl, modalEl) {
        const lyrTarget = (lyrContentEl && target && target.closest && target.closest('#lyrics-content')) ? lyrContentEl : null;
        const modalTarget = (modalEl && target && target.closest && target.closest('#settings-modal')) ? modalEl : null;
        const activeScrollable = lyrTarget || modalTarget;
        if (!activeScrollable) return false;
        const maxScrollTop = activeScrollable.scrollHeight - activeScrollable.clientHeight;
        if (maxScrollTop <= 1) return false;
        const atTop = (activeScrollable.scrollTop <= 0 && deltaY < 0);
        const atBottom = (activeScrollable.scrollTop >= maxScrollTop - 1 && deltaY > 0);
        return !atTop && !atBottom;
    }

    (function initScopedRootScrollIsolation() {
        if (typeof document === 'undefined') return;
        const modalEl = document.getElementById('settings-modal');
        const lyrContentEl = document.getElementById('lyrics-content');

        let lastDocTouchY = 0;
        let docTouchWasMulti = false;
        document.addEventListener('touchstart', (e) => {
            if (e.touches && e.touches.length === 1) {
                docTouchWasMulti = false;
                lastDocTouchY = e.touches[0].clientY;
            } else if (e.touches && e.touches.length > 1) {
                docTouchWasMulti = true;
            }
        }, { passive: true });

        document.addEventListener('touchmove', (e) => {
            if (typeof isRootScrollMode !== 'function' || !isRootScrollMode()) return;
            if (!e.touches || e.touches.length !== 1) {
                if (e.touches && e.touches.length > 1) docTouchWasMulti = true;
                return;
            }
            if (docTouchWasMulti) return;
            const curY = e.touches[0].clientY;
            // Convert finger delta into content scroll direction delta (swipe up -> positive scroll)
            const scrollDeltaY = lastDocTouchY - curY;
            lastDocTouchY = curY;

            const overlayBlocked = isOverlayBlockingRootScroll();
            if (!overlayBlocked && isRootScrollAllowedTarget(e.target)) {
                return;
            }
            if (overlayBlocked && shouldAllowOverlayInternalScroll(e.target, scrollDeltaY, lyrContentEl, modalEl)) {
                return;
            }
            if (e.cancelable) e.preventDefault();
        }, { passive: false });

        const clearDocTouchMulti = (e) => {
            if (!e || !e.touches || e.touches.length === 0) {
                docTouchWasMulti = false;
            }
        };
        document.addEventListener('touchend', clearDocTouchMulti, { passive: true });
        document.addEventListener('touchcancel', clearDocTouchMulti, { passive: true });

        document.addEventListener('wheel', (e) => {
            if (typeof isRootScrollMode !== 'function' || !isRootScrollMode()) return;
            const overlayBlocked = isOverlayBlockingRootScroll();
            if (!overlayBlocked && isRootScrollAllowedTarget(e.target)) {
                return;
            }
            if (overlayBlocked && shouldAllowOverlayInternalScroll(e.target, e.deltaY, lyrContentEl, modalEl)) {
                return;
            }
            if (e.cancelable) e.preventDefault();
        }, { passive: false });
    })();

    window.addEventListener("scroll", () => {
        if (typeof isRootScrollMode !== 'function' || !isRootScrollMode()) return;
        if (typeof window !== 'undefined' && !window.isProgrammaticPlaylistScroll && isOverlayBlockingRootScroll()) {
            const curY = window.scrollY || window.pageYOffset || 0;
            if (Math.abs(curY - lastKnownPlaylistScrollTop) > 1 && typeof window.scrollTo === 'function') {
                window.isProgrammaticPlaylistScroll = true;
                window.scrollTo({ top: lastKnownPlaylistScrollTop, behavior: 'instant' });
                setTimeout(() => { window.isProgrammaticPlaylistScroll = false; }, 50);
            }
            return;
        }
        lastKnownPlaylistScrollTop = (typeof getPlaylistScrollTop === 'function') ? getPlaylistScrollTop() : (window.scrollY || 0);
        if (typeof window !== 'undefined' && window.isProgrammaticPlaylistScroll) {
            scheduleVirtualRender();
            return;
        }
        onUserScrollGesture();
    }, { passive: true });

    ['touchstart', 'touchmove', 'wheel'].forEach(evt => {
        playlistContainer.addEventListener(evt, () => {
            lastUserScrollTime = Date.now();
        }, { passive: true });
    });

    function triggerEnqueuedFlash(li) {
        if (!li || !li.dataset.index || !li.dataset.playlist) return;
        const pl = li.dataset.playlist;
        const idx = parseInt(li.dataset.index);
        const targetTrack = (allDatabases[pl] && allDatabases[pl][idx]) || currentPlaylistData[idx];
        const songColor = targetTrack ? ((typeof getTrackColor === 'function') ? getTrackColor(targetTrack) : ((targetTrack.color && targetTrack.color !== '#000000') ? targetTrack.color : (dominantColorCache.get(targetTrack.id) || '#8c73ff'))) : '#8c73ff';
        li.style.setProperty('--enqueued-color', songColor);
        li.classList.add("enqueued-flash");
        setTimeout(() => {
            li.classList.remove("enqueued-flash");
            li.style.removeProperty('--enqueued-color');
        }, 250);
    }

    let suppressNextClick = false;

    if (typeof isMobileDevice !== 'undefined' && isMobileDevice) {
        let touchStartX = 0;
        let touchStartY = 0;
        let lastDx = 0;
        let activeLi = null;
        let currentY = '0px';
        let isHorizontalSwipe = false;
        let isSwipeLocked = false;
        let trackTouchWasMulti = false;
        let swipeBackdrop = null;
        let legEnq = null;
        let legDown = null;
        let swipeHideTimer = null;
        let swipeGestureSeq = 0;
        const thresholdRatio = 0.20; // 20% drag width confirms action
        const iconWidth = 22;
        const gap = 0;
        const parkOffset = gap + iconWidth; // 22px total offset

        const clearSwipeHideTimer = () => {
            if (swipeHideTimer) {
                clearTimeout(swipeHideTimer);
                swipeHideTimer = null;
            }
            swipeGestureSeq += 1;
        };

        const cancelPendingTrackSwipe = () => {
            clearSwipeHideTimer();
            if (activeLi) {
                activeLi.classList.remove('snapping', 'is-swiping', 'slide-enqueue', 'slide-download');
                activeLi.style.removeProperty('--enqueued-color');
                activeLi.style.removeProperty('--swipe-x');
                activeLi.style.transition = '';
                activeLi.style.transform = `translate3d(0, ${currentY}, 0)`;
                activeLi = null;
            }
            if (swipeBackdrop) {
                swipeBackdrop.style.opacity = '0';
                swipeBackdrop.style.transition = '';
                swipeBackdrop.style.display = 'none';
            }
            isHorizontalSwipe = false;
            isSwipeLocked = false;
        };

        trackList.addEventListener("touchstart", (e) => {
            if (!e.touches || e.touches.length !== 1) {
                trackTouchWasMulti = !!(e.touches && e.touches.length > 1);
                cancelPendingTrackSwipe();
                return;
            }
            trackTouchWasMulti = false;
            const li = e.target.closest("li");
            if (!li || !li.dataset.index || !li.dataset.playlist) return;
            if (e.target.closest(".yt-link-icon")) return;

            const pl = li.dataset.playlist;
            const idx = parseInt(li.dataset.index, 10);

            if (li.classList.contains("active") || (idx === globalActiveOriginalIndex && pl === globalActivePlaylist)) {
                return;
            }

            activeLi = li;
            touchStartX = e.touches[0].clientX;
            touchStartY = e.touches[0].clientY;
            lastDx = 0;
            isHorizontalSwipe = false;
            isSwipeLocked = false;

            const targetTrack = (allDatabases && allDatabases[pl] && allDatabases[pl][idx]) || (currentPlaylistData && currentPlaylistData[idx]);
            const songColor = targetTrack ? ((typeof getTrackColor === 'function') ? getTrackColor(targetTrack) : ((targetTrack.color && targetTrack.color !== '#000000') ? targetTrack.color : (dominantColorCache.get(targetTrack.id) || '#8c73ff'))) : '#8c73ff';
            activeLi.style.setProperty('--enqueued-color', songColor);

            const match = activeLi.style.transform ? activeLi.style.transform.match(/translate3d\(\s*[^,]+,\s*([^,]+)/) : null;
            currentY = match ? match[1].trim() : '0px';
            activeLi.style.transition = 'none';
            activeLi.classList.remove('snapping');

            clearSwipeHideTimer();
            swipeBackdrop = document.getElementById("swipe-backdrop");
            if (swipeBackdrop) {
                swipeBackdrop.style.display = 'block';
                legEnq = swipeBackdrop.querySelector('.action-enqueue') || swipeBackdrop.querySelector('.swipe-legend-enqueue');
                legDown = swipeBackdrop.querySelector('.action-download') || swipeBackdrop.querySelector('.swipe-legend-download');
                swipeBackdrop.style.transition = 'none';
                swipeBackdrop.style.transform = `translate3d(0, ${currentY}, 0)`;
                swipeBackdrop.style.setProperty('--swipe-color', songColor);
                swipeBackdrop.style.opacity = '0';
                if (legEnq) {
                    legEnq.classList.remove('snapping', 'legend-triggered');
                    legEnq.style.transform = `translateX(-${parkOffset}px)`;
                }
                if (legDown) {
                    legDown.classList.remove('snapping', 'legend-triggered');
                    legDown.style.transform = `translateX(${parkOffset}px)`;
                }
            }
        }, { passive: true });

        trackList.addEventListener("touchmove", (e) => {
            if (trackTouchWasMulti || !e.touches || e.touches.length !== 1) {
                if (e.touches && e.touches.length > 1) {
                    trackTouchWasMulti = true;
                    cancelPendingTrackSwipe();
                }
                return;
            }
            if (!activeLi) return;
            const touch = e.touches[0];
            const dx = touch.clientX - touchStartX;
            const dy = touch.clientY - touchStartY;
            lastDx = dx;

            if (!isSwipeLocked) {
                const absX = Math.abs(dx);
                const absY = Math.abs(dy);
                if (absX > 8 || absY > 8) {
                    isSwipeLocked = true;
                    isHorizontalSwipe = absX > absY;
                    if (!isHorizontalSwipe) {
                        if (activeLi) {
                            activeLi.classList.remove('is-swiping', 'slide-enqueue', 'slide-download');
                            activeLi.style.removeProperty('--enqueued-color');
                            activeLi = null;
                        }
                        if (swipeBackdrop) {
                            swipeBackdrop.style.opacity = '0';
                            swipeBackdrop.style.display = 'none';
                        }
                        return;
                    }
                    activeLi.classList.add('is-swiping');
                } else {
                    return;
                }
            }

            if (isHorizontalSwipe) {
                if (e.cancelable) e.preventDefault();
                const currentX = dx;
                const thresholdPx = (activeLi && activeLi.offsetWidth) ? Math.max(64, activeLi.offsetWidth * thresholdRatio) : 64;
                activeLi.style.setProperty('--swipe-x', `${currentX}px`);
                activeLi.style.transform = `translate3d(${currentX}px, ${currentY}, 0)`;
                if (currentX > 40) {
                    activeLi.classList.add('slide-enqueue');
                    activeLi.classList.remove('slide-download');
                } else if (currentX < -40) {
                    activeLi.classList.add('slide-download');
                    activeLi.classList.remove('slide-enqueue');
                } else {
                    activeLi.classList.remove('slide-enqueue', 'slide-download');
                }

                if (swipeBackdrop) {
                    if (currentX > 0) {
                        // Right Swipe: Logo follows card div till fully revealed (0px), then clamps
                        swipeBackdrop.style.display = 'block';
                        swipeBackdrop.style.transition = 'none';
                        swipeBackdrop.style.opacity = '1';
                        if (legEnq) {
                            const enqX = Math.min(0, currentX - parkOffset);
                            legEnq.style.transform = `translateX(${enqX}px)`;
                            if (currentX >= thresholdPx) {
                                legEnq.classList.add('legend-triggered');
                            } else {
                                legEnq.classList.remove('legend-triggered', 'enqueue-success');
                            }
                        }
                        if (legDown) {
                            legDown.classList.remove('legend-triggered', 'enqueue-success');
                            legDown.style.transform = `translateX(${parkOffset}px)`;
                        }
                    } else if (currentX < 0) {
                        // Left Swipe: Logo follows card div till fully revealed (0px), then clamps
                        swipeBackdrop.style.display = 'block';
                        swipeBackdrop.style.transition = 'none';
                        swipeBackdrop.style.opacity = '1';
                        if (legDown) {
                            const downX = Math.max(0, currentX + parkOffset);
                            legDown.style.transform = `translateX(${downX}px)`;
                            if (currentX <= -thresholdPx) {
                                legDown.classList.add('legend-triggered');
                            } else {
                                legDown.classList.remove('legend-triggered');
                            }
                        }
                        if (legEnq) {
                            legEnq.classList.remove('legend-triggered', 'enqueue-success');
                            legEnq.style.transform = `translateX(-${parkOffset}px)`;
                        }
                    } else {
                        swipeBackdrop.style.opacity = '0';
                        if (legEnq) {
                            legEnq.classList.remove('legend-triggered', 'enqueue-success');
                            legEnq.style.transform = `translateX(-${parkOffset}px)`;
                        }
                        if (legDown) {
                            legDown.classList.remove('legend-triggered', 'enqueue-success');
                            legDown.style.transform = `translateX(${parkOffset}px)`;
                        }
                    }
                }
            }
        }, { passive: false });

        const handleTouchEnd = (e) => {
            if (trackTouchWasMulti) {
                cancelPendingTrackSwipe();
                if (!e.touches || e.touches.length === 0) {
                    trackTouchWasMulti = false;
                }
                return;
            }
            if (!activeLi) return;
            const targetLi = activeLi;
            const targetY = currentY;
            activeLi = null;

            // Non-swipe tap or vertical scroll: clean up immediately without transform transition to prevent tap animation artifact
            if (!isHorizontalSwipe) {
                targetLi.classList.remove('snapping', 'is-swiping', 'slide-enqueue', 'slide-download');
                targetLi.style.removeProperty('--enqueued-color');
                targetLi.style.removeProperty('--swipe-x');
                targetLi.style.transition = '';
                if (swipeBackdrop) {
                    swipeBackdrop.style.opacity = '0';
                    swipeBackdrop.style.transition = '';
                    swipeBackdrop.style.display = 'none';
                }
                return;
            }

            const touch = (e.changedTouches && e.changedTouches[0]) ? e.changedTouches[0] : null;
            const dx = (touch && typeof touch.clientX === 'number') ? (touch.clientX - touchStartX) : lastDx;
            const thresholdPx = (targetLi && targetLi.offsetWidth) ? Math.max(64, targetLi.offsetWidth * thresholdRatio) : 64;
            const pastThreshold = Math.abs(dx) >= thresholdPx;
            let enqueueTriggered = false;

            if (isHorizontalSwipe && e.type !== 'touchcancel') {
                suppressNextClick = true;
                if (pastThreshold) {
                    if (dx >= 60) {
                        const pl = targetLi.dataset.playlist;
                        const idx = parseInt(targetLi.dataset.index, 10);
                        let qRes = null;
                        if (typeof queuePlayNext === 'function') qRes = queuePlayNext(pl, idx);
                        if (navigator.vibrate) navigator.vibrate(40);
                        if (qRes && qRes.unqueued) {
                            targetLi.classList.remove('enqueued-flash');
                            targetLi.style.removeProperty('--enqueued-color');
                            enqueueTriggered = false;
                        } else {
                            if (typeof triggerEnqueuedFlash === 'function') triggerEnqueuedFlash(targetLi);
                            enqueueTriggered = true;
                        }
                    } else if (dx <= -60) {
                        const pl = targetLi.dataset.playlist;
                        const idx = parseInt(targetLi.dataset.index, 10);
                        if (typeof window.downloadSingleTrack === 'function') window.downloadSingleTrack(pl, idx);
                        if (navigator.vibrate) navigator.vibrate(40);
                    }
                }
            }

            // Snap surface and SVGs back to parked state matching test.html
            targetLi.classList.add('snapping');
            targetLi.style.transition = 'transform 250ms cubic-bezier(0.2, 0, 0, 1), background-color 0.25s ease';
            targetLi.style.setProperty('--swipe-x', '0px');
            targetLi.style.transform = `translate3d(0, ${targetY}, 0)`;
            targetLi.classList.remove('slide-enqueue', 'slide-download');
            if (!targetLi.classList.contains('enqueued-flash')) {
                targetLi.style.removeProperty('--enqueued-color');
            }

            if (swipeBackdrop) {
                clearSwipeHideTimer();
                const myHideSeq = swipeGestureSeq;
                if (enqueueTriggered && legEnq) {
                    // Signify enqueue success with track dominant color hint/glow while card glides back
                    legEnq.classList.add('enqueue-success');
                    legEnq.style.transform = 'translateX(0px)';
                } else if (legEnq) {
                    legEnq.classList.add('snapping');
                    legEnq.style.transform = `translateX(-${parkOffset}px)`;
                }
                if (legDown) {
                    legDown.classList.add('snapping');
                    legDown.style.transform = `translateX(${parkOffset}px)`;
                }
                swipeBackdrop.style.transition = 'opacity 250ms cubic-bezier(0.2, 0, 0, 1)';
                swipeBackdrop.style.opacity = '0';
                swipeHideTimer = setTimeout(() => {
                    swipeHideTimer = null;
                    if (myHideSeq !== swipeGestureSeq || activeLi) return;
                    if (swipeBackdrop && swipeBackdrop.style.opacity === '0') {
                        swipeBackdrop.style.transition = '';
                        swipeBackdrop.style.display = 'none';
                        if (legEnq) {
                            legEnq.classList.remove('snapping', 'legend-triggered', 'enqueue-success');
                            legEnq.style.transform = `translateX(-${parkOffset}px)`;
                        }
                        if (legDown) {
                            legDown.classList.remove('snapping', 'legend-triggered');
                            legDown.style.transform = `translateX(${parkOffset}px)`;
                        }
                    }
                }, 250);
            }

            const cleanup = () => {
                targetLi.removeEventListener('transitionend', cleanup);
                if (targetLi === activeLi) return;
                targetLi.classList.remove('snapping', 'is-swiping');
                targetLi.style.transition = '';
            };
            targetLi.addEventListener('transitionend', cleanup, { once: true });
            setTimeout(cleanup, 260);

            setTimeout(() => {
                suppressNextClick = false;
            }, 300);
        };

        trackList.addEventListener("touchend", handleTouchEnd, { passive: true });
        trackList.addEventListener("touchcancel", handleTouchEnd, { passive: true });
    }

    trackList.addEventListener("pointerdown", () => {
        if (window.playbackMode === 'mode2') {
            if (typeof initLiveAudioAnchor === 'function') initLiveAudioAnchor();
            if (typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
        }
    }, { passive: true });

    trackList.addEventListener("click", (e) => {
        if (suppressNextClick) {
            suppressNextClick = false;
            e.preventDefault();
            e.stopPropagation();
            return;
        }
        if (window.getSelection && window.getSelection().toString().trim().length > 0) {
            return;
        }
        const li = e.target.closest("li");
        if (!li || !li.dataset.index || !li.dataset.playlist) return;
        
        playTrackSelection(li.dataset.playlist, parseInt(li.dataset.index), false);
    });

    trackList.addEventListener("contextmenu", (e) => {
        if (typeof isMobileDevice !== 'undefined' && isMobileDevice) {
            return;
        }
        const li = e.target.closest("li");
        if (!li || !li.dataset.index || !li.dataset.playlist) return;
        
        if (window.getSelection && window.getSelection().toString().trim().length > 0) {
            return;
        }

        e.preventDefault();
        if (window.getSelection) {
            const sel = window.getSelection();
            if (sel) {
                if (typeof sel.removeAllRanges === 'function') sel.removeAllRanges();
                else if (typeof sel.empty === 'function') sel.empty();
            }
        }
        const qRes = queuePlayNext(li.dataset.playlist, parseInt(li.dataset.index));
        if (qRes && qRes.unqueued) {
            li.classList.remove("enqueued-flash");
            li.style.removeProperty('--enqueued-color');
        } else {
            triggerEnqueuedFlash(li);
        }
    });

    window.addEventListener("popstate", (e) => {
        const view = e.state ? e.state.view : null;
        if (view !== 'lyrics' && window.lyricsActive) {
            closeLyricsUI();
        }
        if (view !== 'player' && view !== 'lyrics' && nowPlaying.classList.contains("expanded")) {
            const shouldRecenterOnCollapse = Boolean(window._trackChangedWhileExpanded);
            window._trackChangedWhileExpanded = false;
            nowPlaying.classList.remove("expanded");
            if (typeof syncArtWidth === 'function') {
                requestAnimationFrame(syncArtWidth);
            }
            if (typeof updatePlaylistScrollArrow === 'function') {
                updatePlaylistScrollArrow();
            }
            if (
                shouldRecenterOnCollapse &&
                globalActivePlaylist &&
                typeof globalActiveOriginalIndex === 'number' &&
                globalActiveOriginalIndex >= 0 &&
                typeof recenterViewportToActiveTrack === 'function'
            ) {
                window._pendingCollapseRecenter = true;
                window._collapseRecenterAt = Date.now();
                recenterViewportToActiveTrack();
                requestAnimationFrame(() => {
                    if (
                        !nowPlaying.classList.contains("expanded") &&
                        !(typeof lastUserScrollTime === 'number' && lastUserScrollTime > window._collapseRecenterAt) &&
                        globalActivePlaylist &&
                        globalActiveOriginalIndex >= 0
                    ) {
                        recenterViewportToActiveTrack();
                    }
                });
            } else {
                window._pendingCollapseRecenter = false;
            }
        }
    });

    lyricsToggleHint.addEventListener('click', () => {
        if (!window.lyricsActive) {
            const targetTrack = (queueIndex >= 0 && queueIndex < playQueue.length)
                ? currentPlaylistData[playQueue[queueIndex]]
                : null;
            if (typeof window.resetLyricsForTrackSwitch === 'function') {
                window.resetLyricsForTrackSwitch(targetTrack);
            }
            window.lyricsActive = true;
            pushHistoryState('lyrics');
            lyricsToggleHint.style.color = 'var(--primary-color)';
            lyricsContainer.style.display = 'flex';
            if (targetTrack) {
                loadLyrics(targetTrack);
            } else if (typeof updateLyricsUI === 'function') {
                updateLyricsUI(audioPlayer.currentTime);
            }
        } else {
            history.back();
        }
    });

    document.getElementById('btn-close-lyrics').addEventListener('click', () => {
        if (window.lyricsActive) history.back();
    });

    let lyricsTouchStartY = 0;
    let lyricsTouchWasMulti = false;
    lyricsContainer.addEventListener("touchstart", (e) => {
        if (!e.touches || e.touches.length !== 1) {
            lyricsTouchWasMulti = !!(e.touches && e.touches.length > 1);
            return;
        }
        lyricsTouchWasMulti = false;
        lyricsTouchStartY = e.changedTouches[0].screenY;
    }, {passive: true});

    lyricsContainer.addEventListener("touchmove", (e) => {
        if (e.touches && e.touches.length > 1) {
            lyricsTouchWasMulti = true;
        }
    }, {passive: true});

    lyricsContainer.addEventListener("touchcancel", () => {
        lyricsTouchWasMulti = false;
    }, {passive: true});

    lyricsContainer.addEventListener("touchend", (e) => {
        if (lyricsTouchWasMulti) {
            if (!e.touches || e.touches.length === 0) {
                lyricsTouchWasMulti = false;
            }
            return;
        }
        if (window.innerWidth > 1110) return;
        let touchEndY = e.changedTouches[0].screenY;
        const lyricsContent = document.getElementById('lyrics-content');
        
        // Only allow swipe down to dismiss if we are at the top of the scrollable lyrics
        if (window.lyricsActive && touchEndY > lyricsTouchStartY + 50 && lyricsContent.scrollTop <= 0) {
            history.back();
        }
    }, {passive: true});

    btnPlayPause.addEventListener("pointerdown", () => {
        if (window.playbackMode === 'mode2') {
            if (typeof initLiveAudioAnchor === 'function') initLiveAudioAnchor();
            if (!audioPlayer.src && typeof startLiveAudioAnchor === 'function') {
                startLiveAudioAnchor();
            }
        }
    }, { passive: true });

    btnPlayPause.addEventListener("click", () => {
        if (typeof window._logInterruptDiag === 'function') {
            window._logInterruptDiag('ui:btnPlayPause');
        }
        window.mediaSessionDestroyed = false;
        window._coldStartPassiveHydration = false;
        window._pendingNotAllowedUnlock = false;
        window._pendingOnlineAutoResume = false;
        if (window.playbackMode === 'mode2' && typeof isMobileDevice !== 'undefined' && isMobileDevice && typeof initLiveAudioAnchor === 'function') {
            initLiveAudioAnchor();
        }
        if (window.playbackMode === 'mode2' && typeof isMobileDevice !== 'undefined' && isMobileDevice && typeof primeFocusProbe === 'function') {
            primeFocusProbe();
        }
        if (!audioPlayer.src) {
            window.isBtDisconnected = false;
            window.lastBtDisconnectTime = 0;
            if (window.playbackMode === 'mode2') {
                if (typeof initLiveAudioAnchor === 'function') initLiveAudioAnchor();
                const _initAnchor = document.getElementById("live-stream-anchor");
                if ((!_initAnchor || _initAnchor.paused) && typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
            }
            if (playQueue.length > 0 && queueIndex !== -1) {
                executePlayback(false);
            } else if (playQueue.length > 0) {
                queueIndex = 0;
                executePlayback(false);
            }
            return;
        }
        
        // Toggle based on user playback intent + active audio lifecycle to prevent dropping first-click pause on cold start
        const activeEl = audioPlayer.active || audioPlayer;
        const isElementPaused = Boolean(!activeEl || activeEl.paused);
        const isActivelyPlayingOrStarting = Boolean(
            (!window.wasPausedByUser && !window._wasExternallyInterrupted && !window.isBtDisconnected && (
                !isElementPaused
                || audioPlayer.switching
                || audioPlayer._playPending
                || audioPlayer._pendingSeek !== null
                || audioPlayer._needsInitialBuffer
            ))
            || (!isElementPaused && !audioPlayer.fadeInterval && !audioPlayer._pauseCommitTimer)
        );
        if (!isActivelyPlayingOrStarting) {
            const wasExtIntResume = Boolean(window._wasExternallyInterrupted && window.mode2HonestInterruptPause);
            window._extInterruptAnchorAwaitingForeground = false;
            if (wasExtIntResume) {
                window._extInterruptAnchorDeferUntil = Date.now() + 1000;
            } else {
                window._extInterruptAnchorDeferUntil = 0;
            }
            window.wasPausedByUser = false;
            window._wasExternallyInterrupted = false;
            window.isBtDisconnected = false;
            window.lastBtDisconnectTime = 0;
            if (audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
                audioPlayer._preventAutoplay = false;
            }
            if (window.playbackMode !== 'mode2' && typeof stopLiveAudioAnchor === 'function') {
                stopLiveAudioAnchor();
            }
            if (typeof cancelAutoKillWatchdog === 'function') cancelAutoKillWatchdog();
            setPlayUI(true);
            if (hasMediaSession) navigator.mediaSession.playbackState = 'playing';
            const rawDur = audioPlayer.duration;
            const dur = (typeof rawDur === 'number' && !isNaN(rawDur) && isFinite(rawDur) && rawDur > 0)
                ? rawDur
                : ((audioPlayer && audioPlayer._expectedDuration) || parseFloat(seekBar.max) || 0);
            const actualTime = (audioPlayer && typeof audioPlayer.currentTime === 'number')
                ? audioPlayer.currentTime
                : 0;
            if (dur > 0 && actualTime >= dur - 0.5 && audioPlayer._pendingSeek === null) {
                audioPlayer.currentTime = 0;
                updateTimeUI(0);
                if (window.lyricsActive && typeof updateLyricsUI === 'function') {
                    updateLyricsUI(0);
                }
            }
            if (wasExtIntResume) window._forceNextMetadata = true;
            if (typeof republishMediaMetadata === 'function') {
                window._skipNextRepublishPositionSync = true;
                republishMediaMetadata();
            }
            if (hasMediaSession) {
                updateMediaSessionPosition(audioPlayer.currentTime, dur, audioPlayer.playbackRate || 1.0, true);
            }
            const playAttempt = audioPlayer.play();
            const expectedPlaySeq = audioPlayer._playSeq;
            if (playAttempt && typeof playAttempt.then === 'function') {
                playAttempt.then(() => {
                    if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                    // Start Mode 2 anchor only after real audio playback starts so the
                    // silent anchor never preempts audio focus on BT disconnect resume.
                    if (window.playbackMode === 'mode2' && !window.wasPausedByUser && !window.isBtDisconnected) {
                        if (typeof startLiveAudioAnchor === 'function') {
                            const _anchor = document.getElementById("live-stream-anchor");
                            if (!_anchor || _anchor.paused) {
                                startLiveAudioAnchor();
                            }
                        }
                    }
                }).catch(e => {
                    if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                    if (audioPlayer._playSeq !== expectedPlaySeq || (e && e.name === 'AbortError' && window.wasPausedByUser)) {
                        return;
                    }
                    console.warn("Play blocked:", e);
                    if (typeof window.rollbackFailedResumeState === 'function') {
                        window.rollbackFailedResumeState();
                    }
                });
            } else if (audioPlayer._playSeq === expectedPlaySeq) {
                audioPlayer._playPending = false;
            }
        } else {
            window.wasPausedByUser = true;
            window._wasExternallyInterrupted = false;
            window._coldStartPassiveHydration = false;
            window._pendingOnlineAutoResume = false;
            setPlayUI(false);
            if (window.playbackMode === 'mode2' && hasMediaSession) {
                navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                    ? window.declaredPausedState() : 'playing';
                const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                updateMediaSessionPosition(audioPlayer.currentTime, dur, 0.00001, true);
                if (typeof republishMediaMetadata === 'function') republishMediaMetadata();
            }
            if (window.playbackMode === 'mode2') {
                if (!window.isCallActive && typeof startLiveAudioAnchor === 'function') {
                    const _anchor = document.getElementById("live-stream-anchor");
                    if (!_anchor || _anchor.paused) {
                        startLiveAudioAnchor();
                    }
                }
                audioPlayer.instantPause();
                if (typeof startAnchorHeartbeat === 'function') startAnchorHeartbeat(0);
                if (typeof reassertSpoofBurst === 'function') reassertSpoofBurst();
            } else {
                audioPlayer.instantPause();
                if (hasMediaSession) {
                    navigator.mediaSession.playbackState = 'paused';
                    const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const pos = (audioPlayer && typeof audioPlayer.currentTime === 'number')
                        ? audioPlayer.currentTime
                        : 0;
                    updateMediaSessionPosition(pos, dur, 1.0, true);
                }
            }
        }
    });

    function triggerTrackNavigation(direction) {
        window.consecutiveTrackErrors = 0;
        window.consecutiveDeadTrackSkips = 0;
        window.userInitiatedTrackSelection = true;
        window._coldStartPassiveHydration = false;
        window._pendingNotAllowedUnlock = false;
        window._pendingOnlineAutoResume = false;
        if (direction === 'prev') {
            playPrev();
        } else {
            playNext();
        }
    }

    btnNext.addEventListener("click", () => {
        triggerTrackNavigation('next');
    });
    btnPrev.addEventListener("click", () => {
        triggerTrackNavigation('prev');
    });

    btnShuffle.addEventListener("click", () => {
        const prevNextTrack = (typeof window.getNextQueuedTrackForPreload === 'function')
            ? window.getNextQueuedTrackForPreload()
            : ((typeof getNextQueuedTrackForPreload === 'function') ? getNextQueuedTrackForPreload() : null);
        const hadActivePreloads = (typeof preloadedFetches !== 'undefined' && preloadedFetches.size > 0);
        const activePl = globalActivePlaylist || queueBasePlaylist || (playlistSelect ? playlistSelect.value : '');

        shuffleMode = (shuffleMode + 1) % 3;
        applyShuffleUI();

        if (typeof playbackHistory !== 'undefined' && playbackHistoryIndex >= 0 && playbackHistoryIndex < playbackHistory.length - 1) {
            playbackHistory.splice(playbackHistoryIndex + 1);
        }

        if (shuffleMode === 1) {
            // Shuffle all: cross-playlist random without repeats
            playQueueFrontier = -1;
            generateQueue(false, activePl);
            crossShuffleHistory = [];
            crossShufflePos = -1;
            crossShuffleFrontier = -1;

            if (typeof window.rebuildCrossShuffleDeck === 'function') {
                window.rebuildCrossShuffleDeck();
            }

            if (queueIndex >= 0 && queueIndex < playQueue.length) {
                const currentOriginalIndex = playQueue[queueIndex];
                const curPl = queueBasePlaylist || globalActivePlaylist || playlistSelect.value;
                const newIdx = crossShuffleHistory.findIndex(t => t.playlist === curPl && t.index === currentOriginalIndex);
                if (newIdx !== -1) {
                    const temp = crossShuffleHistory[0];
                    crossShuffleHistory[0] = crossShuffleHistory[newIdx];
                    crossShuffleHistory[newIdx] = temp;
                    crossShufflePos = 0;
                    crossShuffleFrontier = Math.max(crossShuffleFrontier, 0);
                }
            }
        } else if (shuffleMode === 2) {
            // Shuffle once: current active track's playlist only
            crossShuffleHistory = [];
            crossShufflePos = -1;
            crossShuffleFrontier = -1;
            playQueueFrontier = -1;
            window._crossShuffleNeedsFullMix = false;
            generateQueue(false, activePl);
        } else {
            // Off: restore clean sequential queue anchored on the currently playing track's playlist context
            crossShuffleHistory = [];
            crossShufflePos = -1;
            crossShuffleFrontier = -1;
            playQueueFrontier = -1;
            window._crossShuffleNeedsFullMix = false;
            generateQueue(false, activePl);
        }

        if (typeof saveLastPlayedState === 'function') {
            saveLastPlayedState();
        }
        if (typeof window.reconcileNextTrackPreload === 'function') {
            window.reconcileNextTrackPreload(prevNextTrack, hadActivePreloads);
        } else if (typeof triggerPreloads === 'function' && ((typeof window.hasReachedNextTrackBufferThreshold === 'function' && window.hasReachedNextTrackBufferThreshold()) || hadActivePreloads)) {
            triggerPreloads();
        }
    });

    btnRepeat.addEventListener("click", () => {
        const prevNextTrack = (typeof window.getNextQueuedTrackForPreload === 'function') ? window.getNextQueuedTrackForPreload() : null;
        const hadActivePreloads = (typeof preloadedFetches !== 'undefined' && preloadedFetches.size > 0);
        repeatMode = (repeatMode + 1) % 3;
        applyRepeatUI();
        if (typeof saveLastPlayedState === 'function') {
            saveLastPlayedState();
        }
        if (typeof window.reconcileNextTrackPreload === 'function') {
            window.reconcileNextTrackPreload(prevNextTrack, hadActivePreloads);
        }
    });

    function recenterViewportToActiveTrack() {
        if (!globalActivePlaylist || typeof globalActiveOriginalIndex !== 'number' || globalActiveOriginalIndex < 0) {
            return false;
        }
        const targetPl = globalActivePlaylist;
        const targetIdx = globalActiveOriginalIndex;
        const targetDb = (typeof allDatabases !== 'undefined' && allDatabases && allDatabases[targetPl])
            ? allDatabases[targetPl]
            : null;
        const needsPlaylistSwitch = Boolean(playlistSelect && playlistSelect.value !== targetPl && targetDb);
        const activeVisible = (!needsPlaylistSwitch && typeof filteredIndices !== 'undefined')
            ? filteredIndices.some(item => item.playlist === targetPl && item.index == targetIdx)
            : false;

        if ((needsPlaylistSwitch || !activeVisible) && targetDb) {
            if (playlistSelect) playlistSelect.value = targetPl;
            if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = targetPl;
            currentPlaylistData = targetDb;
            if (searchInput && searchInput.value.trim() !== "") {
                searchInput.value = "";
            }
            filteredIndices = currentPlaylistData.map((_, i) => ({ playlist: targetPl, index: i }));
            if (trackList) {
                trackList.style.height = `${filteredIndices.length * ITEM_HEIGHT}px`;
                trackList.style.display = 'block';
            }
            if (playlistMessage) playlistMessage.style.display = 'none';
            lastStartIndex = -1;
            lastEndIndex = -1;
            if (typeof renderVirtualTracks === 'function') {
                renderVirtualTracks();
            }
        }
        if (typeof scrollToTrack === 'function') {
            scrollToTrack(targetIdx, true, true);
        }
        if (typeof updatePlaylistScrollArrow === 'function') {
            updatePlaylistScrollArrow();
        }
        return true;
    }
    if (typeof window !== 'undefined') {
        window.recenterViewportToActiveTrack = recenterViewportToActiveTrack;
    }

    const currentTitleClickEl = document.getElementById("current-title");
    if (currentTitleClickEl) {
        currentTitleClickEl.addEventListener("click", (e) => {
            if (e && typeof e.button === 'number' && e.button !== 0) return;
            if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
            recenterViewportToActiveTrack();
        });
    }

    const currentChannelEl = document.getElementById("current-channel");
    if (currentChannelEl) {
        currentChannelEl.addEventListener("click", () => {
            autoplayEnabled = !autoplayEnabled;
            applyAutoplayUI();
        });
    }
    function syncDuration() {
        const dur = audioPlayer.duration;
        if (!isNaN(dur) && dur > 0 && dur !== Infinity) {
            const roundedDur = Math.floor(dur);
            const currentMax = parseFloat(seekBar.max) || 0;
            const isSettled = !audioPlayer._mediaSource || audioPlayer._mediaSource.readyState === 'ended';
            if (currentMax === 0 || isSettled || Math.abs(currentMax - roundedDur) <= 2) {
                if (currentMax !== roundedDur) {
                    seekBar.max = roundedDur;
                    totalTimeDisplay.textContent = formatTime(roundedDur);
                    if (typeof syncBufferProgressOnStream === 'function') syncBufferProgressOnStream();
                    else if (typeof updateBufferProgress === 'function') updateBufferProgress();
                }
                updateMediaSessionPosition(audioPlayer.currentTime, roundedDur, null, true);
            }
        }
    }
    audioPlayer.addEventListener("durationchange", syncDuration);
    audioPlayer.addEventListener("loadedmetadata", syncDuration);
    audioPlayer.addEventListener("canplay", () => {
        syncDuration();
        if (window._coldStartPassiveHydration && window.wasPausedByUser && (typeof navigator === 'undefined' || navigator.onLine !== false) && !audioPlayer._needsInitialBuffer) {
            window._coldStartPassiveHydration = false;
            window._pendingOnlineAutoResume = false;
        }
    });

    audioPlayer.addEventListener("seeked", () => {
        const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
        updateMediaSessionPosition(audioPlayer.currentTime, dur, null, true);
    });
    audioPlayer.addEventListener("ratechange", updateMediaSessionPosition);
    
    audioPlayer.addEventListener("progress", () => {
        if (!audioPlayer.duration || audioPlayer.duration === Infinity) return;
        const buffered = audioPlayer.buffered;
        if (buffered.length > 0) {
            const reached = (typeof window.hasReachedNextTrackBufferThreshold === 'function')
                ? window.hasReachedNextTrackBufferThreshold()
                : (buffered.end(buffered.length - 1) >= audioPlayer.duration * 0.95);
            if (reached || audioPlayer._streamDone) {
                if (typeof triggerPreloads === 'function') triggerPreloads();
            }
        }
    });
    
    audioPlayer.addEventListener("play", () => {
        if (window.isCallActive || (typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine())) {
            audioPlayer.instantPause();
            return;
        }
        window.wasPausedByUser = false;
        window._wasExternallyInterrupted = false;
        window.wasPlayingBeforeCall = true;
        if (typeof window !== 'undefined') window._pendingTrackInitialPos = null;
        lastTimeupdateFire = 0;
        lastTimeupdateWall = 0;
        if (typeof window !== 'undefined') window.lastTimeupdateFire = 0;
        pendingMobileMediaAnchor = false;
        if (audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
            audioPlayer._preventAutoplay = false;
        }
        if (typeof playbackHistory !== 'undefined' && playbackHistory.length === 0 && globalActivePlaylist && globalActiveOriginalIndex >= 0) {
            playbackHistory.push({ playlist: globalActivePlaylist, index: globalActiveOriginalIndex });
            playbackHistoryIndex = 0;
        }
        if (typeof window.recordShuffleTrackPlayed === 'function' && globalActivePlaylist && globalActiveOriginalIndex >= 0 && (typeof shuffleMode === 'number') && (shuffleMode === 1 || shuffleMode === 2)) {
            const _plDb = (typeof allDatabases !== 'undefined' && allDatabases[globalActivePlaylist]) || currentPlaylistData;
            const _curTr = (_plDb && _plDb[globalActiveOriginalIndex]) || (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackSnapshot);
            if (_curTr) {
                window.recordShuffleTrackPlayed(_curTr, globalActivePlaylist, shuffleMode, true);
            }
        }
        // Always-on anchor in Mode 2 (idempotent start); Mode 1 stops.
        if (window.playbackMode === 'mode2') {
            if (typeof startLiveAudioAnchor === 'function') {
                const _anchor = document.getElementById("live-stream-anchor");
                if (!_anchor || _anchor.paused) {
                    startLiveAudioAnchor();
                }
            }
        } else if (typeof stopLiveAudioAnchor === 'function') {
            stopLiveAudioAnchor();
        }
        if (typeof cancelAutoKillWatchdog === 'function') cancelAutoKillWatchdog();
        setPlayUI(true);
        lastRenderTime = -1;
        markUserActive();
        schedulePlaybackIdleCheck();

        if (hasMediaSession) {
            navigator.mediaSession.playbackState = 'playing';
            const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || parseFloat(seekBar.max) || 0;
            updateMediaSessionPosition(audioPlayer.currentTime, dur, audioPlayer.playbackRate || 1.0, true);
        }

        if (window.lyricsActive && typeof updateLyricsUI === 'function') {
            updateLyricsUI(audioPlayer.currentTime);
        }
    });

    audioPlayer.addEventListener("playing", () => {
        window._coldStartPassiveHydration = false;
        window._pendingNotAllowedUnlock = false;
        window._pendingOnlineAutoResume = false;
        // Always-on anchor in Mode 2 (idempotent start); Mode 1 stops.
        if (window.playbackMode === 'mode2') {
            if (typeof startLiveAudioAnchor === 'function') {
                const _anchor = document.getElementById("live-stream-anchor");
                if (!_anchor || _anchor.paused) {
                    startLiveAudioAnchor();
                }
            }
        } else if (typeof stopLiveAudioAnchor === 'function') {
            stopLiveAudioAnchor();
        }
        if (typeof cancelAutoKillWatchdog === 'function') cancelAutoKillWatchdog();
        setPlayUI(true);
        lastRenderTime = -1;
        markUserActive();
        schedulePlaybackIdleCheck();
        if (hasMediaSession) {
            navigator.mediaSession.playbackState = 'playing';
            let dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
            if (dur <= 0 && typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                const tr = currentPlaylistData[globalActiveOriginalIndex];
                if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
            }
            if (dur <= 0 && typeof allDatabases !== 'undefined' && allDatabases && typeof globalActivePlaylist !== 'undefined' && allDatabases[globalActivePlaylist] && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && allDatabases[globalActivePlaylist][globalActiveOriginalIndex]) {
                const tr = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
                if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
            }
            updateMediaSessionPosition(audioPlayer.currentTime, dur > 0 ? dur : null, 1.0, true);
        }
    });

    audioPlayer.addEventListener("pause", () => {
        if ((audioPlayer.switching && !window.wasPausedByUser) || (audioPlayer._pendingSeek !== null && !window.wasPausedByUser)) return;

        window.isPlaybackUiIdle = false;
        if (userActivityDebounceTimer) {
            clearTimeout(userActivityDebounceTimer);
            userActivityDebounceTimer = null;
        }

        lastTimeupdateFire = 0;
        lastTimeupdateWall = 0;
        if (typeof window !== 'undefined') window.lastTimeupdateFire = 0;
        pendingMobileMediaAnchor = false;

        const isDeferredCommitPause = Boolean(
            window.wasPausedByUser &&
            audioPlayer &&
            audioPlayer._pauseCommitHandledAt > 0 &&
            (Date.now() - audioPlayer._pauseCommitHandledAt) < 250
        );
        if (audioPlayer && audioPlayer._pauseCommitHandledAt) {
            audioPlayer._pauseCommitHandledAt = 0;
        }

        if (typeof saveLastPlayedState === 'function') {
            saveLastPlayedState();
        }

        setPlayUI(false);
        if (isDeferredCommitPause) return;
        if (hasMediaSession) {
            const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || parseFloat(seekBar.max) || 0;
            const isRecentBtDisconnect = (typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);

            if (window.playbackMode === 'mode2' && !isRecentBtDisconnect) {
                if (window.wasPausedByUser) {
                    window._wasExternallyInterrupted = false;
                    if (typeof startLiveAudioAnchor === 'function') {
                        startLiveAudioAnchor();
                    }
                    // Mode 2 pause: keep 'playing' spoof to pin the wave animation
                    updateMediaSessionPosition(audioPlayer.currentTime, dur, 0.00001, true);
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'playing';
                    if (typeof republishMediaMetadata === 'function') republishMediaMetadata();
                    if (typeof startAnchorHeartbeat === 'function') startAnchorHeartbeat(0);
                    if (typeof reassertSpoofBurst === 'function') reassertSpoofBurst();
                } else {
                    // Mode 2 external call/media interrupt: enforce single-player isolation
                    // while retaining playbackState = 'playing' and frozen micro-rate so
                    // Chromium Android keeps ListenerService foregrounded mid-call.
                    window._wasExternallyInterrupted = true;
                    window.wasPlayingBeforeCall = true;
                    if (typeof stopLiveAudioAnchor === 'function') stopLiveAudioAnchor();
                    if (typeof stopFocusProbe === 'function') stopFocusProbe();
                    if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                    if (typeof clearSpoofBurst === 'function') clearSpoofBurst();
                    if (window.mode2HonestInterruptPause) {
                        if (typeof cancelAutoKillWatchdog === 'function') cancelAutoKillWatchdog();
                        navigator.mediaSession.playbackState = 'paused';
                        updateMediaSessionPosition(audioPlayer.currentTime, dur, 1.0, true);
                        return;
                    }
                    navigator.mediaSession.playbackState = 'playing';
                    updateMediaSessionPosition(audioPlayer.currentTime, dur, 0.00001, true);
                }
            } else {
                // Mode 1 or BT disconnect: set 'paused' so Android native focus resume works (honest intent on user or external interrupt)
                window._wasExternallyInterrupted = false;
                if (isRecentBtDisconnect) {
                    window.wasPausedByUser = true;
                    window.wasPlayingBeforeCall = false;
                } else if (!window.wasPausedByUser) {
                    window.wasPlayingBeforeCall = true;
                }
                navigator.mediaSession.playbackState = 'paused';
                updateMediaSessionPosition(audioPlayer.currentTime, dur, 1.0, true);
            }
        }
    });

    document.addEventListener("visibilitychange", () => {
        if (!document.hidden) {
            markUserActive();
            clearActiveLinkHighlightOverlay();
            if (typeof updateBufferProgress === 'function') updateBufferProgress();
            if (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused) {
                lastRenderTime = -1;
                updateTimeUI(Math.floor(audioPlayer.currentTime));

                // Re-sync MediaSession state when PWA is foregrounded
                if (typeof resyncMediaSessionOnForeground === 'function') {
                    resyncMediaSessionOnForeground('unlock-playing');
                } else if (hasMediaSession) {
                    navigator.mediaSession.playbackState = 'playing';
                    const dur = audioPlayer.duration || parseFloat(seekBar.max) || 0;
                    updateMediaSessionPosition(audioPlayer.currentTime, dur);
                }
            } else if (window.playbackMode === 'mode2' && !window.mode2HonestInterruptPause && window._wasExternallyInterrupted && !window.wasPausedByUser && !window.isCallActive && !audioPlayer.switching && !window.mediaSessionDestroyed) {
                const isRecentBtDisconnect = (typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);
                if (!isRecentBtDisconnect) {
                    if (hasMediaSession) {
                        navigator.mediaSession.playbackState = 'playing';
                        const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                        const pos = audioPlayer.currentTime || 0;
                        updateMediaSessionPosition(pos, dur, 0.00001, true);
                    }
                    setPlayUI(false);
                }
            } else if (window.playbackMode === 'mode2' && !window.isCallActive && !audioPlayer.switching && !window.mediaSessionDestroyed && !(window.mode2HonestInterruptPause && window._wasExternallyInterrupted && !window.wasPausedByUser)) {
                const isRecentBtDisconnect = (typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);
                if (!window.wasPausedByUser && window.wasPlayingBeforeCall !== false && !isRecentBtDisconnect) {
                    // INTERRUPTED (steal killed our native session while music
                    // played): resurrect HONEST so the triangle delivers. This
                    // is the attended moment, so honesty is safe; the next
                    // user-pause re-spoofs via helper. Rebuild metadata fresh
                    // (old binding may be gone), freeze position, re-arm audio.
                    try {
                        const db = (typeof allDatabases !== 'undefined' && globalActivePlaylist) ? allDatabases[globalActivePlaylist] : null;
                        const track = (db && globalActiveOriginalIndex >= 0) ? db[globalActiveOriginalIndex] : null;
                        if (track && typeof window.publishTrackMetadata === 'function' && typeof getAudioUrl === 'function') {
                            window.publishTrackMetadata(track, getThumbUrl(track), globalActiveOriginalIndex);
                        } else if (typeof republishMediaMetadata === 'function') {
                            republishMediaMetadata();
                        }
                    } catch (e) {}
                    if (hasMediaSession) {
                        navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                            ? window.declaredPausedState() : 'playing';
                        const dur = audioPlayer.duration || parseFloat(seekBar.max) || 0;
                        if (typeof updateMediaSessionPosition === 'function') {
                            updateMediaSessionPosition(audioPlayer.currentTime, dur, 1.0);
                        }
                    }
                    if (typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
                    if (typeof startFocusProbe === 'function') startFocusProbe();
                    if (typeof armAutoKillWatchdog === 'function') armAutoKillWatchdog();
                    if (typeof setPlayUI === 'function') setPlayUI(false);
                } else {
                    // User-paused: re-arm keepalive + probe. Declare state via helper and refresh position timestamp.
                    if (typeof startLiveAudioAnchor === 'function') {
                        startLiveAudioAnchor();
                    }
                    if (typeof startFocusProbe === 'function') {
                        startFocusProbe();
                    }
                    if (typeof resyncMediaSessionOnForeground === 'function') {
                        resyncMediaSessionOnForeground('unlock-mode2-paused');
                    } else if (hasMediaSession) {
                        navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                            ? window.declaredPausedState() : 'playing';
                        const dur = audioPlayer.duration || parseFloat(seekBar.max) || 0;
                        if (typeof updateMediaSessionPosition === 'function') {
                            updateMediaSessionPosition(audioPlayer.currentTime, dur);
                        }
                    }
                    if (typeof startAnchorHeartbeat === 'function') {
                        startAnchorHeartbeat(0);
                    }
                }
            } else if (audioPlayer.paused || window.wasPausedByUser) {
                if (hasMediaSession) {
                    navigator.mediaSession.playbackState = 'paused';
                    const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const pos = audioPlayer.currentTime || 0;
                    updateMediaSessionPosition(pos, dur, 1.0);
                }
                setPlayUI(false);
            }
        } else {
            // Going hidden while paused in Mode 2: declare state via helper (unattended pin).
            if (typeof saveLastPlayedState === 'function') {
                saveLastPlayedState();
            }
            if (typeof window.resetForegroundResyncDebounce === 'function') {
                window.resetForegroundResyncDebounce();
            }
            if (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused && window.playbackMode === 'mode2' && window._wasExternallyInterrupted && !window.wasPausedByUser && !window.isCallActive && !audioPlayer.switching && !window.mediaSessionDestroyed) {
                const isRecentBtDisconnect = (typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);
                if (!isRecentBtDisconnect && hasMediaSession) {
                    navigator.mediaSession.playbackState = window.mode2HonestInterruptPause ? 'paused' : 'playing';
                    const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    updateMediaSessionPosition(audioPlayer.currentTime, dur, window.mode2HonestInterruptPause ? 1.0 : 0.00001, true);
                }
            } else if (window.playbackMode === 'mode2' && !window.isCallActive && !window.isBtDisconnected && typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.paused || window.wasPausedByUser) && !audioPlayer.switching) {
                if (typeof startLiveAudioAnchor === 'function') {
                    startLiveAudioAnchor();
                }
                if (typeof startFocusProbe === 'function') {
                    startFocusProbe();
                }
                if (typeof armAutoKillWatchdog === 'function') {
                    armAutoKillWatchdog();
                }
                if (hasMediaSession) {
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'playing';
                    const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    updateMediaSessionPosition(audioPlayer.currentTime, dur, null, true);
                }
            } else if (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.paused || window.wasPausedByUser) && !audioPlayer.switching) {
                if (hasMediaSession) {
                    navigator.mediaSession.playbackState = 'paused';
                    const dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const pos = audioPlayer.currentTime || 0;
                    updateMediaSessionPosition(pos, dur, 1.0);
                }
            }
            window.isPlaybackUiIdle = true;
            if (userActivityDebounceTimer) {
                clearTimeout(userActivityDebounceTimer);
                userActivityDebounceTimer = null;
            }
        }
    });

    const flushLastPlayedState = () => {
        if (typeof saveLastPlayedState === 'function') {
            saveLastPlayedState();
        }
    };
    window.addEventListener("pagehide", flushLastPlayedState);
    window.addEventListener("beforeunload", flushLastPlayedState);
    document.addEventListener("freeze", flushLastPlayedState);

    // pageshow covers bfcache restores and lock-screen foregrounds where
    // visibilitychange ordering is unreliable. Timeupdate self-heal above
    // covers unlock-to-home where hidden stays true.
    window.addEventListener("pageshow", () => {
        clearActiveLinkHighlightOverlay();
        if (!document.hidden && !audioPlayer.paused && !audioPlayer.switching) {
            if (typeof resyncMediaSessionOnForeground === 'function') {
                resyncMediaSessionOnForeground('pageshow-playing');
            }
        }
    });

    // --- Mobile Mini Player Expand/Collapse Logic ---
    function dismissSoftKeyboardForPlayer() {
        const active = (typeof document !== 'undefined') ? document.activeElement : null;
        if (!active || active === document.body) return;
        if (active.closest && active.closest('#settings-modal')) return;
        const tag = active.tagName ? active.tagName.toUpperCase() : '';
        const isRange = (tag === 'INPUT' && active.type === 'range');
        if ((typeof searchInput !== 'undefined' && active === searchInput) || (tag === 'INPUT' && !isRange) || tag === 'TEXTAREA' || tag === 'SELECT' || active.isContentEditable) {
            try { active.blur(); } catch (err) {}
        }
    }
    window.dismissSoftKeyboardForPlayer = dismissSoftKeyboardForPlayer;

    nowPlaying.addEventListener("click", (e) => {
        if (window.innerWidth <= 750 && !nowPlaying.classList.contains("expanded")) {
            if (e.target.closest('.control-btn, #thumb-toggle-hint, #album-art-container, #current-channel, #current-title')) return;
            dismissSoftKeyboardForPlayer();
            nowPlaying.classList.add("expanded");
            pushHistoryState('player');
            if (typeof syncArtWidth === 'function') {
                requestAnimationFrame(syncArtWidth);
            }
            if (typeof updatePlaylistScrollArrow === 'function') {
                updatePlaylistScrollArrow();
            }
        }
    });

    nowPlaying.addEventListener("pointerdown", () => {
        if (nowPlaying.classList.contains("expanded")) {
            dismissSoftKeyboardForPlayer();
        }
    }, { passive: true });

    nowPlaying.addEventListener("transitionend", (e) => {
        if (e && e.target === nowPlaying && e.propertyName === 'height') {
            if (typeof syncArtWidth === 'function') {
                syncArtWidth();
            }
            if (window._pendingCollapseRecenter && !nowPlaying.classList.contains("expanded")) {
                window._pendingCollapseRecenter = false;
                if (
                    !(typeof lastUserScrollTime === 'number' && lastUserScrollTime > window._collapseRecenterAt) &&
                    globalActivePlaylist &&
                    typeof globalActiveOriginalIndex === 'number' &&
                    globalActiveOriginalIndex >= 0 &&
                    typeof recenterViewportToActiveTrack === 'function'
                ) {
                    recenterViewportToActiveTrack();
                }
            }
        }
    });

    btnCollapse.addEventListener("click", (e) => {
        e.stopPropagation();
        if (nowPlaying.classList.contains("expanded")) {
            history.back();
            if (typeof syncArtWidth === 'function') {
                requestAnimationFrame(syncArtWidth);
            }
            if (typeof updatePlaylistScrollArrow === 'function') {
                updatePlaylistScrollArrow();
            }
        }
    });

    let lastArtSwipeHandledAt = 0;

    function isExpandedArtSwipeTarget(target) {
        if (!target || !nowPlaying || !nowPlaying.classList.contains("expanded")) return false;
        if (!albumArtContainer) return false;
        if (thumbsDisabled || albumArtContainer.classList.contains("no-art") || (albumArt && albumArt.style.display === 'none')) {
            return Boolean(target.closest('#thumb-toggle-hint'));
        }
        return Boolean(target.closest('#album-art-container'));
    }

    if (hasTouch) {
        let touchStartX = 0;
        let touchStartY = 0;
        let artTouchStartY = 0;
        let touchStartTime = 0;
        let swipeDeltaX = 0;
        let swipeDeltaY = 0;
        let dragStartedOnExpanded = false;
        let touchStartedOnSeek = false;
        let touchStartedOnControl = false;
        let touchStartedOnExpandedArt = false;
        let miniplayerTouchWasMulti = false;

        nowPlaying.addEventListener("touchstart", (e) => {
            if (nowPlaying.classList.contains("expanded")) {
                dismissSoftKeyboardForPlayer();
            }
            if (!e.touches || e.touches.length !== 1) {
                miniplayerTouchWasMulti = !!(e.touches && e.touches.length > 1);
                touchStartedOnExpandedArt = false;
                dragStartedOnExpanded = false;
                swipeDeltaX = 0;
                swipeDeltaY = 0;
                return;
            }
            miniplayerTouchWasMulti = false;
            const touch = e.touches[0];
            touchStartX = touch.clientX;
            touchStartY = touch.screenY;
            artTouchStartY = touch.clientY;
            touchStartTime = Date.now();
            swipeDeltaX = 0;
            swipeDeltaY = 0;
            dragStartedOnExpanded = nowPlaying.classList.contains("expanded");
            touchStartedOnSeek = !!(e.target && e.target.closest('#seek-bar, .seek-wrap'));
            touchStartedOnControl = !!(e.target && e.target.closest('.control-btn'));
            touchStartedOnExpandedArt = isExpandedArtSwipeTarget(e.target);
        }, {passive: true});

        nowPlaying.addEventListener("touchmove", (e) => {
            if (window.innerWidth > 750 || touchStartedOnSeek) return;
            if (miniplayerTouchWasMulti || !e.touches || e.touches.length !== 1) {
                if (e.touches && e.touches.length > 1) {
                    miniplayerTouchWasMulti = true;
                }
                touchStartedOnExpandedArt = false;
                dragStartedOnExpanded = false;
                return;
            }
            const touch = e.touches[0];
            swipeDeltaX = touch.clientX - touchStartX;
            swipeDeltaY = touch.screenY - touchStartY;
            if ((Math.abs(swipeDeltaY) > 6 || (touchStartedOnExpandedArt && Math.abs(swipeDeltaX) > 6)) && e.cancelable) {
                e.preventDefault();
            }
        }, {passive: false});
        
        const finishMiniplayerTouch = (e) => {
            if (miniplayerTouchWasMulti) {
                swipeDeltaX = 0;
                swipeDeltaY = 0;
                touchStartedOnExpandedArt = false;
                dragStartedOnExpanded = false;
                if (!e || !e.touches || e.touches.length === 0) {
                    miniplayerTouchWasMulti = false;
                }
                return;
            }
            if (e && e.type === 'touchcancel') {
                swipeDeltaX = 0;
                swipeDeltaY = 0;
                touchStartedOnExpandedArt = false;
                return;
            }
            if (window.innerWidth > 750 || touchStartedOnSeek) {
                swipeDeltaX = 0;
                swipeDeltaY = 0;
                touchStartedOnExpandedArt = false;
                return;
            }
            const touch = (e && e.changedTouches && e.changedTouches[0]) ? e.changedTouches[0] : null;
            const touchEndY = touch ? touch.screenY : (touchStartY + swipeDeltaY);
            const touchEndX = touch ? touch.clientX : (touchStartX + swipeDeltaX);
            const deltaY = touchEndY - touchStartY;
            const deltaX = touchEndX - touchStartX;
            const absX = Math.abs(deltaX);
            const absY = Math.abs(deltaY);
            const clientAbsY = touch ? Math.abs(touch.clientY - artTouchStartY) : absY;
            const elapsed = Date.now() - touchStartTime;
            const minimizeThreshold = Math.max(80, window.innerHeight * 0.12);

            if (dragStartedOnExpanded && nowPlaying.classList.contains("expanded")) {
                if (touchStartedOnExpandedArt && absX >= 40 && absX > Math.max(absY, clientAbsY) * 1.2 && elapsed < 1200) {
                    lastArtSwipeHandledAt = Date.now();
                    triggerTrackNavigation(deltaX < 0 ? 'next' : 'prev');
                } else if (!touchStartedOnControl && absY > absX && (deltaY >= minimizeThreshold || (deltaY >= 40 && elapsed < 280))) {
                    history.back();
                    if (typeof updatePlaylistScrollArrow === 'function') {
                        updatePlaylistScrollArrow();
                    }
                }
            } else if (!dragStartedOnExpanded && !nowPlaying.classList.contains("expanded") && deltaY <= -20) {
                dismissSoftKeyboardForPlayer();
                nowPlaying.classList.add("expanded");
                pushHistoryState('player');
                if (typeof syncArtWidth === 'function') {
                    requestAnimationFrame(syncArtWidth);
                }
                if (typeof updatePlaylistScrollArrow === 'function') {
                    updatePlaylistScrollArrow();
                }
            }
            swipeDeltaX = 0;
            swipeDeltaY = 0;
            touchStartedOnExpandedArt = false;
        };

        nowPlaying.addEventListener("touchend", finishMiniplayerTouch, {passive: true});
        nowPlaying.addEventListener("touchcancel", finishMiniplayerTouch, {passive: true});
    }
    // --------------------------------------------
    let wasPlayingBeforeSeek = false;
    let pendingSeekTarget = null;

    const getSeekTimeFromEvent = (e) => {
        if (!seekBar) return null;
        const rect = seekBar.getBoundingClientRect();
        if (!rect || rect.width <= 0) return null;
        let clientX = null;
        if (e.touches && e.touches.length > 0) {
            clientX = e.touches[0].clientX;
        } else if (e.changedTouches && e.changedTouches.length > 0) {
            clientX = e.changedTouches[0].clientX;
        } else if (typeof e.clientX === 'number') {
            clientX = e.clientX;
        }
        if (clientX === null) return null;
        const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
        const maxDur = audioPlayer.duration || parseFloat(seekBar.max) || 0;
        return ratio * maxDur;
    };

    seekBar.addEventListener("touchstart", () => {
        dismissSoftKeyboardForPlayer();
    }, { passive: true });

    seekBar.addEventListener("pointerdown", (e) => {
        if (e.pointerType === 'mouse' && e.button !== 0) return;
        dismissSoftKeyboardForPlayer();
        if (!isSeeking) {
            wasPlayingBeforeSeek = !window.wasPausedByUser;
            isSeeking = true;
        }
        const calcTime = getSeekTimeFromEvent(e);
        if (calcTime !== null) {
            pendingSeekTarget = calcTime;
        }
    });

    seekBar.addEventListener("input", (e) => {
        if (!isSeeking) {
            wasPlayingBeforeSeek = !window.wasPausedByUser;
            isSeeking = true;
        }
        const val = Number(e.target.value);
        pendingSeekTarget = val;
        lastRenderTime = -1;
        currentTimeDisplay.textContent = formatTime(Math.floor(val));
    });

    const cancelSeek = () => {
        if (!isSeeking) return;
        isSeeking = false;
        pendingSeekTarget = null;
        lastRenderTime = -1;
        updateTimeUI(audioPlayer.currentTime || 0);
    };

    const endSeek = (e) => {
        if (!isSeeking) return;
        isSeeking = false;
        lastTimeupdateFire = 0;
        lastTimeupdateWall = 0;
        if (typeof window !== 'undefined') window.lastTimeupdateFire = 0;
        pendingMobileMediaAnchor = false;

        let targetTime = pendingSeekTarget;
        if (targetTime === null) {
            const calc = getSeekTimeFromEvent(e);
            targetTime = (calc !== null) ? calc : Number(e.target.value);
        }
        pendingSeekTarget = null;
        
        if (wasPlayingBeforeSeek) {
            window.wasPausedByUser = false;
        }
        if (typeof window.flushPendingSkipCommit === 'function') {
            window.flushPendingSkipCommit(targetTime);
        }
        const totalDur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || parseFloat(seekBar.max) || 0;
        if (totalDur > 0 && (!seekBar.max || parseFloat(seekBar.max) < targetTime)) {
            seekBar.max = Math.floor(totalDur);
        }
        lastRenderTime = -1;

        try {
            audioPlayer.currentTime = targetTime;
        } catch (err) {
            console.warn("Seek error:", err);
        }
        updateTimeUI(targetTime);
        if (window.lyricsActive) updateLyricsUI(targetTime);
        
        // Explicitly pass target time and total duration
        updateMediaSessionPosition(targetTime, totalDur, null, true);
        if (typeof saveLastPlayedState === 'function') {
            saveLastPlayedState(targetTime);
        }
        
        if (wasPlayingBeforeSeek) {
            setPlayUI(true);
            if (!audioPlayer.switching) {
                audioPlayer.play().catch(err => {
                    if (!err || err.name !== 'AbortError') console.warn(err);
                });
            }
        }
    };

    seekBar.addEventListener("change", endSeek);
    seekBar.addEventListener("pointerup", endSeek);
    seekBar.addEventListener("pointercancel", cancelSeek);

    let lastSaveStateTime = 0;
    let pendingMobileMediaAnchor = false;
    audioPlayer.addEventListener("timeupdate", () => {
        const rawDur = audioPlayer.duration;
        const dur = (typeof rawDur === 'number' && !isNaN(rawDur) && isFinite(rawDur) && rawDur > 0)
            ? rawDur
            : ((audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || ((typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) ? ((typeof parseISODuration === 'function' && currentPlaylistData[globalActiveOriginalIndex].duration) ? parseISODuration(currentPlaylistData[globalActiveOriginalIndex].duration) : (currentPlaylistData[globalActiveOriginalIndex].duration_seconds || 0)) : 0));
        if (!isSeeking && dur > 0 && audioPlayer._pendingSeek === null && !audioPlayer.switching) {
            const ct = audioPlayer.currentTime;
            const roundedSec = Math.floor(ct);

            // Self-heal for lock/Doze gaps where the JS event loop was suspended.
            // Inter-arrival delta between consecutive timeupdates measures true loop
            // suspension (monotonic clock), avoiding high-frequency IPC-age thrashing.
            const nowMonotonic = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
            const effectiveLastFire = Math.max(lastTimeupdateFire, (typeof window !== 'undefined' && window.lastTimeupdateFire) || 0);
            const eventDelta = (effectiveLastFire > 0) ? (nowMonotonic - effectiveLastFire) : 0;
            lastTimeupdateFire = nowMonotonic;
            if (typeof window !== 'undefined') window.lastTimeupdateFire = nowMonotonic;

            const nowWall = Date.now();
            const wallEventDelta = (lastTimeupdateWall > 0) ? (nowWall - lastTimeupdateWall) : 0;
            lastTimeupdateWall = nowWall;

            // Self-heal for lock gaps without visibilitychange (unlock to home
            // screen leaves document.hidden true, so unlock-playing never runs).
            // If SystemUI interpolator starved over 3s, force one anchor even
            // when the second is unchanged.
            let staleGap = false;
            try {
                if (typeof window.getLastPositionTimestamp === 'function') {
                    staleGap = (Date.now() - window.getLastPositionTimestamp() > 3000);
                }
            } catch (e) {}

            const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
            const isHiddenMobile = (typeof document !== 'undefined' && document.hidden && isMobile);
            const lastPosTs = (typeof window.getLastPositionTimestamp === 'function') ? window.getLastPositionTimestamp() : 0;
            const wallGap = (lastPosTs > 0) ? (nowWall - lastPosTs) : 0;
            const clockDrift = Math.abs(wallEventDelta - eventDelta);
            const isWakeGap = isHiddenMobile && !audioPlayer.paused && !window.wasPausedByUser && (wallEventDelta >= 1450 || eventDelta >= 1450 || clockDrift >= 250);

            if (roundedSec !== lastRenderTime || (staleGap && !audioPlayer.paused)) {
                const isStaleWake = staleGap && !audioPlayer.paused;
                if (isStaleWake) {
                    window._forceNextPosition = true;
                }
                if (!document.hidden) {
                    updateTimeUI(ct);
                } else {
                    lastRenderTime = roundedSec;
                }
                if (isStaleWake) {
                    updateMediaSessionPosition(ct, dur, 1.0, true);
                    pendingMobileMediaAnchor = false;
                    if (isMobile && typeof window.triggerMobileWaveRecovery === 'function') {
                        window.triggerMobileWaveRecovery('stale-wake');
                    } else if (typeof hasMediaSession !== 'undefined' && hasMediaSession && !window.wasPausedByUser) {
                        try {
                            if (navigator.mediaSession.playbackState !== 'playing') {
                                navigator.mediaSession.playbackState = 'playing';
                            }
                        } catch (e) {}
                    }
                } else if (isWakeGap && typeof window.triggerMobileWaveRecovery === 'function' && window.triggerMobileWaveRecovery('wake-gap')) {
                    pendingMobileMediaAnchor = false;
                } else if (document.hidden && typeof window.triggerMobileWaveRecovery === 'function' && window.triggerMobileWaveRecovery('hidden-periodic')) {
                    pendingMobileMediaAnchor = false;
                } else if (!window._waveResetInFlight) {
                    const prevSentTs = lastPosTs;
                    updateMediaSessionPosition(ct, dur, audioPlayer.playbackRate || 1);
                    const afterSentTs = (typeof window.getLastPositionTimestamp === 'function') ? window.getLastPositionTimestamp() : 0;
                    pendingMobileMediaAnchor = (isMobile && !audioPlayer.paused && !window.wasPausedByUser && afterSentTs === prevSentTs && prevSentTs > 0);
                }
            } else if (!audioPlayer.paused && !window.wasPausedByUser && !window._waveResetInFlight) {
                if (isWakeGap && typeof window.triggerMobileWaveRecovery === 'function' && window.triggerMobileWaveRecovery('wake-gap')) {
                    pendingMobileMediaAnchor = false;
                } else if (document.hidden && typeof window.triggerMobileWaveRecovery === 'function' && window.triggerMobileWaveRecovery('hidden-periodic')) {
                    pendingMobileMediaAnchor = false;
                } else if (pendingMobileMediaAnchor && isMobile && wallGap >= 900) {
                    pendingMobileMediaAnchor = false;
                    updateMediaSessionPosition(ct, dur, audioPlayer.playbackRate || 1);
                }
            }
        }
        if (!audioPlayer.paused && typeof saveLastPlayedState === 'function') {
            const now = Date.now();
            if (now - lastSaveStateTime > 2000) {
                lastSaveStateTime = now;
                if (!document.hidden) {
                    saveLastPlayedState();
                }
            }
        }
        if (!document.hidden) {
            if (window.lyricsActive && typeof updateLyricsUI === 'function') {
                updateLyricsUI(audioPlayer.currentTime);
            }
            if (!window.isPlaybackUiIdle && typeof updateBufferProgress === 'function') updateBufferProgress();
        }
    });

    audioPlayer.addEventListener("progress", () => {
        if (!window.isPlaybackUiIdle && typeof updateBufferProgress === 'function') updateBufferProgress();
        else if (!document.hidden && typeof syncBufferProgressOnStream === 'function') syncBufferProgressOnStream();
    });

    let lastEndedTime = 0;
    let lastEndedUrl = '';
    audioPlayer.addEventListener("ended", () => {
        if (audioPlayer.switching || audioPlayer._pendingSeek !== null) return;
        window.isPlaybackUiIdle = false;
        if (userActivityDebounceTimer) {
            clearTimeout(userActivityDebounceTimer);
            userActivityDebounceTimer = null;
        }
        lastTimeupdateFire = 0;
        lastTimeupdateWall = 0;
        if (typeof window !== 'undefined') window.lastTimeupdateFire = 0;
        pendingMobileMediaAnchor = false;
        const now = Date.now();
        const curEndedUrl = audioPlayer._currentUrl || audioPlayer.src || '';
        if (curEndedUrl && curEndedUrl === lastEndedUrl && now - lastEndedTime < 1000) return; // Debounce multiple rapid native ended events
        lastEndedUrl = curEndedUrl;
        lastEndedTime = now;

        // If autoplay is disabled, strictly stop and retain end position
        if (!autoplayEnabled) {
            window.wasPausedByUser = true;
            window._wasExternallyInterrupted = false;
            setPlayUI(false);
            if (hasMediaSession) {
                navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                    ? window.declaredPausedState() : 'paused';
                const rawDur = audioPlayer.duration;
                const dur = (typeof rawDur === 'number' && !isNaN(rawDur) && isFinite(rawDur) && rawDur > 0)
                    ? rawDur
                    : ((audioPlayer && audioPlayer._expectedDuration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0);
                updateMediaSessionPosition(audioPlayer.currentTime || dur, dur, 1.0, true);
            }
            return;
        }

        if (repeatMode === 2) { 
            audioPlayer.currentTime = 0;
            updateTimeUI(0);
            if (window.lyricsActive && typeof updateLyricsUI === 'function') {
                updateLyricsUI(0);
            }
            audioPlayer.play().catch(e => console.warn("Repeat play error:", e));
        } else {
            playNext();
        }
    });

    let isRecoveringAudio = false;
    let recoveryAttempts = 0;
    let activeRecoveryMetaCleanup = null;

    function clearActiveRecoveryMetaListener() {
        if (typeof activeRecoveryMetaCleanup === 'function') {
            const cleanup = activeRecoveryMetaCleanup;
            activeRecoveryMetaCleanup = null;
            cleanup();
        }
    }

    function getCurrentActiveTrackContext() {
        const isValidQueue = typeof playQueue !== 'undefined' && Array.isArray(playQueue) && queueIndex >= 0 && queueIndex < playQueue.length;
        let track = null;
        let targetPlaylist = (typeof globalActivePlaylist !== 'undefined' && globalActivePlaylist) || (playlistSelect ? playlistSelect.value : '');
        let originalIndex = (typeof globalActiveOriginalIndex === 'number') ? globalActiveOriginalIndex : -1;
        if (isValidQueue) {
            const rawItem = playQueue[queueIndex];
            if (typeof rawItem === 'object' && rawItem !== null) {
                targetPlaylist = rawItem.playlist;
                originalIndex = rawItem.index;
                track = allDatabases && allDatabases[targetPlaylist] && allDatabases[targetPlaylist][originalIndex];
            } else {
                originalIndex = rawItem;
                targetPlaylist = (typeof queueBasePlaylist !== 'undefined' && queueBasePlaylist) || targetPlaylist;
                track = (allDatabases && allDatabases[targetPlaylist] && allDatabases[targetPlaylist][originalIndex])
                     || (typeof currentPlaylistData !== 'undefined' && currentPlaylistData ? currentPlaylistData[originalIndex] : null);
            }
        }
        if (!track && window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackSnapshot) {
            track = window._stagedLastPlayedTrack.trackSnapshot;
            if (originalIndex < 0 && typeof window._stagedLastPlayedTrack.originalIndex === 'number') {
                originalIndex = window._stagedLastPlayedTrack.originalIndex;
            }
        }
        return { track, targetPlaylist, originalIndex };
    }

    function restoreActiveTrackPresentation(options = {}) {
        const reloadThumb = options.reloadThumb !== false;
        const republishMedia = options.republishMedia !== false;
        const { track, originalIndex } = getCurrentActiveTrackContext();
        if (!track || track.is_dead) return;

        const curTitleColor = (currentTitle && currentTitle.style)
            ? String(currentTitle.style.color || '').replace(/\s+/g, '').toLowerCase()
            : '';
        const isErrorUi = Boolean(
            window._offlineFailureUiActive
            || curTitleColor === '#ff5555'
            || curTitleColor === 'rgb(255,85,85)'
        );

        const thumbUrl = (typeof getThumbUrl === 'function') ? getThumbUrl(track) : null;
        if (isErrorUi) {
            window._offlineFailureUiActive = false;
            if (currentTitle) {
                currentTitle.textContent = track.title;
                currentTitle.style.color = '#ffffff';
            }
            if (currentChannel) {
                currentChannel.textContent = track.channel;
            }
            if (track.title && typeof document !== 'undefined') {
                document.title = track.title.length > 20 ? track.title.substring(0, 20) + "..." : track.title;
            }
            const activeColor = (typeof getTrackColor === 'function')
                ? getTrackColor(track)
                : ((track.color && track.color !== '#000000') ? track.color : (dominantColorCache.get(track.id) || '#8c73ff'));
            document.documentElement.style.setProperty('--primary-color', activeColor);
        }

        const isOnlineOrCached = Boolean(
            (typeof navigator === 'undefined' || navigator.onLine !== false)
            || (typeof isTrackThumbCached === 'function' && isTrackThumbCached(track))
        );
        const artMissingOrFailed = Boolean(
            (albumArtContainer && (
                albumArtContainer.classList.contains('no-art')
                || (albumArtContainer.dataset && albumArtContainer.dataset.thumbLoadFailed === 'true')
            ))
            || (albumArt && (
                albumArt.style.display === 'none'
                || !albumArt.getAttribute('src')
                || (albumArt.complete && albumArt.naturalWidth === 0)
            ))
        );

        if (reloadThumb && !thumbsDisabled && thumbUrl && artMissingOrFailed && isOnlineOrCached && albumArt) {
            setPlayerAlbumArtSource(thumbUrl, () => {
                if (typeof window.publishTrackMetadata === 'function') {
                    window.publishTrackMetadata(track, thumbUrl, originalIndex);
                }
            }, true);
        } else if (thumbsDisabled && isErrorUi && typeof updateThumbToggleUI === 'function') {
            updateThumbToggleUI();
        }

        const needsMediaRepublish = Boolean(
            republishMedia
            && typeof hasMediaSession !== 'undefined'
            && hasMediaSession
            && (isErrorUi || !navigator.mediaSession.metadata || navigator.mediaSession.metadata.title !== track.title)
        );
        if (needsMediaRepublish && typeof window.publishTrackMetadata === 'function') {
            window.publishTrackMetadata(track, thumbUrl, originalIndex);
        }
    }
    window.restoreActiveTrackPresentation = restoreActiveTrackPresentation;

    audioPlayer.addEventListener("playing", () => {
        clearActiveRecoveryMetaListener();
        isRecoveringAudio = false;
        recoveryAttempts = 0;
        window.consecutiveTrackErrors = 0;
        window.consecutiveDeadTrackSkips = 0;
        window.userInitiatedTrackSelection = false;
        restoreActiveTrackPresentation({ reloadThumb: true, republishMedia: true });
    });

    window.addEventListener('online', () => {
        clearActiveRecoveryMetaListener();
        window.consecutiveTrackErrors = 0;
        window.consecutiveDeadTrackSkips = 0;
        let shouldAutoResumeColdStart = Boolean(window._coldStartPassiveHydration || window._pendingOnlineAutoResume);
        let handledDeferredColdStart = false;
        if (window._deferredLastPlayedForOnline && !window._stagedLastPlayedTrack && !window._userChangedPlaylist) {
            const deferredLp = window._deferredLastPlayedForOnline;
            window._deferredLastPlayedForOnline = null;
            handledDeferredColdStart = true;
            shouldAutoResumeColdStart = true;
            if (typeof ALL_PLAYLISTS !== 'undefined' && ALL_PLAYLISTS.includes(deferredLp.playlist)) {
                playlistSelect.value = deferredLp.playlist;
                if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = deferredLp.playlist;
            }
            if (typeof restoreLastPlayedTrack === 'function') {
                restoreLastPlayedTrack(deferredLp);
            }
            if (typeof loadPlaylist === 'function') {
                loadPlaylist(deferredLp.playlist);
            }
        } else if ((!currentPlaylistData || currentPlaylistData.length === 0) && playlistSelect && playlistSelect.value && typeof loadPlaylist === 'function') {
            loadPlaylist(playlistSelect.value);
        }
        if (shuffleMode === 1 && typeof window.rebuildCrossShuffleDeck === 'function') {
            window.rebuildCrossShuffleDeck();
        } else if (shuffleMode === 2 && typeof generateQueue === 'function') {
            generateQueue(false);
        }
        if (typeof window.retryFailedThumbsOnOnline === 'function') {
            window.retryFailedThumbsOnOnline();
        }
        if (shouldAutoResumeColdStart) {
            window._coldStartPassiveHydration = false;
            window._pendingOnlineAutoResume = false;
            window.wasPausedByUser = false;
            if (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
                audioPlayer._preventAutoplay = false;
            }
            if (typeof cancelAutoKillWatchdog === 'function') cancelAutoKillWatchdog();
            if (typeof setPlayUI === 'function') setPlayUI(true);
            if (hasMediaSession) navigator.mediaSession.playbackState = 'playing';
        }
        if (!handledDeferredColdStart && typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer._streamDone && !audioPlayer.switching) {
            const hadBufferedBeforeRecovery = Boolean(audioPlayer._sourceBuffer && audioPlayer._sourceBuffer.buffered.length > 0);
            if (typeof audioPlayer._triggerBufferRecovery === 'function') {
                audioPlayer._triggerBufferRecovery();
            } else if (audioPlayer._currentUrl && (
                audioPlayer._needsInitialBuffer
                || (audioPlayer._mseEnabled && !audioPlayer._isDirectAudio && (!audioPlayer._sourceBuffer || audioPlayer._sourceBuffer.buffered.length === 0))
            )) {
                const keepPaused = Boolean(window.wasPausedByUser || audioPlayer._preventAutoplay);
                const curPos = (audioPlayer._pendingSeek !== null)
                    ? audioPlayer._pendingSeek
                    : Math.max(audioPlayer.lastKnownTime || 0, audioPlayer.currentTime || 0);
                audioPlayer.switchTrack(audioPlayer._currentUrl, keepPaused, audioPlayer._expectedDuration || 0, curPos > 0 ? curPos : null);
            }
            if (shouldAutoResumeColdStart && hadBufferedBeforeRecovery && !audioPlayer.switching && audioPlayer.paused && typeof audioPlayer.play === 'function') {
                audioPlayer.play().catch(() => {
                    if (typeof window.rollbackFailedResumeState === 'function') {
                        window.rollbackFailedResumeState();
                    }
                });
            }
        }
        restoreActiveTrackPresentation({ reloadThumb: true, republishMedia: true });
    });

    function stopPlaybackOnNetworkFailure(isOffline, isExplicitSelection = false) {
        clearActiveRecoveryMetaListener();
        const suppressToast = Boolean(window._suppressNextNetworkFailureToast);
        window._suppressNextNetworkFailureToast = false;
        if (errorSkipTimer) {
            clearTimeout(errorSkipTimer);
            errorSkipTimer = null;
        }
        audioPlayer.pause();
        window.wasPausedByUser = true;
        window._pendingOnlineAutoResume = true;
        window._wasExternallyInterrupted = false;
        window._offlineFailureUiActive = true;
        setPlayUI(false);

        if (!suppressToast && typeof showEphemeralToast === 'function') {
            showEphemeralToast(
                isOffline ? "Track not available offline" : "Connection lost - playback stopped",
                false
            );
        }

        if (hasMediaSession) {
            navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                ? window.declaredPausedState() : 'paused';
        }
    }
    window.stopPlaybackOnNetworkFailure = stopPlaybackOnNetworkFailure;

    audioPlayer.addEventListener("error", () => {
        if (audioPlayer.switching) return;
        const activeEl = audioPlayer.active || audioPlayer;
        const err = activeEl.error;
        // Ignore MEDIA_ERR_ABORTED (1) from in-flight aborted stream / track change
        if (err && err.code === 1) return;
        if (!audioPlayer.getAttribute('src') || errorSkipTimer) return;

        const isOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);

        // Android Power Management / Network drop: Try to recover before skipping (both buffering & mid-playback)
        // Strictly skip network recovery attempts when known to be offline
        if (!isOffline && recoveryAttempts < 3 && !isRecoveringAudio) {
            isRecoveringAudio = true;
            recoveryAttempts++;
            const ct = audioPlayer.currentTime > 0 ? audioPlayer.currentTime : (audioPlayer.lastKnownTime || 0);
            const savedTime = ct;
            const activeCtx = (typeof getCurrentActiveTrackContext === 'function') ? getCurrentActiveTrackContext() : {};
            const track = activeCtx.track
                || (currentPlaylistData && currentPlaylistData[playQueue[queueIndex]])
                || (currentPlaylistData && currentPlaylistData[globalActiveOriginalIndex]);
            if (!track) {
                clearActiveRecoveryMetaListener();
                isRecoveringAudio = false;
                return;
            }

            clearActiveRecoveryMetaListener();
            const recoveryUrl = getAudioUrl(track);
            const onMeta = () => {
                clearActiveRecoveryMetaListener();
                if (audioPlayer._currentUrl && audioPlayer._currentUrl !== recoveryUrl) {
                    return;
                }
                if (savedTime > 0 && Math.abs((audioPlayer.currentTime || 0) - savedTime) > 0.5) {
                    audioPlayer.currentTime = savedTime;
                }
                isRecoveringAudio = false;
                recoveryAttempts = 0;
            };
            activeRecoveryMetaCleanup = () => {
                audioPlayer.removeEventListener('loadedmetadata', onMeta);
            };
            audioPlayer.addEventListener('loadedmetadata', onMeta);

            audioPlayer.recoverTrack(recoveryUrl);
            return;
        }

        clearActiveRecoveryMetaListener();
        recoveryAttempts = 0;
        isRecoveringAudio = false;
        window.consecutiveTrackErrors = (window.consecutiveTrackErrors || 0) + 1;

        const wasExplicit = Boolean(window.userInitiatedTrackSelection);
        window.userInitiatedTrackSelection = false;

        // If offline or consecutive network errors indicate internet is dead:
        if (isOffline || window.consecutiveTrackErrors >= 3) {
            const isPassiveBootHydration = Boolean(
                !wasExplicit
                && window._coldStartPassiveHydration
                && audioPlayer._preventAutoplay
                && window.wasPausedByUser
            );
            if (isPassiveBootHydration) {
                window._suppressNextNetworkFailureToast = true;
                stopPlaybackOnNetworkFailure(isOffline, false);
                return;
            }
            // Offline/dead internet: never skip/advance to next track; stop playback and retain current track
            stopPlaybackOnNetworkFailure(isOffline, wasExplicit);
            return;
        }

        if (typeof showEphemeralToast === 'function') {
            showEphemeralToast("Error loading file - skipping", false);
        }
        setPlayUI(false);
        
        if (hasMediaSession) {
            navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                ? window.declaredPausedState() : 'paused';
        }
        
        errorSkipTimer = setTimeout(() => {
            errorSkipTimer = null;
            if (window.lastPlaybackDirection === -1) {
                playPrev();
            } else {
                playNext();
            }
        }, 3000);
    });
    const eyeIconSvg = '<svg viewBox="0 0 24 24"><path d="M12 4.5C7.3 4.5 3.2 7.4 1.5 11.5c1.7 4.1 5.8 7 10.5 7s8.8-2.9 10.5-7C20.8 7.4 16.7 4.5 12 4.5zm0 11.5c-2.5 0-4.5-2-4.5-4.5S9.5 7 12 7s4.5 2 4.5 4.5-2 4.5-4.5 4.5zm0-7c-1.4 0-2.5 1.1-2.5 2.5S10.6 14 12 14s2.5-1.1 2.5-2.5S13.4 9 12 9z"/></svg>';

    function updateThumbToggleUI() {
        const isPlaying = queueIndex >= 0 && queueIndex < playQueue.length && Boolean(audioPlayer.src);
        const qItem = isPlaying ? playQueue[queueIndex] : null;
        const track = isPlaying ? ((typeof qItem === 'object' && qItem !== null) ? (allDatabases[qItem.playlist] && allDatabases[qItem.playlist][qItem.index]) : (currentPlaylistData[qItem] || currentPlaylistData[globalActiveOriginalIndex])) : null;
        if (track) {
            const activeColor = (typeof getTrackColor === 'function') ? getTrackColor(track) : ((track.color && track.color !== '#000000') ? track.color : (dominantColorCache.get(track.id) || '#8c73ff'));
            document.documentElement.style.setProperty('--primary-color', activeColor);
        }

        if (thumbsDisabled) {
            albumArt.onload = null;
            albumArt.onerror = null;
            albumArt.removeAttribute('src');
            albumArt.style.display = 'none';
            if (albumArtContainer) albumArtContainer.classList.add('no-art');
            if (thumbToggleHint) {
                thumbToggleHint.style.display = 'flex';
                thumbToggleHint.innerHTML = `${eyeIconSvg}Show thumbnails`;
            }
        } else {
            if (isPlaying && track && getThumbUrl(track)) {
                setPlayerAlbumArtSource(getThumbUrl(track), null, false);
            } else {
                albumArt.style.display = 'none';
                if (albumArtContainer) albumArtContainer.classList.add('no-art');
                if (thumbToggleHint) {
                    thumbToggleHint.style.display = 'flex';
                    thumbToggleHint.innerHTML = `${eyeIconSvg}Hide thumbnails`;
                }
            }
        }
    }

    // Initialize thumb toggle hint visibility
    updateThumbToggleUI();

    function performSeekDelta(delta) {
        if (!audioPlayer.src) return;
        let dur = audioPlayer.duration;
        if (!dur || isNaN(dur) || !isFinite(dur) || dur <= 0) dur = (audioPlayer && audioPlayer._expectedDuration) || parseInt(seekBar.max) || 0;
        let targetTime = Math.max(0, Math.min(dur || 0, audioPlayer.currentTime + delta));
        audioPlayer.currentTime = targetTime;
        updateTimeUI(audioPlayer.currentTime);
        if (window.lyricsActive) updateLyricsUI(audioPlayer.currentTime);
        updateMediaSessionPosition(targetTime, dur, audioPlayer.playbackRate || 1.0, true);
    }

    let lastArtClickTime = 0;
    
    albumArtContainer.addEventListener("click", (e) => {
        e.stopPropagation();
        if (Date.now() - lastArtSwipeHandledAt < 400) return;
        
        const isPlaying = queueIndex >= 0 && queueIndex < playQueue.length && Boolean(audioPlayer.src);
        
        function toggleThumbnailsAndRefresh() {
            thumbsDisabled = !thumbsDisabled;
            let purgePromise = null;
            if (thumbsDisabled && typeof window.stripActiveThumbnailRequests === 'function') {
                purgePromise = window.stripActiveThumbnailRequests();
            }
            updateThumbToggleUI();
            if (!thumbsDisabled && isPlaying) {
                const qItem = playQueue[queueIndex];
                const track = (typeof qItem === 'object' && qItem !== null)
                    ? (allDatabases[qItem.playlist] && allDatabases[qItem.playlist][qItem.index])
                    : (currentPlaylistData[qItem] || currentPlaylistData[globalActiveOriginalIndex]);
                if (track && getThumbUrl(track)) {
                    const thumbUrl = getThumbUrl(track);
                    const activeColor = (typeof getTrackColor === 'function') ? getTrackColor(track) : ((track.color && track.color !== '#000000') ? track.color : (dominantColorCache.get(track.id) || '#8c73ff'));
                    document.documentElement.style.setProperty('--primary-color', activeColor);
                    if (hasMediaSession && navigator.mediaSession.metadata && typeof window.publishTrackMetadata === 'function') {
                        window.publishTrackMetadata(track, thumbUrl, (typeof qItem === 'object' && qItem !== null) ? qItem.index : playQueue[queueIndex]);
                    }
                }
            } else if (thumbsDisabled && isPlaying && hasMediaSession && navigator.mediaSession.metadata && typeof window.publishTrackMetadata === 'function') {
                const qItem = playQueue[queueIndex];
                const track = (typeof qItem === 'object' && qItem !== null)
                    ? (allDatabases[qItem.playlist] && allDatabases[qItem.playlist][qItem.index])
                    : (currentPlaylistData[qItem] || currentPlaylistData[globalActiveOriginalIndex]);
                const thumbUrl = track ? getThumbUrl(track) : null;
                const republishAfterStrip = () => {
                    if (!thumbsDisabled || !track) return;
                    const tUrlNow = getThumbUrl(track);
                    const isCachedThumb = Boolean(tUrlNow && ((typeof artworkSquareCache !== 'undefined' && artworkSquareCache.has(track.id)) || (typeof isTrackThumbCached === 'function' && isTrackThumbCached(track))));
                    const curArt = navigator.mediaSession && navigator.mediaSession.metadata && navigator.mediaSession.metadata.artwork || [];
                    const hasRemoteUrlEntry = Array.isArray(curArt) && curArt.some(item => item && item.src && !String(item.src).startsWith('data:'));
                    if (!isCachedThumb || hasRemoteUrlEntry) {
                        window.publishTrackMetadata(track, tUrlNow, (typeof qItem === 'object' && qItem !== null) ? qItem.index : playQueue[queueIndex]);
                    }
                };
                republishAfterStrip();
                if (purgePromise && typeof purgePromise.then === 'function') {
                    purgePromise.then(() => {
                        if (thumbsDisabled && hasMediaSession && track) {
                            window.publishTrackMetadata(track, thumbUrl, (typeof qItem === 'object' && qItem !== null) ? qItem.index : playQueue[queueIndex]);
                        }
                    }).catch(() => {});
                }
            }
            lastStartIndex = -1;
            renderVirtualTracks();
        }

        // If in collapsed miniplayer, clicking the 44px thumbnail circle directly toggles thumbnails
        if (window.innerWidth <= 750 && !nowPlaying.classList.contains("expanded")) {
            toggleThumbnailsAndRefresh();
            return;
        }

        const targetEl = (albumArt && albumArt.style.display !== 'none' && !albumArtContainer.classList.contains('no-art')) 
            ? albumArt 
            : albumArtContainer;
        const rect = targetEl.getBoundingClientRect();
        if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) return;

        const clickX = e.clientX - rect.left;
        const width = rect.width;
        if (isNaN(clickX) || width === 0) return;

        const isLeft = clickX < width * 0.35;
        const isRight = clickX > width * 0.65;
        const isMiddle = !isLeft && !isRight;

        const now = Date.now();
        const isDoubleClick = (now - lastArtClickTime) < 300;
        lastArtClickTime = now;

        if (isDoubleClick && (isLeft || isRight)) {
            if (isLeft) performSeekDelta(-5);
            else if (isRight) performSeekDelta(5);
        } else if (isMiddle || e.target.closest('#thumb-toggle-hint')) {
            toggleThumbnailsAndRefresh();
        }
    });



    let deferredPrompt;

    async function reloadPlaylistDatabases() {
        const currentPl = playlistSelect.value;
        const ts = Date.now();
        const isMobile = (typeof isMobileClient === 'function')
            ? isMobileClient()
            : ((typeof isMobileDevice !== 'undefined' && isMobileDevice) || (typeof window !== 'undefined' && window.innerWidth <= 800));
        const hasNetwork = (typeof navigator === 'undefined') ? true : (navigator.onLine !== false);
        const targetPlaylists = isMobile ? [currentPl] : ALL_PLAYLISTS;

        try {
            // 1. Fetch fresh JSON for all playlists on desktop, or strictly selected playlist on mobile when online
            if (hasNetwork) {
                await Promise.all(targetPlaylists.map(async (pl) => {
                    if (!pl || !ALL_PLAYLISTS.includes(pl)) return;
                    const dbUrl = `${baseUrl}/${pl}/_Playlist_Database.json`;
                    try {
                        const res = await fetch(`${dbUrl}?t=${ts}`, { cache: 'no-store' });
                        if (res.ok) {
                            const rawData = await res.json();
                            if (Array.isArray(rawData) && rawData.length > 0) {
                                const freshData = normalizePlaylistData(rawData, pl);
                                allDatabases[pl] = freshData;
                                if (typeof storePlaylistDatabaseInAllCaches === 'function') {
                                    storePlaylistDatabaseInAllCaches(pl, rawData);
                                }
                            }
                        }
                    } catch (fetchErr) {
                        if (!allDatabases[pl] && typeof getCachedPlaylistDatabase === 'function') {
                            const cached = await getCachedPlaylistDatabase(pl);
                            if (cached) {
                                allDatabases[pl] = normalizePlaylistData(cached, pl);
                            }
                        }
                    }
                }));
            }

            // 2. Hydrate any remaining playlists from local cache without network fetches
            await Promise.all(ALL_PLAYLISTS.map(async (pl) => {
                if (!allDatabases[pl] && typeof getCachedPlaylistDatabase === 'function') {
                    const cached = await getCachedPlaylistDatabase(pl);
                    if (cached) {
                        allDatabases[pl] = normalizePlaylistData(cached, pl);
                    }
                }
            }));

            // 3. Re-apply the active playlist in place (0ms re-render)
            if (allDatabases[currentPl]) {
                currentPlaylistData = allDatabases[currentPl];
                applyPlaylistData(currentPl, currentPlaylistData, false);
            }

            if (typeof window.rebuildCrossShuffleDeck === 'function') {
                window.rebuildCrossShuffleDeck();
            }
        } catch (err) {
            console.warn("Failed to reload playlist databases:", err);
        }
    }

    async function installPwaApp() {
        if (deferredPrompt) {
            deferredPrompt.prompt();
            const { outcome } = await deferredPrompt.userChoice;
            deferredPrompt = null;
        } else {
            alert("App is already installed or your browser doesn't support PWA installation!");
        }
    }

    function updatePlaylistSelectOptions() {
        if (!playlistSelect) return;
        const currentVal = playlistSelect.value || (typeof ALL_PLAYLISTS !== 'undefined' && ALL_PLAYLISTS[0]) || "Gym";
        const playlistOptions = (typeof ALL_PLAYLISTS !== 'undefined' ? ALL_PLAYLISTS : ["Gym", "Driving", "Songs"]).map(pl => `<option value="${pl}">${pl}</option>`).join('');
        if (typeof isMobileDevice !== 'undefined' && isMobileDevice) {
            playlistSelect.innerHTML = `${playlistOptions}<option value="__settings__">Settings</option>`;
        } else {
            playlistSelect.innerHTML = `${playlistOptions}<option value="UPDATE_SITE">Update Site</option><option value="INSTALL_APP">Install App</option>`;
        }
        if (typeof ALL_PLAYLISTS !== 'undefined' && ALL_PLAYLISTS.includes(currentVal)) {
            playlistSelect.value = currentVal;
        }
    }

    updatePlaylistSelectOptions();

    let lastValidPlaylist = playlistSelect.value;
    playlistSelect.addEventListener("change", async (e) => {
        if (e.target.value === "UPDATE_SITE") {
            playlistSelect.value = lastValidPlaylist;
            if (typeof updateSiteApp === 'function') {
                await updateSiteApp();
            }
            return;
        }

        if (e.target.value === "HARD_RELOAD" || e.target.value === "RELOAD_DATABASES") {
            playlistSelect.value = lastValidPlaylist;
            await reloadPlaylistDatabases();
            return;
        }

        if (e.target.value === "INSTALL_APP") {
            playlistSelect.value = lastValidPlaylist;
            await installPwaApp();
            return;
        }

        if (e.target.value === "__settings__") {
            playlistSelect.value = lastValidPlaylist;
            openSettingsModal();
            return;
        }
        
        lastValidPlaylist = e.target.value;
        window._userChangedPlaylist = true;
        exitEphemeralSearch();
        if (shuffleMode !== 1) {
            crossShuffleHistory = [];
            crossShufflePos = -1;
            crossShuffleFrontier = -1;
        }
        if (typeof searchInput !== 'undefined' && searchInput) {
            searchInput.value = '';
            if (typeof searchInput.blur === 'function') searchInput.blur();
        }
        loadPlaylist(e.target.value);
        if (playlistSelect && typeof playlistSelect.blur === 'function') {
            playlistSelect.blur();
        }
    });

    if (playlistSelect) {
        playlistSelect.addEventListener("keydown", (e) => {
            const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
            if (isMobile) return;

            if (e.key === 'Escape') {
                playlistSelect.blur();
                return;
            }

            if (e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) {
                e.preventDefault();
                playlistSelect.blur();
                snapToSearch(e.key);
            }
        });
    }

    function blurPlaylistSelectIfActive(e) {
        if (e && e.button !== 0) return;
        if (playlistSelect && document.activeElement === playlistSelect) {
            playlistSelect.blur();
        }
    }

    if (playlistContainer) {
        playlistContainer.addEventListener("pointerdown", blurPlaylistSelectIfActive);
    }
    if (nowPlaying) {
        nowPlaying.addEventListener("pointerdown", blurPlaylistSelectIfActive);
    }
    if (lyricsContainer) {
        lyricsContainer.addEventListener("pointerdown", blurPlaylistSelectIfActive);
    }
    if (albumArtContainer) {
        albumArtContainer.addEventListener("pointerdown", blurPlaylistSelectIfActive);
    }

    // Ensure default focus persists on main site when buttons are activated via pointer
    document.addEventListener("click", (e) => {
        if (!e.detail) return; // keyboard-generated or programmatic clicks
        const el = e.target instanceof Element ? e.target : null;
        const btn = el && el.closest('button, [role="button"]');
        if (!btn) return;
        if (btn.closest('#settings-modal') || btn.closest('[aria-modal="true"]')) return;
        if (typeof btn.blur === 'function') {
            btn.blur();
        }
    }, true);

    // Clear focus and sticky tap highlight overlay when track or topic external YouTube links are activated
    document.addEventListener("click", (e) => {
        const isPointerActivation = Boolean(
            e.detail ||
            e.pointerType === 'touch' ||
            e.pointerType === 'pen' ||
            e.pointerType === 'mouse'
        );
        if (!isPointerActivation) return;
        const el = e.target instanceof Element ? e.target : null;
        const link = el && el.closest('a.yt-link-icon, a.ephemeral-action-btn');
        if (!link) return;
        if (link.closest('#settings-modal') || link.closest('[aria-modal="true"]')) return;
        if (typeof link.blur === 'function') {
            link.blur();
        }
        setTimeout(() => {
            if (typeof link.blur === 'function') link.blur();
            clearActiveLinkHighlightOverlay();
        }, 0);
    }, true);

    if (hasTouch) {
        document.addEventListener("touchend", (e) => {
            const el = e.target instanceof Element ? e.target : null;
            const link = el && el.closest('a.yt-link-icon, a.ephemeral-action-btn, .ephemeral-close-btn');
            if (!link) return;
            setTimeout(() => {
                if (typeof link.blur === 'function') {
                    try { link.blur(); } catch (err) {}
                }
                clearActiveLinkHighlightOverlay();
            }, 50);
        }, { passive: true });
    }

    // --- Mobile Horizontal Swipe on Playlist Select Container to Switch Playlists ---
    if (hasTouch && playlistSelectContainer) {
        let plTouchStartX = 0;
        let plTouchStartY = 0;
        let plTouchStartTime = 0;
        let plTouchWasMulti = false;

        playlistSelectContainer.addEventListener("touchstart", (e) => {
            if (e.target.closest('#btn-download-playlist, input, #fast-scroller, #fast-scroll-thumb')) return;
            if (!e.touches || e.touches.length !== 1) {
                plTouchWasMulti = !!(e.touches && e.touches.length > 1);
                return;
            }
            plTouchWasMulti = false;
            plTouchStartX = e.changedTouches[0].clientX;
            plTouchStartY = e.changedTouches[0].clientY;
            plTouchStartTime = Date.now();
        }, { passive: true });

        playlistSelectContainer.addEventListener("touchmove", (e) => {
            if (e.touches && e.touches.length > 1) {
                plTouchWasMulti = true;
            }
        }, { passive: true });

        playlistSelectContainer.addEventListener("touchcancel", () => {
            plTouchWasMulti = false;
        }, { passive: true });

        playlistSelectContainer.addEventListener("touchend", (e) => {
            if (plTouchWasMulti) {
                if (!e.touches || e.touches.length === 0) {
                    plTouchWasMulti = false;
                }
                return;
            }
            if (window.innerWidth > 800) return;
            if (!ALL_PLAYLISTS || ALL_PLAYLISTS.length <= 1) return;
            if (e.target.closest('#btn-download-playlist, #playlist-container, #track-list, li')) return;

            const deltaX = e.changedTouches[0].clientX - plTouchStartX;
            const deltaY = e.changedTouches[0].clientY - plTouchStartY;
            const elapsed = Date.now() - plTouchStartTime;

            if (Math.abs(deltaX) >= 40 && Math.abs(deltaX) > Math.abs(deltaY) * 1.2 && elapsed < 600) {
                let curIndex = ALL_PLAYLISTS.indexOf(playlistSelect.value);
                if (curIndex === -1) curIndex = 0;

                const targetIndex = deltaX < 0 
                    ? (curIndex + 1) % ALL_PLAYLISTS.length 
                    : (curIndex - 1 + ALL_PLAYLISTS.length) % ALL_PLAYLISTS.length;

                const nextPl = ALL_PLAYLISTS[targetIndex];
                if (nextPl && nextPl !== playlistSelect.value) {
                    if (typeof searchInput !== 'undefined' && searchInput) {
                        searchInput.value = '';
                        if (typeof searchInput.blur === 'function') searchInput.blur();
                    }
                    playlistSelect.value = nextPl;
                    playlistSelect.dispatchEvent(new Event('change'));
                }
            }
        }, { passive: true });
    }


    const btnDownloadPlaylist = document.getElementById("btn-download-playlist");
    if (btnDownloadPlaylist) {
        btnDownloadPlaylist.addEventListener("click", () => {
            if (isUpdatingSite) return;
            if (typeof downloadActivePlaylist === 'function') downloadActivePlaylist();
        });
    }



    function reconcileInitialPlayPauseState() {
        if (typeof audioPlayer === 'undefined' || !audioPlayer) return;
        const activeEl = audioPlayer.active || audioPlayer;
        const isElementActivelyPlaying = Boolean(activeEl && !activeEl.paused && !audioPlayer.fadeInterval && !audioPlayer._pauseCommitTimer);
        if (isElementActivelyPlaying) {
            window.wasPausedByUser = false;
            if (typeof audioPlayer._preventAutoplay !== 'undefined') {
                audioPlayer._preventAutoplay = false;
            }
            audioPlayer._playPending = false;
            if (typeof setPlayUI === 'function') setPlayUI(true);
            return;
        }
        const hasPendingPlayIntent = Boolean(
            !window.wasPausedByUser
            && !window._wasExternallyInterrupted
            && !window.isBtDisconnected
            && (audioPlayer.switching || audioPlayer._playPending || audioPlayer._pendingSeek !== null || audioPlayer._needsInitialBuffer)
        );
        if (!hasPendingPlayIntent) {
            window.wasPausedByUser = true;
            audioPlayer._playPending = false;
            if (typeof setPlayUI === 'function') setPlayUI(false);
        } else if (typeof setPlayUI === 'function') {
            setPlayUI(true);
        }
    }
    window.reconcileInitialPlayPauseState = reconcileInitialPlayPauseState;

    // --- Startup Strategy: Restore Last Played State (0ms Pre-Paint) + Background Fetch ---
    const lastPlayed = (typeof loadLastPlayedState === 'function') ? loadLastPlayedState() : null;
    const isStartupMobile = (typeof isMobileClient === 'function')
        ? isMobileClient()
        : ((typeof isMobileDevice !== 'undefined' && isMobileDevice) || (typeof window !== 'undefined' && window.innerWidth <= 800));
    let initialPl = playlistSelect.value;

    let deferredMobileInitialLoad = false;
    if (lastPlayed && lastPlayed.playlist) {
        if (typeof lastPlayed.shuffleMode === 'number') {
            shuffleMode = lastPlayed.shuffleMode;
            if (typeof applyShuffleUI === 'function') applyShuffleUI();
        }
        if (typeof lastPlayed.repeatMode === 'number') {
            repeatMode = lastPlayed.repeatMode;
            if (typeof applyRepeatUI === 'function') applyRepeatUI();
        }
        if (isStartupMobile && lastPlayed.playlist !== 'Gym' && typeof getCachedPlaylistDatabase === 'function') {
            deferredMobileInitialLoad = true;
            getCachedPlaylistDatabase(lastPlayed.playlist).then(cached => {
                const isCached = Boolean(cached && Array.isArray(cached) && cached.length > 0);
                const resolvedPl = isCached ? lastPlayed.playlist : 'Gym';
                if (typeof ALL_PLAYLISTS !== 'undefined' && ALL_PLAYLISTS.includes(resolvedPl)) {
                    playlistSelect.value = resolvedPl;
                    if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = resolvedPl;
                    initialPl = resolvedPl;
                }
                if (isCached && typeof restoreLastPlayedTrack === 'function') {
                    restoreLastPlayedTrack(lastPlayed);
                } else if (!isCached) {
                    window._deferredLastPlayedForOnline = lastPlayed;
                }
                reconcileInitialPlayPauseState();
                loadPlaylist(resolvedPl);
            }).catch(() => {
                playlistSelect.value = 'Gym';
                if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = 'Gym';
                loadPlaylist('Gym');
            });
        } else {
            if (typeof ALL_PLAYLISTS !== 'undefined' && ALL_PLAYLISTS.includes(lastPlayed.playlist)) {
                playlistSelect.value = lastPlayed.playlist;
                if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = lastPlayed.playlist;
                initialPl = lastPlayed.playlist;
            }
            if (typeof restoreLastPlayedTrack === 'function') {
                restoreLastPlayedTrack(lastPlayed);
            }
        }
    } else if (typeof getLastPlayedFromIDB === 'function') {
        getLastPlayedFromIDB().then(async idbState => {
            if (idbState && idbState.playlist && !window._stagedLastPlayedTrack && globalActiveOriginalIndex === -1) {
                if (typeof ALL_PLAYLISTS !== 'undefined' && ALL_PLAYLISTS.includes(idbState.playlist)) {
                    let targetPl = idbState.playlist;
                    if (isStartupMobile && targetPl !== 'Gym' && typeof getCachedPlaylistDatabase === 'function') {
                        const cached = await getCachedPlaylistDatabase(targetPl).catch(() => null);
                        if (!cached || !Array.isArray(cached) || cached.length === 0) {
                            targetPl = 'Gym';
                        }
                    }
                    playlistSelect.value = targetPl;
                    if (typeof lastValidPlaylist !== 'undefined') lastValidPlaylist = targetPl;
                    if (typeof idbState.shuffleMode === 'number') {
                        shuffleMode = idbState.shuffleMode;
                        if (typeof applyShuffleUI === 'function') applyShuffleUI();
                    }
                    if (typeof idbState.repeatMode === 'number') {
                        repeatMode = idbState.repeatMode;
                        if (typeof applyRepeatUI === 'function') applyRepeatUI();
                    }
                    if (typeof restoreLastPlayedTrack === 'function' && idbState.playlist === targetPl) {
                        restoreLastPlayedTrack(idbState);
                    } else if (idbState.playlist !== targetPl) {
                        window._deferredLastPlayedForOnline = idbState;
                    }
                    reconcileInitialPlayPauseState();
                    if (targetPl && targetPl !== initialPl) {
                        loadPlaylist(targetPl);
                    } else if (allDatabases[targetPl]) {
                        applyPlaylistData(targetPl, allDatabases[targetPl], false);
                    }
                }
            }
        }).catch(() => {});
    }

    if (typeof seedOfflineDatabases === 'function') {
        seedOfflineDatabases();
    }
    function syncCachedThumbUI() {
        const activePl = globalActivePlaylist || (playlistSelect && playlistSelect.value);
        const db = (allDatabases && activePl && allDatabases[activePl]) || currentPlaylistData;
        const activeTrack = (db && globalActiveOriginalIndex >= 0) ? db[globalActiveOriginalIndex] : null;
        const snapTrack = activeTrack || (window._stagedLastPlayedTrack && window._stagedLastPlayedTrack.trackSnapshot);
        const activeIdx = (globalActiveOriginalIndex >= 0) ? globalActiveOriginalIndex : 0;
        if (snapTrack && typeof isTrackThumbCached === 'function' && isTrackThumbCached(snapTrack)) {
            const tUrl = getThumbUrl(snapTrack);
            if (typeof window.prewarmCachedSquareArtwork === 'function') {
                window.prewarmCachedSquareArtwork(snapTrack);
            }
            if (hasMediaSession && tUrl && typeof window.publishTrackMetadata === 'function') {
                const curArt = navigator.mediaSession && navigator.mediaSession.metadata && navigator.mediaSession.metadata.artwork;
                const primarySrc = (Array.isArray(curArt) && curArt[0] && curArt[0].src) ? String(curArt[0].src) : '';
                const hasRealThumbAlready = Boolean(primarySrc && !primarySrc.includes('purple-note.png') && !primarySrc.startsWith('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAQAAAAEA'));
                if (!hasRealThumbAlready) {
                    window.publishTrackMetadata(snapTrack, tUrl, activeIdx);
                }
            }
        }
        if (typeof triggerPreloads === 'function' && ((typeof window.hasReachedNextTrackBufferThreshold === 'function' && window.hasReachedNextTrackBufferThreshold()) || (typeof hasReachedNextTrackBufferThreshold === 'function' && hasReachedNextTrackBufferThreshold()))) {
            triggerPreloads();
        }
    }
    window.syncCachedThumbUI = syncCachedThumbUI;

    if (typeof refreshCachedAudioUrls === 'function') {
        refreshCachedAudioUrls().then(() => {
            if (typeof isShuffleDownloadedOnly === 'function' && isShuffleDownloadedOnly()) {
                if (shuffleMode === 1 && typeof window.rebuildCrossShuffleDeck === 'function') {
                    window.rebuildCrossShuffleDeck();
                } else if (shuffleMode === 2 && typeof generateQueue === 'function') {
                    generateQueue(false);
                }
            }
        });
    }
    if (typeof refreshCachedThumbUrls === 'function') {
        refreshCachedThumbUrls().then(() => {
            syncCachedThumbUI();
        });
    }
    if (!deferredMobileInitialLoad) {
        loadPlaylist(initialPl);
    }
    reconcileInitialPlayPauseState();

    // Background warm other playlists on desktop (mobile hydrates only already-cached DBs without fetching)
    if ('requestIdleCallback' in window) {
        requestIdleCallback(() => {
            warmRemainingPlaylists(playlistSelect ? playlistSelect.value : initialPl);
            if (typeof window.evaluateMobileGoogleSansFont === 'function') {
                window.evaluateMobileGoogleSansFont();
            }
        }, { timeout: 4000 });
    } else {
        setTimeout(() => {
            warmRemainingPlaylists(playlistSelect ? playlistSelect.value : initialPl);
            if (typeof window.evaluateMobileGoogleSansFont === 'function') {
                window.evaluateMobileGoogleSansFont();
            }
        }, 1500);
    }

    window.addEventListener('resize', () => {
        if (typeof window.isMobileClient === 'function' && !window.isMobileClient() && !window._googleSansLoaded && typeof window.loadGoogleSansFont === 'function') {
            window.loadGoogleSansFont();
        }
    });

    function warmRemainingPlaylists(activePl) {
        const isMobile = (typeof isMobileClient === 'function')
            ? isMobileClient()
            : ((typeof isMobileDevice !== 'undefined' && isMobileDevice) || (typeof window !== 'undefined' && window.innerWidth <= 800));
        const otherPlaylists = ALL_PLAYLISTS.filter(pl => pl !== activePl);
        for (const pl of otherPlaylists) {
            if (allDatabases[pl]) continue;
            if (typeof getCachedPlaylistDatabase === 'function') {
                getCachedPlaylistDatabase(pl).then(cached => {
                    if (cached && !allDatabases[pl]) {
                        if (window._crossShuffleWarmFailed) window._crossShuffleWarmFailed.delete(pl);
                        allDatabases[pl] = normalizePlaylistData(cached, pl);
                        if (typeof window.rebuildCrossShuffleDeck === 'function') {
                            window.rebuildCrossShuffleDeck();
                        }
                    }
                }).catch(() => {});
            }
            if (!isMobile && navigator.onLine !== false) {
                fetch(`${baseUrl}/${pl}/_Playlist_Database.json?t=${Date.now()}`, { cache: 'no-store' })
                    .then(r => r.ok ? r.json() : [])
                    .then(rawData => {
                        if (Array.isArray(rawData) && rawData.length > 0) {
                            if (window._crossShuffleWarmFailed) window._crossShuffleWarmFailed.delete(pl);
                            if (typeof storePlaylistDatabaseInAllCaches === 'function') {
                                storePlaylistDatabaseInAllCaches(pl, rawData);
                            }
                            allDatabases[pl] = normalizePlaylistData(rawData, pl);
                            if (typeof window.rebuildCrossShuffleDeck === 'function') {
                                window.rebuildCrossShuffleDeck();
                            }
                        } else if (!allDatabases[pl]) {
                            if (!(window._crossShuffleWarmFailed instanceof Set)) window._crossShuffleWarmFailed = new Set();
                            window._crossShuffleWarmFailed.add(pl);
                            if (typeof window.rebuildCrossShuffleDeck === 'function') {
                                window.rebuildCrossShuffleDeck();
                            }
                        }
                    })
                    .catch(() => {
                        if (!allDatabases[pl]) {
                            if (!(window._crossShuffleWarmFailed instanceof Set)) window._crossShuffleWarmFailed = new Set();
                            window._crossShuffleWarmFailed.add(pl);
                            if (typeof window.rebuildCrossShuffleDeck === 'function') {
                                window.rebuildCrossShuffleDeck();
                            }
                        }
                    });
            }
        }
    }

    let lastArtWidth = null;
    function syncArtWidth() {
        if (!albumArt || !nowPlaying) return;
        const isCollapsedMobilePill = (window.innerWidth <= 750 && !nowPlaying.classList.contains('expanded'));
        const hasVisibleArt = Boolean(
            albumArtContainer
            && albumArt.style.display !== 'none'
            && !albumArtContainer.classList.contains('no-art')
            && albumArt.getAttribute('src')
        );
        if (!hasVisibleArt || isCollapsedMobilePill) {
            if (albumArt.style.width) albumArt.style.width = '';
            if (albumArt.style.height) albumArt.style.height = '';
            if (isCollapsedMobilePill && typeof window !== 'undefined' && typeof window.clearPendingArtBox === 'function') {
                window.clearPendingArtBox();
            }
        } else if (albumArt.naturalWidth > 0 && albumArt.naturalHeight > 0) {
            const cStyle = (typeof getComputedStyle === 'function') ? getComputedStyle(albumArt) : null;
            const parsedMaxH = cStyle ? parseFloat(cStyle.maxHeight) : NaN;
            const maxW = albumArtContainer.clientWidth || (albumArtContainer.getBoundingClientRect ? albumArtContainer.getBoundingClientRect().width : 0);
            const isExpandedPlayer = nowPlaying.classList.contains('expanded');
            const maxH = isExpandedPlayer
                ? ((isFinite(parsedMaxH) && parsedMaxH > 0) ? parsedMaxH : (window.innerHeight * 0.48))
                : (albumArtContainer.clientHeight || ((isFinite(parsedMaxH) && parsedMaxH > 0) ? parsedMaxH : 0));
            const shouldScaleBox = isExpandedPlayer || (maxW > 0 && maxH > 0 && albumArt.naturalWidth < maxW && albumArt.naturalHeight < maxH);
            if (shouldScaleBox && maxW > 0 && maxH > 0) {
                const ratio = albumArt.naturalWidth / albumArt.naturalHeight;
                const targetW = Math.floor(Math.min(maxW, maxH * ratio));
                const targetH = Math.floor(targetW / ratio);
                if (targetW > 0 && targetH > 0) {
                    const wPx = `${targetW}px`;
                    const hPx = `${targetH}px`;
                    if (albumArt.style.width !== wPx) albumArt.style.width = wPx;
                    if (albumArt.style.height !== hPx) albumArt.style.height = hPx;
                }
            } else {
                if (albumArt.style.width) albumArt.style.width = '';
                if (albumArt.style.height) albumArt.style.height = '';
            }
        }
        if ((window.innerWidth <= 750 && window.innerHeight > window.innerWidth) || isCollapsedMobilePill) {
            if (lastArtWidth !== null) {
                lastArtWidth = null;
                nowPlaying.style.removeProperty('--art-width');
            }
            return;
        }
        if (albumArt.style.display !== 'none' && !albumArtContainer.classList.contains('no-art') && albumArt.src) {
            const rect = albumArt.getBoundingClientRect();
            let w = rect.width;
            if (albumArt.naturalWidth && albumArt.naturalHeight) {
                const ratio = albumArt.naturalWidth / albumArt.naturalHeight;
                w = Math.min(rect.width, rect.height * ratio);
            }
            w = Math.max(Math.round(w), 280);
            if (lastArtWidth !== w) {
                lastArtWidth = w;
                nowPlaying.style.setProperty('--art-width', `${w}px`);
            }
            return;
        }
        const isArtPendingLoad = Boolean(
            (typeof thumbsDisabled === 'undefined' || !thumbsDisabled)
            && albumArtContainer
            && !albumArtContainer.classList.contains('no-art')
            && albumArtContainer.dataset
            && albumArtContainer.dataset.targetThumbUrl
            && albumArtContainer.dataset.thumbLoadFailed !== 'true'
        );
        if (isArtPendingLoad) {
            return;
        }
        if (lastArtWidth !== null) {
            lastArtWidth = null;
            nowPlaying.style.removeProperty('--art-width');
        }
    }

    if (albumArt) {
        albumArt.addEventListener('load', () => requestAnimationFrame(syncArtWidth));
        if (window.ResizeObserver) {
            let roRafId = null;
            const ro = new ResizeObserver(() => {
                if (roRafId) return;
                roRafId = requestAnimationFrame(() => {
                    roRafId = null;
                    syncArtWidth();
                });
            });
            ro.observe(albumArt);
            if (albumArtContainer) ro.observe(albumArtContainer);
        }
    }
    window.syncArtWidth = syncArtWidth;
    if (window.ResizeObserver && playlistContainer) {
        let playlistRoRafId = null;
        let lastPlaylistWidth = 0;
        let lastPlaylistHeight = 0;
        const playlistRo = new ResizeObserver((entries) => {
            const entry = entries && entries[0];
            const cr = entry ? entry.contentRect : playlistContainer.getBoundingClientRect();
            const w = Math.round(cr.width);
            const h = Math.round(cr.height);
            if (w === lastPlaylistWidth && h === lastPlaylistHeight) return;
            lastPlaylistWidth = w;
            lastPlaylistHeight = h;
            if (playlistRoRafId) return;
            playlistRoRafId = requestAnimationFrame(() => {
                playlistRoRafId = null;
                lastStartIndex = -1;
                lastEndIndex = -1;
                if (typeof renderVirtualTracks === 'function') {
                    renderVirtualTracks();
                }
            });
        });
        playlistRo.observe(playlistContainer);
    }
    window.addEventListener('resize', () => {
        requestAnimationFrame(() => {
            syncArtWidth();
            const nowRootScrollMode = (typeof isRootScrollMode === 'function') ? isRootScrollMode() : false;
            if (nowRootScrollMode !== wasRootScrollMode) {
                wasRootScrollMode = nowRootScrollMode;
                if (typeof scrollPlaylistTo === 'function' && lastKnownPlaylistScrollTop > 0) {
                    scrollPlaylistTo(lastKnownPlaylistScrollTop);
                }
            }
            lastStartIndex = -1;
            lastEndIndex = -1;
            if (typeof renderVirtualTracks === 'function') {
                renderVirtualTracks();
            }
        });
    });
    
    // Keyboard Shortcuts (Universal)
    window.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && settingsModal && settingsModal.style.display !== 'none') {
            closeSettingsModal();
            return;
        }
        if (settingsModal && settingsModal.style.display !== 'none') {
            return;
        }

        const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);

        if (e.target === playlistSelect) {
            if (!isMobile && e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) {
                e.preventDefault();
                if (typeof playlistSelect.blur === 'function') playlistSelect.blur();
                snapToSearch(e.key);
            }
            return;
        }

        if (e.target.tagName === 'TEXTAREA' || (e.target.tagName === 'INPUT' && e.target.type !== 'range') || e.target.tagName === 'SELECT' || e.target.isContentEditable) return;

        const isRecentMediaSessionAction = () => (
            typeof window._lastMediaSessionActionTime === 'number' &&
            Date.now() - window._lastMediaSessionActionTime < 400
        );

        if (e.key === ':' || (e.key === ';' && e.shiftKey)) {
            btnPrev.click();
        } else if (e.key === '"' || (e.key === "'" && e.shiftKey)) {
            btnNext.click();
        } else if (e.key === 'ArrowLeft') {
            audioPlayer.currentTime = Math.max(0, audioPlayer.currentTime - 5);
        } else if (e.key === 'ArrowRight') {
            let dur = audioPlayer.duration;
            if (!dur || isNaN(dur) || dur === Infinity) dur = parseInt(seekBar.max) || 0;
            audioPlayer.currentTime = Math.min(dur || 0, audioPlayer.currentTime + 5);
        } else if (e.key === ' ' || e.code === 'Space') {
            if (e.repeat) {
                e.preventDefault();
                return;
            }
            if (document.activeElement && typeof document.activeElement.blur === 'function' && document.activeElement !== document.body) {
                document.activeElement.blur();
            }
            e.preventDefault();
            btnPlayPause.click();
        } else if (e.key === 'MediaPlayPause' || e.code === 'MediaPlayPause') {
            e.preventDefault();
            if (e.repeat) return;
            if (isRecentMediaSessionAction()) return;
            window._lastMediaKeyActionTime = Date.now();
            btnPlayPause.click();
        } else if (e.key === 'MediaPlay' || e.code === 'MediaPlay') {
            e.preventDefault();
            if (e.repeat) return;
            if (isRecentMediaSessionAction()) return;
            window._lastMediaKeyActionTime = Date.now();
            if (audioPlayer.paused || window.wasPausedByUser) btnPlayPause.click();
        } else if (e.key === 'MediaPause' || e.code === 'MediaPause') {
            e.preventDefault();
            if (e.repeat) return;
            if (isRecentMediaSessionAction()) return;
            window._lastMediaKeyActionTime = Date.now();
            if (!window.wasPausedByUser && (!audioPlayer.paused || audioPlayer.switching || audioPlayer._playPending || audioPlayer._pendingSeek !== null)) btnPlayPause.click();
        } else if (e.key === 'MediaTrackNext' || e.code === 'MediaTrackNext') {
            e.preventDefault();
            if (e.repeat) return;
            const nowNav = Date.now();
            if (window._lastMediaSessionNav && window._lastMediaSessionNav.dir === 'next' && (nowNav - window._lastMediaSessionNav.time) < 250) return;
            window._lastMediaKeyNav = { dir: 'next', time: nowNav };
            btnNext.click();
        } else if (e.key === 'MediaTrackPrevious' || e.code === 'MediaTrackPrevious') {
            e.preventDefault();
            if (e.repeat) return;
            const nowNav = Date.now();
            if (window._lastMediaSessionNav && window._lastMediaSessionNav.dir === 'prev' && (nowNav - window._lastMediaSessionNav.time) < 250) return;
            window._lastMediaKeyNav = { dir: 'prev', time: nowNav };
            btnPrev.click();
        } else if ((e.key === 'r' || e.key === 'R') && !e.ctrlKey && !e.altKey && !e.metaKey) {
            btnRepeat.click();
            e.preventDefault();
        } else if ((e.key === 's' || e.key === 'S') && !e.ctrlKey && !e.altKey && !e.metaKey) {
            btnShuffle.click();
            e.preventDefault();
        } else if (e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) {
            if (!isMobile) {
                e.preventDefault();
                snapToSearch(e.key);
            }
        }
    });

    // --- Settings Modal & Playback Engine Controls ---
    const settingsModal = document.getElementById("settings-modal");
    const settingsBackdrop = document.getElementById("settings-backdrop");
    const btnCloseSettings = document.getElementById("btn-close-settings");
    const mode1Radio = document.getElementById("mode-1-radio");
    const mode2Radio = document.getElementById("mode-2-radio");
    const btTimeoutContainer = document.getElementById("bt-timeout-container");
    const btTimeoutSelect = document.getElementById("bt-timeout-select");
    const btTimeoutCustom = document.getElementById("bt-timeout-custom");
    const btnModalReload = document.getElementById("btn-modal-reload");
    const btnModalInstall = document.getElementById("btn-modal-install");
    const btnModalUpdate = document.getElementById("btn-modal-update");

    function openSettingsModal() {
        const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
        const currentMode = isMobile ? (window.playbackMode || 'mode1') : 'mode1';
        if (currentMode === 'mode2') {
            if (mode2Radio) mode2Radio.checked = true;
            if (btTimeoutContainer) btTimeoutContainer.style.display = 'block';
        } else {
            if (mode1Radio) mode1Radio.checked = true;
            if (btTimeoutContainer) btTimeoutContainer.style.display = 'none';
        }

        if (!isMobile) {
            if (mode2Radio) {
                mode2Radio.disabled = true;
                mode2Radio.checked = false;
                const mode2Label = mode2Radio.closest('.settings-radio-label');
                if (mode2Label) {
                    mode2Label.style.opacity = '0.5';
                    mode2Label.style.cursor = 'not-allowed';
                    const subtext = mode2Label.querySelector('.settings-radio-subtext');
                    if (subtext && !subtext.dataset.origText) {
                        subtext.dataset.origText = subtext.textContent;
                        subtext.textContent = 'Optimized for mobile devices only (unavailable on desktop)';
                    }
                }
            }
        }

        const standardTimeouts = ['3'];
        const currentTimeout = (typeof window.btTimeoutMins !== 'undefined' && window.btTimeoutMins !== null)
            ? String(window.btTimeoutMins).trim()
            : '3';

        if (standardTimeouts.includes(currentTimeout)) {
            if (btTimeoutSelect) btTimeoutSelect.value = currentTimeout;
            if (btTimeoutCustom) btTimeoutCustom.style.display = 'none';
        } else {
            if (btTimeoutSelect) btTimeoutSelect.value = 'custom';
            if (btTimeoutCustom) {
                btTimeoutCustom.style.display = 'block';
                btTimeoutCustom.value = currentTimeout;
            }
        }

        const shuffleDownloadedContainer = document.getElementById("shuffle-downloaded-container");
        const toggleShuffleDownloaded = document.getElementById("toggle-shuffle-downloaded");
        if (shuffleDownloadedContainer) {
            shuffleDownloadedContainer.style.display = isMobile ? 'block' : 'none';
        }
        if (toggleShuffleDownloaded) {
            toggleShuffleDownloaded.checked = (typeof isShuffleDownloadedOnly === 'function') && isShuffleDownloadedOnly();
        }

        if (settingsModal) settingsModal.style.display = 'block';
        if (settingsBackdrop) settingsBackdrop.style.display = 'block';
    }

    function closeSettingsModal() {
        if (settingsModal) settingsModal.style.display = 'none';
        if (settingsBackdrop) settingsBackdrop.style.display = 'none';
        if (document.activeElement && typeof document.activeElement.blur === 'function') {
            document.activeElement.blur();
        }
    }

    window.openSettingsModal = openSettingsModal;
    window.closeSettingsModal = closeSettingsModal;

    if (btnCloseSettings) {
        btnCloseSettings.addEventListener("click", closeSettingsModal);
    }

    if (settingsBackdrop) {
        settingsBackdrop.addEventListener("click", closeSettingsModal);
    }

    const modeRadios = document.querySelectorAll('input[name="playback-mode"]');
    modeRadios.forEach(radio => {
        radio.addEventListener("change", () => {
            const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
            const checkedRadio = document.querySelector('input[name="playback-mode"]:checked');
            let newMode = checkedRadio ? checkedRadio.value : 'mode1';
            if (!isMobile) {
                newMode = 'mode1';
                if (mode1Radio) mode1Radio.checked = true;
                if (mode2Radio) mode2Radio.checked = false;
            }
            if (typeof togglePlaybackMode === 'function') {
                togglePlaybackMode(newMode);
            }
            if (newMode === 'mode2' && typeof initLiveAudioAnchor === 'function') {
                initLiveAudioAnchor();
            }
        });
    });

    if (typeof togglePlaybackMode === 'function') {
        togglePlaybackMode('mode1');
    }

    if (btTimeoutSelect) {
        btTimeoutSelect.addEventListener("change", (e) => {
            if (e.target.value === 'custom') {
                if (btTimeoutCustom) {
                    btTimeoutCustom.style.display = 'block';
                    btTimeoutCustom.focus();
                    const M = parseInt(btTimeoutCustom.value, 10);
                    if (!isNaN(M) && M >= 1 && M <= 1440) {
                        window.btTimeoutMins = String(M);
                        if (typeof window.setStoredSetting === 'function') {
                            window.setStoredSetting('yt_bt_timeout_mins', String(M));
                        } else if (typeof setStoredSetting === 'function') {
                            setStoredSetting('yt_bt_timeout_mins', String(M));
                        }
                        if (window.playbackMode === 'mode2' && typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused) {
                            if (typeof armAutoKillWatchdog === 'function') armAutoKillWatchdog();
                        }
                    }
                }
            } else {
                if (btTimeoutCustom) btTimeoutCustom.style.display = 'none';
                window.btTimeoutMins = e.target.value;
                if (typeof window.setStoredSetting === 'function') {
                    window.setStoredSetting('yt_bt_timeout_mins', e.target.value);
                } else if (typeof setStoredSetting === 'function') {
                    setStoredSetting('yt_bt_timeout_mins', e.target.value);
                }
                if (window.playbackMode === 'mode2' && typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused) {
                    if (typeof armAutoKillWatchdog === 'function') armAutoKillWatchdog();
                }
            }
        });
    }

    if (btTimeoutCustom) {
        const handleCustomTimeoutInput = (e) => {
            const M = parseInt(e.target.value, 10);
            if (!isNaN(M) && M >= 1 && M <= 1440) {
                window.btTimeoutMins = String(M);
                if (typeof window.setStoredSetting === 'function') {
                    window.setStoredSetting('yt_bt_timeout_mins', String(M));
                } else if (typeof setStoredSetting === 'function') {
                    setStoredSetting('yt_bt_timeout_mins', String(M));
                }
                if (window.playbackMode === 'mode2' && typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused) {
                    if (typeof armAutoKillWatchdog === 'function') armAutoKillWatchdog();
                }
            }
        };
        btTimeoutCustom.addEventListener("input", handleCustomTimeoutInput);
        btTimeoutCustom.addEventListener("change", handleCustomTimeoutInput);
    }

    const toggleShuffleDownloaded = document.getElementById("toggle-shuffle-downloaded");
    if (toggleShuffleDownloaded) {
        toggleShuffleDownloaded.addEventListener("change", (e) => {
            const isChecked = e.target.checked;
            if (typeof window.setStoredSetting === 'function') {
                window.setStoredSetting('yt_shuffle_downloaded_only', isChecked ? 'true' : 'false');
            } else if (typeof setStoredSetting === 'function') {
                setStoredSetting('yt_shuffle_downloaded_only', isChecked ? 'true' : 'false');
            }
            if (typeof refreshCachedAudioUrls === 'function') {
                refreshCachedAudioUrls().then(() => {
                    if (shuffleMode === 1 && typeof window.rebuildCrossShuffleDeck === 'function') {
                        crossShuffleHistory = [];
                        crossShufflePos = -1;
                        crossShuffleFrontier = -1;
                        window.rebuildCrossShuffleDeck();
                    } else if (shuffleMode === 2 && typeof generateQueue === 'function') {
                        playQueueFrontier = -1;
                        generateQueue(false);
                    }
                });
            }
        });
    }

    if (btnModalReload) {
        btnModalReload.addEventListener("click", () => {
            reloadPlaylistDatabases();
            closeSettingsModal();
        });
    }

    if (btnModalInstall) {
        btnModalInstall.addEventListener("click", () => {
            installPwaApp();
            closeSettingsModal();
        });
    }

    let isUpdatingSite = false;

    async function executeSitePurgeAndReload(swRegistration = null) {
        const textUpdate = document.getElementById("text-modal-update");
        if (textUpdate) textUpdate.textContent = "Reloading...";

        // 1. Flush playback and session state to IDB & localStorage
        if (typeof flushLastPlayedState === 'function') {
            flushLastPlayedState();
        } else if (typeof saveLastPlayedState === 'function') {
            saveLastPlayedState();
        }

        const hasSwApi = (typeof navigator !== 'undefined' && 'serviceWorker' in navigator);
        const pendingWorker = swRegistration ? (swRegistration.waiting || swRegistration.installing) : null;
        const initialController = hasSwApi ? navigator.serviceWorker.controller : null;
        let controllerChanged = false;
        let cachePurgeDone = false;
        let installingFailed = Boolean(pendingWorker && pendingWorker.state === 'redundant');
        let reloaded = false;
        let reloadTimer = null;
        let onControllerChange = null;

        const doReload = () => {
            if (reloaded) return;
            reloaded = true;
            if (reloadTimer) {
                clearTimeout(reloadTimer);
                reloadTimer = null;
            }
            if (hasSwApi && onControllerChange) {
                try { navigator.serviceWorker.removeEventListener('controllerchange', onControllerChange); } catch (e) {}
            }
            try {
                const updateUrl = new URL(window.location.href);
                updateUrl.searchParams.set('v', Date.now());
                window.location.replace(updateUrl.toString());
            } catch (e) {
                window.location.href = window.location.origin + window.location.pathname;
            }
        };

        // Attach controllerchange before SKIP_WAITING or cache purge so fast skipWaiting() cannot race past it
        const shouldWaitForController = Boolean(hasSwApi && pendingWorker && !installingFailed);
        if (shouldWaitForController) {
            onControllerChange = () => {
                controllerChanged = true;
                if (cachePurgeDone) {
                    doReload();
                }
            };
            navigator.serviceWorker.addEventListener('controllerchange', onControllerChange, { once: true });
        }

        // 2. Activate waiting/installing service worker if present
        if (swRegistration) {
            if (swRegistration.waiting) {
                try { swRegistration.waiting.postMessage({ type: 'SKIP_WAITING' }); } catch (e) {}
            } else if (swRegistration.installing) {
                const installingWorker = swRegistration.installing;
                if (installingWorker.state === 'redundant') {
                    installingFailed = true;
                } else if (installingWorker.state !== 'installed' && installingWorker.state !== 'activated') {
                    await new Promise((resolve) => {
                        let settled = false;
                        const finish = () => {
                            if (settled) return;
                            settled = true;
                            clearTimeout(installTimer);
                            installingWorker.removeEventListener('statechange', onState);
                            resolve();
                        };
                        const onState = () => {
                            if (installingWorker.state === 'redundant') {
                                installingFailed = true;
                                finish();
                            } else if (installingWorker.state === 'installed' || installingWorker.state === 'activated') {
                                finish();
                            }
                        };
                        const installTimer = setTimeout(finish, 3500);
                        installingWorker.addEventListener('statechange', onState);
                    });
                }
                if (!installingFailed) {
                    try { installingWorker.postMessage({ type: 'SKIP_WAITING' }); } catch (e) {}
                }
            }
        }

        // 3. Purge stale application caches while strictly preserving active cache, media, artwork, databases, and shell cache
        if (window.caches) {
            try {
                const keys = await caches.keys();
                for (const key of keys) {
                    // Only purge older cache versions; preserve active build caches and permanent shell cache
                    if (key.startsWith('yt-player-cache') && key !== 'yt-player-cache-v153' && !key.includes('-main-') && !key.includes('-dev-') && key !== 'yt-player-shell-v1' && key !== 'yt-player-shell-dev-v1') {
                        await caches.delete(key);
                    }
                }
            } catch (cacheErr) {
                console.warn("Static cache purge error:", cacheErr);
            }
        }

        // 4. Message active controller to purge its in-memory core asset cache
        if (hasSwApi && navigator.serviceWorker.controller) {
            try {
                navigator.serviceWorker.controller.postMessage({ type: 'PURGE_STATIC_CACHE' });
            } catch (e) {}
        }

        cachePurgeDone = true;

        // 5. Cache-busted reload immediately when no SW transition is pending or controller already switched
        const alreadySwitched = controllerChanged || (hasSwApi && navigator.serviceWorker.controller !== initialController);
        if (!shouldWaitForController || installingFailed || alreadySwitched) {
            doReload();
            return;
        }

        reloadTimer = setTimeout(doReload, 2000);
    }

    async function updateSiteApp() {
        if (isUpdatingSite) return;

        const btnUpdate = document.getElementById("btn-modal-update");
        const textUpdate = document.getElementById("text-modal-update");

        const syncUpdateDownloadCue = (active) => {
            if (typeof setDownloadButtonState !== 'function') return;
            if (active) {
                setDownloadButtonState('active', "Updating site...");
            } else if (typeof isDownloadingPlaylist === 'undefined' || !isDownloadingPlaylist) {
                setDownloadButtonState('idle');
            }
        };

        const setButtonState = (state, message = "") => {
            if (state === 'updating') {
                syncUpdateDownloadCue(true);
            } else if (state === 'idle' || state === 'error') {
                syncUpdateDownloadCue(false);
            }
            if (!btnUpdate) return;
            btnUpdate.classList.remove("updating", "success", "error");

            if (state === 'idle') {
                btnUpdate.disabled = false;
                btnUpdate.style.opacity = '1';
                btnUpdate.style.cursor = 'pointer';
                if (textUpdate) textUpdate.textContent = message || "Update Site";
            } else if (state === 'updating') {
                btnUpdate.disabled = true;
                btnUpdate.style.opacity = '0.8';
                btnUpdate.style.cursor = 'wait';
                btnUpdate.classList.add("updating");
                if (textUpdate) textUpdate.textContent = message;
            } else if (state === 'success') {
                btnUpdate.disabled = false;
                btnUpdate.style.opacity = '1';
                btnUpdate.classList.add("success");
                if (textUpdate) textUpdate.textContent = message;
            } else if (state === 'error') {
                btnUpdate.disabled = false;
                btnUpdate.style.opacity = '1';
                btnUpdate.classList.add("error");
                if (textUpdate) textUpdate.textContent = message;
            }
        };

        // Guard against offline state
        if (typeof navigator !== 'undefined' && navigator.onLine === false) {
            setButtonState('error', "Offline - cannot update");
            setTimeout(() => setButtonState('idle', "Update Site"), 3000);
            return;
        }

        isUpdatingSite = true;
        setButtonState('updating', "Updating site...");

        // Safety timeout to prevent infinite hang
        const safetyTimer = setTimeout(() => {
            if (isUpdatingSite) {
                console.warn("Update timed out; forcing refresh");
                executeSitePurgeAndReload();
            }
        }, 10000);

        try {
            // Save state immediately
            if (typeof flushLastPlayedState === 'function') {
                flushLastPlayedState();
            } else if (typeof saveLastPlayedState === 'function') {
                saveLastPlayedState();
            }

            // Always refresh the service worker from the network, regardless of the current version
            let swRegistration = null;
            if ('serviceWorker' in navigator) {
                try {
                    const scopePath = (window.location.pathname === '/dev' || window.location.pathname.startsWith('/dev/')) ? '/dev/' : '/';
                    swRegistration = await navigator.serviceWorker.getRegistration(new URL(scopePath, window.location.origin).href);
                    if (swRegistration) {
                        await swRegistration.update();
                    }
                } catch (swErr) {
                    console.warn("ServiceWorker update refresh error:", swErr);
                }
            }

            clearTimeout(safetyTimer);

            setButtonState('updating', "Applying update...");
            await executeSitePurgeAndReload(swRegistration);
        } catch (err) {
            clearTimeout(safetyTimer);
            isUpdatingSite = false;
            console.error("Site update error:", err);
            setButtonState('error', "Update failed - retry");
            setTimeout(() => setButtonState('idle', "Update Site"), 3000);
        }
    }

    window.updateSiteApp = updateSiteApp;

    if (btnModalUpdate) {
        btnModalUpdate.addEventListener("click", () => {
            updateSiteApp();
        });
    }

    // --- Universal 20px Edge-Triggered Fast Scroller Engine ---
    const fastScroller = document.getElementById("fast-scroller");
    const fastThumb = document.getElementById("fast-scroll-thumb");
    const fastBubble = document.getElementById("fast-scroll-bubble");
    const fastBadge = document.getElementById("fast-scroll-badge");
    const fastTitle = document.getElementById("fast-scroll-title");

    let isFastScrolling = false;
    let lastHapticTrack = -1;

    function getFastScrollBounds() {
        const rootScroll = (typeof isRootScrollMode === 'function') && isRootScrollMode();
        if (rootScroll) {
            const headerEl = document.querySelector('.header');
            const boundsTop = headerEl ? Math.max(0, headerEl.getBoundingClientRect().bottom) : 0;
            const winH = window.innerHeight || document.documentElement.clientHeight || 400;
            const boundsBottom = (nowPlaying && !nowPlaying.classList.contains('expanded'))
                ? Math.min(winH, Math.max(boundsTop + 100, nowPlaying.getBoundingClientRect().top - 4))
                : winH;
            return {
                isRoot: true,
                top: boundsTop,
                height: Math.max(100, boundsBottom - boundsTop),
                right: window.innerWidth,
                topOffset: boundsTop
            };
        }
        const rect = playlistContainer.getBoundingClientRect();
        const parentRect = playlistContainer.offsetParent ? playlistContainer.offsetParent.getBoundingClientRect() : rect;
        return {
            isRoot: false,
            top: rect.top,
            height: rect.height,
            right: rect.right,
            topOffset: rect.top - parentRect.top
        };
    }

    function updateFastScrollPosition(clientY) {
        if (!playlistContainer || !filteredIndices || filteredIndices.length === 0) return;
        const bounds = getFastScrollBounds();
        const relativeY = Math.max(0, Math.min(clientY - bounds.top, bounds.height));
        const ratio = bounds.height > 0 ? relativeY / bounds.height : 0;

        // 1. Instant Virtual Scroll Dispatch
        if (bounds.isRoot) {
            const maxScroll = (typeof getPlaylistMaxScroll === 'function') ? getPlaylistMaxScroll() : Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
            const targetScroll = ratio * maxScroll;
            lastKnownPlaylistScrollTop = targetScroll;
            if (typeof scrollPlaylistTo === 'function') {
                scrollPlaylistTo(targetScroll);
            }
            if (typeof renderVirtualTracks === 'function') {
                lastStartIndex = -1;
                renderVirtualTracks();
            }
        } else {
            const maxScroll = playlistContainer.scrollHeight - playlistContainer.clientHeight;
            playlistContainer.scrollTop = ratio * maxScroll;
            lastKnownPlaylistScrollTop = playlistContainer.scrollTop;
        }

        // 2. Track & Title Resolution (Topmost track currently in view)
        const currentScrollTop = bounds.isRoot && (typeof getPlaylistScrollTop === 'function')
            ? getPlaylistScrollTop()
            : playlistContainer.scrollTop;
        const topTrackIndex = Math.min(filteredIndices.length - 1, Math.max(0, Math.floor(currentScrollTop / ITEM_HEIGHT)));
        const targetItem = filteredIndices[topTrackIndex];
        const track = currentPlaylistData ? currentPlaylistData[targetItem.index] : null;

        if (track) {
            const isFilterActive = searchInput && searchInput.value.trim().length > 0;
            fastBadge.textContent = isFilterActive 
                ? `MATCH #${topTrackIndex + 1} OF ${filteredIndices.length}`
                : `#${topTrackIndex + 1} / ${filteredIndices.length}`;
            fastTitle.textContent = track.title || "Unknown Title";

            // Micro-haptic pulse on track step (mobile only)
            if (topTrackIndex !== lastHapticTrack) {
                lastHapticTrack = topTrackIndex;
                if (typeof navigator.vibrate === 'function') navigator.vibrate(3);
            }
        }

        // 3. Thumb & Bubble Alignment (with safety padding so bubble never clips viewport edges)
        const topOffset = bounds.topOffset;
        const thumbHeight = 36;
        const thumbTop = topOffset + Math.max(0, Math.min(relativeY - (thumbHeight / 2), bounds.height - thumbHeight));
        fastThumb.style.top = `${thumbTop}px`;

        const bubbleClampY = topOffset + Math.max(30, Math.min(relativeY, bounds.height - 30));
        fastBubble.style.top = `${bubbleClampY}px`;
    }

    if (fastScroller) {
        fastScroller.addEventListener("pointerdown", (e) => {
            if (e.button !== 0) return;
            const bounds = getFastScrollBounds();
            if (bounds.isRoot && (e.clientY < bounds.top || e.clientY > bounds.top + bounds.height)) return;
            // Strict 20px edge hit-test gate
            if (e.clientX >= bounds.right - 20 && e.clientX <= bounds.right + 2) {
                isFastScrolling = true;
                fastScroller.classList.add("active");
                fastBubble.style.display = "flex";
                fastBubble.classList.add("active");
                fastScroller.setPointerCapture(e.pointerId);
                updateFastScrollPosition(e.clientY);
                e.preventDefault();
            }
        });

        fastScroller.addEventListener("pointermove", (e) => {
            if (isFastScrolling) {
                updateFastScrollPosition(e.clientY);
                e.preventDefault();
            }
        });

        const stopFastScroll = (e) => {
            if (isFastScrolling) {
                isFastScrolling = false;
                fastScroller.classList.remove("active");
                fastBubble.classList.remove("active");
                fastBubble.style.display = "none";
                try { fastScroller.releasePointerCapture(e.pointerId); } catch (err) {}
                lastHapticTrack = -1;
            }
        };

        fastScroller.addEventListener("pointerup", stopFastScroll);
        fastScroller.addEventListener("pointercancel", stopFastScroll);
    }

    // Simple Playlist Scroll Arrow Engine
    const playlistScrollArrow = document.getElementById("playlist-scroll-arrow");
    const playlistArrowUp = document.getElementById("playlist-arrow-up");
    const playlistArrowDown = document.getElementById("playlist-arrow-down");

    function updatePlaylistScrollArrow() {
        const arrowBtn = (typeof playlistScrollArrow !== 'undefined' && playlistScrollArrow) 
            ? playlistScrollArrow 
            : document.getElementById("playlist-scroll-arrow");
        if (!arrowBtn || !playlistContainer) return;
        const targetPlayer = (typeof nowPlaying !== 'undefined' && nowPlaying) 
            ? nowPlaying 
            : document.getElementById("now-playing");
        const isExpanded = !!(targetPlayer && targetPlayer.classList.contains("expanded"));
        if (isExpanded) {
            arrowBtn.style.display = "none";
            const altToggle = document.getElementById("playlist-toggle") || document.getElementById("btn-playlist");
            if (altToggle) altToggle.style.display = "none";
            return;
        }
        arrowBtn.style.display = "";
        const altToggle = document.getElementById("playlist-toggle") || document.getElementById("btn-playlist");
        if (altToggle) altToggle.style.display = "";
        const upSvg = (typeof playlistArrowUp !== 'undefined' && playlistArrowUp) 
            ? playlistArrowUp 
            : document.getElementById("playlist-arrow-up");
        const downSvg = (typeof playlistArrowDown !== 'undefined' && playlistArrowDown) 
            ? playlistArrowDown 
            : document.getElementById("playlist-arrow-down");
        const isScrolled = (typeof isRootScrollMode === 'function' && isRootScrollMode())
            ? ((typeof getPlaylistScrollTop === 'function' ? getPlaylistScrollTop() : (window.scrollY || 0)) > 2)
            : (playlistContainer.scrollTop > 2);
        if (upSvg && downSvg) {
            upSvg.style.display = isScrolled ? "block" : "none";
            downSvg.style.display = isScrolled ? "none" : "block";
        }
        arrowBtn.setAttribute("aria-label", isScrolled ? "Scroll to top" : "Scroll to bottom");
    }

    if (playlistScrollArrow && playlistContainer) {
        playlistContainer.addEventListener("scroll", updatePlaylistScrollArrow, { passive: true });
        window.addEventListener("scroll", () => {
            if (typeof isRootScrollMode === 'function' && isRootScrollMode()) {
                updatePlaylistScrollArrow();
            }
        }, { passive: true });
        window.addEventListener("resize", updatePlaylistScrollArrow, { passive: true });
        if (typeof MutationObserver !== "undefined" && nowPlaying) {
            const playerObserver = new MutationObserver(() => {
                updatePlaylistScrollArrow();
            });
            playerObserver.observe(nowPlaying, { attributes: true, attributeFilter: ["class"] });
        }
        updatePlaylistScrollArrow();

        playlistScrollArrow.addEventListener("click", (e) => {
            e.stopPropagation();
            if (typeof isRootScrollMode === 'function' && isRootScrollMode()) {
                const currentTop = (typeof getPlaylistScrollTop === 'function') ? getPlaylistScrollTop() : (window.scrollY || 0);
                const maxScroll = (typeof getPlaylistMaxScroll === 'function') ? getPlaylistMaxScroll() : document.documentElement.scrollHeight;
                if (currentTop > 2) {
                    scrollPlaylistTo(0);
                    lastKnownPlaylistScrollTop = 0;
                } else {
                    scrollPlaylistTo(maxScroll);
                    lastKnownPlaylistScrollTop = maxScroll;
                }
                updatePlaylistScrollArrow();
                return;
            }
            if (playlistContainer.scrollTop > 2) {
                playlistContainer.scrollTo({ top: 0, behavior: "instant" });
                playlistContainer.scrollTop = 0;
            } else {
                playlistContainer.scrollTo({ top: playlistContainer.scrollHeight, behavior: "instant" });
                playlistContainer.scrollTop = playlistContainer.scrollHeight;
            }
        });
    }
    window.updatePlaylistScrollArrow = updatePlaylistScrollArrow;

    // PWA Install Prompt Listener
    window.addEventListener('beforeinstallprompt', (e) => {
        e.preventDefault();
        deferredPrompt = e;
    });

    // Temporary passive diagnostic listeners for mobile volume-0 and Reddit-vs-Twitter tracing.
    if (typeof window._logInterruptDiag === 'function') {
        window._logInterruptDiag('init', {
            ua: (typeof navigator !== 'undefined' ? navigator.userAgent : null),
            isMobile: (typeof isMobileDevice !== 'undefined' ? Boolean(isMobileDevice) : null),
        });
        document.addEventListener('visibilitychange', () => {
            window._logInterruptDiag('doc:visibilitychange');
        });
        window.addEventListener('pageshow', () => {
            window._logInterruptDiag('win:pageshow');
        });
        window.addEventListener('focus', () => {
            window._logInterruptDiag('win:focus');
        });
        window.addEventListener('blur', () => {
            window._logInterruptDiag('win:blur');
        });
        window.addEventListener('online', () => {
            window._logInterruptDiag('win:online');
        });
        window.addEventListener('offline', () => {
            window._logInterruptDiag('win:offline');
        });
        window.addEventListener('keydown', (e) => {
            const k = e && (e.key || e.code);
            if (k === 'MediaPlayPause' || k === 'MediaPlay' || k === 'MediaPause' || k === 'MediaTrackNext' || k === 'MediaTrackPrevious' || k === 'AudioVolumeUp' || k === 'AudioVolumeDown' || k === 'AudioVolumeMute') {
                window._logInterruptDiag('key:media', { key: k, repeat: Boolean(e.repeat) });
            }
        }, true);
        if (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.addEventListener === 'function') {
            audioPlayer.addEventListener('play', () => {
                window._logInterruptDiag('main:audio-play');
            });
            audioPlayer.addEventListener('pause', () => {
                window._logInterruptDiag('main:audio-pause-post');
            });
        }
    }
});
