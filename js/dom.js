    const playlistSelect = document.getElementById("playlist-select");
    const playlistSelectContainer = document.getElementById("playlist-select-container") || (playlistSelect && playlistSelect.parentElement);
    const searchInput = document.getElementById("search-input");
    const btnRemoteSearch = document.getElementById("btn-remote-search");
    const iconSearchGlass = document.getElementById("icon-search-glass");
    const iconSearchSpinner = document.getElementById("icon-search-spinner");
    const playlistContainer = document.getElementById("playlist-container");
    const playlistMessage = document.getElementById("playlist-message");
    const trackList = document.getElementById("track-list");
    const ephemeralSearchContainer = document.getElementById("ephemeral-search-container");

    class DualAudioPingPong extends EventTarget {
        constructor() {
            super();
            this.active = document.getElementById("audio-player-1");
            this.switching = false;
            this._endedFired = false;
            this.lastKnownTime = 0;
            this._currentUrl = '';
            this._lastExecutedUrl = '';
            this._mseEnabled = false;
            this._msePoisoned = false;
            this._isDirectAudio = false;
            this._mediaSourceUrl = null;
            this._pendingSeek = null;
            this._pendingSeekUrl = '';
            this._seekingTo = null;
            this._expectedDuration = 0;
            this._streamAbortController = null;
            this._streamId = 0;
            this._streamDone = false;
            this._isBufferStalled = false;
            this._triggerBufferRecovery = null;
            this._preventAutoplay = false;
            this._lastChunkAt = 0;
            this._playPending = false;
            this._playSeq = 0;
            this._resolveMseReady = null;
            this._activeInitialFetch = false;
            this._initialRecoveryAutoCount = 0;
            this._isSwitchCoroutineRunning = false;
            this._pendingSwitchArgs = null;
            this._switchDrainPromise = null;
            this._gainCtx = null;
            this._gainSource = null;
            this._gainNode = null;
            this._gainInitFailed = false;
            this._gainSilenced = false;
            this._pauseFadeSeq = 0;
            this._pauseCommitTimer = null;
            this._pauseCommitHandledAt = 0;
            this._pendingDeferredPauseEvents = 0;
            this._resumeRampUntilCtxTime = 0;
            this._visibilityGainListenerBound = false;

            this.events = ['play', 'playing', 'pause', 'error', 'loadedmetadata',
                           'timeupdate', 'seeked', 'ratechange', 'progress',
                           'waiting', 'canplay', 'ended', 'durationchange'];

            this.forwardEvent = (e) => {
                const _isDiagEvt = (e && (e.type === 'play' || e.type === 'playing' || e.type === 'pause' || e.type === 'ratechange' || e.type === 'waiting' || e.type === 'error' || e.type === 'ended'));
                const _emitDiag = (extra) => {
                    if (_isDiagEvt && typeof window !== 'undefined' && typeof window._logInterruptDiag === 'function') {
                        window._logInterruptDiag('active:' + e.type, extra);
                    }
                };
                if (!this.switching) {
                    if (this._preventAutoplay && (e.type === 'play' || e.type === 'playing')) {
                        _emitDiag({ swallowed: true, reason: 'preventAutoplay' });
                        return;
                    }
                    if (e.type === 'pause' && this._pendingDeferredPauseEvents > 0) {
                        this._pendingDeferredPauseEvents--;
                        if (!window.wasPausedByUser) {
                            _emitDiag({ swallowed: true, reason: 'deferredPause' });
                            return;
                        }
                    }
                    if (e.type === 'playing') {
                        this._pendingDeferredPauseEvents = 0;
                    }
                    _emitDiag({ swallowed: false });
                    if (e.type === 'error' && !this._isDirectAudio && this.active && this.active.error && this.active.error.code !== 1) {
                        this._msePoisoned = true;
                    }
                    if (e.type === 'error' && this._isDirectAudio && this._currentUrl) {
                        const isOff = (typeof navigator !== 'undefined' && navigator.onLine === false);
                        if (isOff || !this._streamDone) {
                            this._streamDone = false;
                            this._armInitialBufferRecovery(this._currentUrl, this._streamId, this._expectedDuration || 0);
                        }
                    }
                    if (e.type === 'waiting') {
                        const ct = this.active.currentTime;
                        const dur = this.active.duration || this._expectedDuration || 0;
                        const buff = (!this._isDirectAudio && this._mseEnabled && this._sourceBuffer)
                            ? this._sourceBuffer.buffered
                            : this.active.buffered;
                        let currentRangeEnd = 0;
                        if (buff && buff.length > 0) {
                            for (let i = 0; i < buff.length; i++) {
                                if (ct >= buff.start(i) - 0.5 && ct <= buff.end(i) + 0.5) {
                                    currentRangeEnd = buff.end(i);
                                    break;
                                }
                            }
                            if (currentRangeEnd === 0) {
                                currentRangeEnd = buff.end(buff.length - 1);
                            }
                        }
                        const isUnderrun = (currentRangeEnd <= ct + 0.5);

                        if (!this.active.paused && isUnderrun) {
                            this._isBufferStalled = true;
                        }
                        if (dur > 0 && ct < dur - 1.5) {
                            if (!this._isDirectAudio && !this._streamDone) {
                                if (isUnderrun) {
                                    if (this._pendingSeek === null) {
                                        const isActivelyStreaming = (this._lastChunkAt > 0 && Date.now() - this._lastChunkAt < 2500);
                                        if (!isActivelyStreaming) {
                                            if (typeof this._triggerBufferRecovery === 'function') {
                                                this._triggerBufferRecovery();
                                            } else if (this._currentUrl) {
                                                this.recoverTrack(this._currentUrl);
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    if (e.type === 'playing' || e.type === 'play' || e.type === 'pause') {
                        this._isBufferStalled = false;
                    }
                    if (e.type === 'play' || e.type === 'playing') {
                        this._resumeGainIfNeeded(false);
                    }
                    if (e.type === 'playing' || e.type === 'error' || e.type === 'ended' || (e.type === 'pause' && (window.wasPausedByUser || this._preventAutoplay || this._pendingSeek === null))) {
                        this._playPending = false;
                    }
                    if (e.type === 'timeupdate') {
                        if (this._pendingSeek !== null) return;
                        if (!this._preventAutoplay && !window.wasPausedByUser && this.active && !this.active.paused) {
                            if (this._gainCtx && (this._gainCtx.state === 'suspended' || this._gainCtx.state === 'interrupted') && !window.isCallActive) {
                                try { this._gainCtx.resume().catch(() => {}); } catch (err) {}
                            }
                            if (this._gainNode && (this._gainSilenced || (typeof this._gainNode.gain.value === 'number' && this._gainNode.gain.value < 0.99))) {
                                this._resumeGainIfNeeded(false);
                            }
                        }
                        const ct = this.active.currentTime;
                        const dur = this.active.duration || this._expectedDuration || 0;
                        if (this._isBufferStalled && !this.active.paused && !this.active.seeking && !window.wasPausedByUser && ct > this.lastKnownTime && this.active.readyState >= 3) {
                            this._isBufferStalled = false;
                        }
                        if (dur > 0 && ct < dur - 1.0) {
                            this._endedFired = false;
                        }

                        // ONLY use demuxed buffer end once the ENTIRE audio stream has finished downloading
                        let effectiveEnd = dur;
                        if (!this._isDirectAudio && this._mseEnabled && this._streamDone && this._sourceBuffer && this._sourceBuffer.buffered.length > 0) {
                            const buffEnd = this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1);
                            if (buffEnd > 0 && (dur <= 0 || buffEnd >= dur - 15)) {
                                effectiveEnd = Math.min(dur, buffEnd);
                            }
                        }

                        // Fire 'ended' ONLY when playback reaches the end of the song
                        if (effectiveEnd > 0 && this.lastKnownTime > 0 && !this.active.seeking) {
                            if (!this._endedFired && ct >= effectiveEnd - 0.6) {
                                if (!this._streamDone && this._expectedDuration > 0 && effectiveEnd < this._expectedDuration - 3.5) {
                                    this._isBufferStalled = true;
                                    if (typeof this._triggerBufferRecovery === 'function') {
                                        this._triggerBufferRecovery();
                                    } else if (this._currentUrl) {
                                        this.recoverTrack(this._currentUrl);
                                    }
                                    return;
                                }
                                this._endedFired = true;
                                this.dispatchEvent(new Event('ended'));
                                return;
                            }
                        }
                        this.lastKnownTime = ct;
                    }

                    if (e.type === 'seeked') {
                        this._seekingTo = null;
                        if (this._pendingSeek !== null && this.active && !this.active.seeking && !this._preventAutoplay && !window.wasPausedByUser) {
                            const dur = this._expectedDuration || (this.active && this.active.duration) || 0;
                            const isEndSeekTarget = (dur > 0 && this._pendingSeek >= dur - 0.6);
                            const landed = (typeof this.active.currentTime === 'number' && isFinite(this.active.currentTime)) ? this.active.currentTime : this._pendingSeek;
                            if ((!isEndSeekTarget || this._streamDone) && Math.abs(landed - this._pendingSeek) <= 1.0) {
                                this._pendingSeek = null;
                                this._pendingSeekUrl = '';
                                this._isBufferStalled = false;
                                this.lastKnownTime = landed;
                                if (typeof lastRenderTime !== 'undefined') lastRenderTime = -1;
                                if (typeof updateMediaSessionPosition === 'function') {
                                    updateMediaSessionPosition(landed, dur > 0 ? dur : null, 1.0, true);
                                }
                            }
                        }
                    }

                    if (e.type === 'ended') {
                        if (this._pendingSeek !== null) return;
                        if (!this._streamDone && this._expectedDuration > 0 && this.active.currentTime < this._expectedDuration - 3.5) {
                            this._isBufferStalled = true;
                            if (typeof this._triggerBufferRecovery === 'function') {
                                this._triggerBufferRecovery();
                            } else if (this._currentUrl) {
                                this.recoverTrack(this._currentUrl);
                            }
                            return;
                        }
                        if (!this._endedFired) {
                            this._endedFired = true;
                            this.dispatchEvent(new Event('ended'));
                            return;
                        }
                        return;
                    }

                    // Fallback: If browser stalls at the end of a COMPLETED stream, trigger auto-advance
                    if (e.type === 'waiting' && this._streamDone && !this._endedFired) {
                        const ct = this.active.currentTime;
                        const dur = this.active.duration || this._expectedDuration || 0;
                        if (dur > 0 && ct >= dur - 1.5) {
                            this._endedFired = true;
                            this.dispatchEvent(new Event('ended'));
                            return;
                        }
                    }

                    this.dispatchEvent(new Event(e.type));
                } else {
                    if (e.type === 'pause' && this._pendingDeferredPauseEvents > 0) {
                        this._pendingDeferredPauseEvents--;
                    }
                    _emitDiag({ swallowed: true, reason: 'switching' });
                }
            };
            this.events.forEach(evt => {
                this.active.addEventListener(evt, this.forwardEvent);
            });
            ['volumechange', 'suspend', 'stalled', 'abort', 'emptied'].forEach(evt => {
                this.active.addEventListener(evt, () => {
                    if (typeof window !== 'undefined' && typeof window._logInterruptDiag === 'function') {
                        window._logInterruptDiag('active:' + evt, { nativeDirect: true });
                    }
                });
            });
        }

        _initMSE() {
            if (this._mseInitialized) {
                if (this._mediaSource && (this._mediaSource.readyState === 'open' || this._mediaSource.readyState === 'ended') && this._expectedDuration && typeof this._expectedDuration === 'number' && this._expectedDuration > 0) {
                    if (this._sourceBuffer && this._sourceBuffer.updating) {
                        this._sourceBuffer.addEventListener('updateend', () => {
                            try {
                                if (this._mediaSource && (this._mediaSource.readyState === 'open' || this._mediaSource.readyState === 'ended') && this._expectedDuration > 0) {
                                    this._mediaSource.duration = this._expectedDuration;
                                }
                            } catch (e) {}
                        }, { once: true });
                    } else {
                        try { this._mediaSource.duration = this._expectedDuration; } catch (e) {}
                    }
                }
                return;
            }
            this._mseInitialized = true;
            this._msePoisoned = false;
            const mime = 'audio/webm; codecs="opus"';
            if ('MediaSource' in window && MediaSource.isTypeSupported(mime)) {
                try {
                    this._mediaSource = new MediaSource();
                    this._sourceBuffer = null;
                    this._mseReady = new Promise(resolve => {
                        let settled = false;
                        const finishMseReady = () => {
                            if (settled) return;
                            settled = true;
                            if (this._resolveMseReady === finishMseReady) {
                                this._resolveMseReady = null;
                            }
                            resolve();
                        };
                        this._resolveMseReady = finishMseReady;
                        this._mediaSource.addEventListener('sourceopen', () => {
                            try {
                                if (!this._sourceBuffer && this._mediaSource && this._mediaSource.readyState === 'open') {
                                    this._sourceBuffer = this._mediaSource.addSourceBuffer(mime);
                                    this._sourceBuffer.mode = 'segments';
                                }
                                if (this._expectedDuration && typeof this._expectedDuration === 'number' && this._expectedDuration > 0 && this._mediaSource && this._mediaSource.readyState === 'open') {
                                    try { this._mediaSource.duration = this._expectedDuration; } catch (e) {}
                                }
                                this._mseEnabled = Boolean(this._sourceBuffer);
                                finishMseReady();
                            } catch (e) {
                                console.warn("MSE addSourceBuffer error:", e);
                                this._mseEnabled = false;
                                finishMseReady();
                            }
                        }, { once: true });
                        this._mediaSource.addEventListener('sourceclose', () => {
                            this._mseEnabled = false;
                            finishMseReady();
                        }, { once: true });
                        this._mediaSource.addEventListener('error', () => {
                            this._mseEnabled = false;
                            this._msePoisoned = true;
                            finishMseReady();
                        }, { once: true });
                    });
                    this._mediaSourceUrl = URL.createObjectURL(this._mediaSource);
                    this.active.src = this._mediaSourceUrl;
                    if (this._mediaSource && (this._mediaSource.readyState === 'open' || this._mediaSource.readyState === 'ended') && this._expectedDuration && typeof this._expectedDuration === 'number' && this._expectedDuration > 0) {
                        try { this._mediaSource.duration = this._expectedDuration; } catch (e) {}
                    }
                } catch (e) {
                    console.warn("MSE init failed:", e);
                    this._mseEnabled = false;
                }
            }
        }

        _resetMSE() {
            if (typeof this._resolveMseReady === 'function') {
                const prevResolve = this._resolveMseReady;
                this._resolveMseReady = null;
                try { prevResolve(); } catch (e) {}
            }
            this._mseInitialized = false;
            this._mseEnabled = false;
            this._msePoisoned = false;
            if (this._sourceBuffer) {
                try { this._mediaSource.removeSourceBuffer(this._sourceBuffer); } catch (e) {}
                this._sourceBuffer = null;
            }
            if (this._mediaSourceUrl) {
                try { URL.revokeObjectURL(this._mediaSourceUrl); } catch (e) {}
                this._mediaSourceUrl = null;
            }
            this._mediaSource = null;
            this._initMSE();
        }

        _waitForUpdate(timeoutMs = 2000) {
            if (!this._sourceBuffer || !this._sourceBuffer.updating) return Promise.resolve();
            if (this._mediaSource && this._mediaSource.readyState === 'closed') return Promise.resolve();
            return new Promise(resolve => {
                let done = false;
                const finish = () => {
                    if (done) return;
                    done = true;
                    clearTimeout(tId);
                    resolve();
                };
                const tId = setTimeout(finish, timeoutMs);
                this._sourceBuffer.addEventListener('updateend', finish, { once: true });
            });
        }

        async _clearSourceBuffer(expectedStreamId = null, abortSignal = null) {
            const isStale = () => (abortSignal && abortSignal.aborted) || (expectedStreamId !== null && this._streamId !== expectedStreamId);
            if (!this._sourceBuffer || isStale()) return false;
            if (this._msePoisoned || (this.active && this.active.error)) return false;
            if (this._mediaSource && this._mediaSource.readyState === 'closed') return false;
            await this._waitForUpdate();
            if (!this._sourceBuffer || isStale() || this._sourceBuffer.updating) return false;
            if (this._msePoisoned || (this.active && this.active.error)) return false;
            if (this._mediaSource && this._mediaSource.readyState === 'closed') return false;
            try {
                this._sourceBuffer.abort();
            } catch (e) {}
            await this._waitForUpdate();
            if (!this._sourceBuffer || isStale() || this._sourceBuffer.updating) return false;
            if (this._msePoisoned || (this.active && this.active.error)) return false;
            if (this._mediaSource && this._mediaSource.readyState === 'closed') return false;

            try {
                if (this._sourceBuffer.buffered.length > 0) {
                    const end = this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1);
                    this._sourceBuffer.remove(0, end + 10);
                    await this._waitForUpdate();
                }
            } catch (e) {
                if (e && e.name === 'InvalidStateError') {
                    return false;
                }
                console.warn("MSE clear error:", e);
            }
            return !isStale();
        }

        async _appendToSourceBuffer(arrayBuffer, expectedStreamId = null, abortSignal = null) {
            const isStale = () => (abortSignal && abortSignal.aborted) || (expectedStreamId !== null && this._streamId !== expectedStreamId);
            if (!this._sourceBuffer || isStale()) return false;
            await this._waitForUpdate();
            const sb = this._sourceBuffer;
            if (!sb || isStale()) return false;
            if (sb.updating) {
                const err = new Error('SourceBuffer still updating after wait timeout');
                err.name = 'InvalidStateError';
                throw err;
            }
            if (this._msePoisoned || (this.active && this.active.error) || (this._mediaSource && this._mediaSource.readyState === 'closed')) {
                const err = new Error(this._msePoisoned || (this.active && this.active.error) ? 'MediaSource poisoned before appendBuffer' : 'MediaSource closed before appendBuffer');
                err.name = 'InvalidStateError';
                throw err;
            }
            return new Promise((resolve, reject) => {
                const onUpdateEnd = () => {
                    try { sb.removeEventListener('updateend', onUpdateEnd); } catch (_) {}
                    try { sb.removeEventListener('error', onError); } catch (_) {}
                    resolve(!isStale());
                };
                const onError = (e) => {
                    try { sb.removeEventListener('updateend', onUpdateEnd); } catch (_) {}
                    try { sb.removeEventListener('error', onError); } catch (_) {}
                    if (isStale()) {
                        resolve(false);
                        return;
                    }
                    if (!(e && e.name === 'QuotaExceededError')) {
                        this._msePoisoned = true;
                    }
                    reject(e);
                };
                sb.addEventListener('updateend', onUpdateEnd);
                sb.addEventListener('error', onError);
                try {
                    sb.appendBuffer(arrayBuffer);
                } catch (e) {
                    onError(e);
                }
            });
        }

        get currentTime() {
            if (this._pendingSeek !== null) return this._pendingSeek;
            if (this._seekingTo !== null) return this._seekingTo;
            return this.active.currentTime;
        }

        _parkAtPendingSeek(target, callPlay = false) {
            const canParkLive = Boolean(
                !this._isDirectAudio &&
                this._mseEnabled &&
                !this._preventAutoplay &&
                !window.wasPausedByUser &&
                this._mediaSource &&
                this._mediaSource.readyState === 'open' &&
                this._sourceBuffer &&
                this._sourceBuffer.buffered.length > 0 &&
                this.active &&
                this.active.readyState >= 1
            );
            if (canParkLive) {
                const msDur = (typeof this._mediaSource.duration === 'number' && isFinite(this._mediaSource.duration) && this._mediaSource.duration > 0)
                    ? this._mediaSource.duration
                    : 0;
                const expDur = (typeof this._expectedDuration === 'number' && isFinite(this._expectedDuration) && this._expectedDuration > 0)
                    ? this._expectedDuration
                    : 0;
                const dur = expDur || msDur || (this.active && typeof this.active.duration === 'number' && isFinite(this.active.duration) && this.active.duration > 0 ? this.active.duration : 0);
                const parkTarget = (dur > 0 && target >= dur - 0.6 && !this._streamDone)
                    ? Math.min(target, Math.max(0, dur - 0.75))
                    : (dur > 0 ? Math.min(target, Math.max(0, dur - 0.1)) : Math.max(0, target));
                const buffEnd = this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1);
                if (parkTarget > buffEnd + 0.1) {
                    try { this.active.currentTime = parkTarget; } catch (e) {}
                    this._isBufferStalled = true;
                    if (callPlay || this.active.paused) {
                        const p = this.active.play();
                        if (p && typeof p.catch === 'function') p.catch(() => {});
                    }
                    return true;
                }
            }
            if (this.active && !this.active.paused) {
                this._pendingDeferredPauseEvents = (this._pendingDeferredPauseEvents || 0) + 1;
            }
            this.active.pause();
            return false;
        }

        set currentTime(v) {
            try {
                this.lastKnownTime = v;
                if (v < (this.active.duration || Infinity) - 0.5) {
                    this._endedFired = false;
                }

                if (!this._isDirectAudio && this._mseEnabled) {
                    if (this.switching || !this._sourceBuffer || this._sourceBuffer.buffered.length === 0) {
                        this._pendingSeek = v;
                        this._pendingSeekUrl = this._currentUrl || '';
                        this._playPending = !window.wasPausedByUser && !this._preventAutoplay;
                        this._parkAtPendingSeek(v, false);
                        this.dispatchEvent(new Event('timeupdate'));
                        return;
                    }

                    const buffEnd = this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1);
                    if (v > buffEnd + 0.5) {
                        this._pendingSeek = v;
                        this._pendingSeekUrl = this._currentUrl || '';
                        this._playPending = !window.wasPausedByUser && !this._preventAutoplay;
                        this._parkAtPendingSeek(v, false);
                        this.dispatchEvent(new Event('timeupdate'));
                        return;
                    }
                }

                const wasPendingSeek = this._pendingSeek !== null;
                this._pendingSeek = null;
                this._pendingSeekUrl = '';
                this._seekingTo = null;
                this._isBufferStalled = false;
                this.active.currentTime = v;
                if (wasPendingSeek && !this._preventAutoplay && !window.wasPausedByUser && !this.switching && this.active && this.active.paused) {
                    const resumeP = this.play();
                    if (resumeP && typeof resumeP.catch === 'function') resumeP.catch(() => {});
                }
            } catch (e) {
                this._pendingSeek = v;
                this._pendingSeekUrl = this._currentUrl || '';
            }
        }

        get readyState() { return this.active.readyState; }
        get duration() {
            if (this._expectedDuration && typeof this._expectedDuration === 'number' && isFinite(this._expectedDuration) && this._expectedDuration > 0) {
                if (this._mseEnabled) {
                    return this._expectedDuration;
                }
            }
            const actDur = this.active ? this.active.duration : 0;
            if (typeof actDur === 'number' && !isNaN(actDur) && isFinite(actDur) && actDur > 0) {
                return actDur;
            }
            if (this._expectedDuration && typeof this._expectedDuration === 'number' && isFinite(this._expectedDuration) && this._expectedDuration > 0) {
                return this._expectedDuration;
            }
            return 0;
        }
        get paused() {
            if (window.wasPausedByUser) return true;
            if (this._playPending && !this._preventAutoplay && !window.isBtDisconnected && !(window.mode2HonestInterruptPause && window._wasExternallyInterrupted)) return false;
            if (this._pendingSeek !== null && !this._preventAutoplay && !window.isBtDisconnected && !(window.mode2HonestInterruptPause && window._wasExternallyInterrupted)) return false;
            return this.active.paused;
        }
        get playbackRate() { return this.active.playbackRate; }
        set playbackRate(v) { this.active.playbackRate = v; }
        get src() { return this._currentUrl || this.active.src; }
        set src(v) { this._currentUrl = v; }
        get muted() { return this.active.muted; }
        set muted(v) { this.active.muted = v; }
        get buffered() {
            if (!this._isDirectAudio && this._mseEnabled && this._sourceBuffer) return this._sourceBuffer.buffered;
            return this.active.buffered;
        }

        _ensureGainGraph() {
            if (this._gainInitFailed) return null;
            if (this._gainCtx && this._gainNode) return this._gainNode;
            const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
            if (!isMobile || !this.active) return null;
            const AudioCtx = (typeof window !== 'undefined') && (window.AudioContext || window.webkitAudioContext);
            if (!AudioCtx) {
                this._gainInitFailed = true;
                return null;
            }
            try {
                let ctx;
                try {
                    ctx = new AudioCtx({ latencyHint: 'playback' });
                } catch (optErr) {
                    ctx = new AudioCtx();
                }
                const source = ctx.createMediaElementSource(this.active);
                const gainNode = ctx.createGain();
                gainNode.gain.value = 1.0;
                source.connect(gainNode);
                gainNode.connect(ctx.destination);
                ctx.onstatechange = () => {
                    if (typeof window !== 'undefined' && typeof window._logInterruptDiag === 'function') {
                        window._logInterruptDiag('gainCtx:statechange');
                    }
                    if (
                        (ctx.state === 'suspended' || ctx.state === 'interrupted') &&
                        !window.wasPausedByUser &&
                        !window.isCallActive &&
                        this.active &&
                        !this.active.paused
                    ) {
                        try { ctx.resume().catch(() => {}); } catch (e) {}
                    }
                };
                this._gainCtx = ctx;
                this._gainSource = source;
                this._gainNode = gainNode;
                if (!this._visibilityGainListenerBound && typeof document !== 'undefined') {
                    this._visibilityGainListenerBound = true;
                    document.addEventListener('visibilitychange', () => {
                        if (
                            !document.hidden &&
                            this._gainCtx &&
                            (this._gainCtx.state === 'suspended' || this._gainCtx.state === 'interrupted') &&
                            !window.wasPausedByUser &&
                            !window.isCallActive &&
                            this.active &&
                            !this.active.paused
                        ) {
                            if (typeof window !== 'undefined' && typeof window._logInterruptDiag === 'function') {
                                window._logInterruptDiag('gainCtx:vis-resume');
                            }
                            try { this._gainCtx.resume().catch(() => {}); } catch (e) {}
                        }
                    });
                }
                return gainNode;
            } catch (e) {
                this._gainInitFailed = true;
                return null;
            }
        }

        _cancelPendingPauseFade() {
            if (this._pauseCommitTimer) {
                clearTimeout(this._pauseCommitTimer);
                this._pauseCommitTimer = null;
            }
            this._pauseFadeSeq = (this._pauseFadeSeq || 0) + 1;
        }

        _applyResumeGainRamp(isFromPaused = true) {
            this._cancelPendingPauseFade();
            const gainNode = this._ensureGainGraph();
            if (!gainNode || !this._gainCtx) return;
            const ctx = this._gainCtx;
            if (ctx.state === 'suspended' || ctx.state === 'interrupted') {
                try { ctx.resume().catch(() => {}); } catch (e) {}
            }
            const now = ctx.currentTime;
            const FLOOR = 0.0001;
            const HOLD_S = isFromPaused ? 0.020 : 0.0;
            const RAMP_S = isFromPaused ? 0.035 : 0.030;
            const curVal = Math.max(FLOOR, Math.min(1.0, typeof gainNode.gain.value === 'number' ? gainNode.gain.value : 1.0));
            const startVal = (isFromPaused || this._gainSilenced === 'floor') ? FLOOR : curVal;
            try {
                if (typeof gainNode.gain.cancelScheduledValues === 'function') {
                    gainNode.gain.cancelScheduledValues(now);
                }
                gainNode.gain.setValueAtTime(startVal, now);
                if (HOLD_S > 0) {
                    gainNode.gain.setValueAtTime(FLOOR, now + HOLD_S);
                }
                gainNode.gain.linearRampToValueAtTime(1.0, now + HOLD_S + RAMP_S);
                this._resumeRampUntilCtxTime = now + HOLD_S + RAMP_S;
                this._gainSilenced = false;
            } catch (e) {}
        }

        _resumeGainIfNeeded(useFlushHold = false) {
            const hadPendingPauseFade = Boolean(this._pauseCommitTimer);
            this._cancelPendingPauseFade();
            const gainNode = this._ensureGainGraph();
            if (!gainNode || !this._gainCtx) return;
            const ctx = this._gainCtx;
            if (ctx.state === 'suspended' || ctx.state === 'interrupted') {
                try { ctx.resume().catch(() => {}); } catch (e) {}
            }
            const now = ctx.currentTime;
            if (!hadPendingPauseFade && !this._gainSilenced && this._resumeRampUntilCtxTime > now) return;
            const curVal = this._gainSilenced ? 0.0001 : ((typeof gainNode.gain.value === 'number') ? gainNode.gain.value : 1.0);
            if (hadPendingPauseFade || curVal < 0.99) {
                this._applyResumeGainRamp(useFlushHold);
            }
        }

        _pauseWithGainRamp(immediate = false, fromInstantPause = false) {
            const isRecentBtDisconnect = (typeof window !== 'undefined' && typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);
            const isPostCall = (typeof window !== 'undefined' && typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine());
            const isUrgent = Boolean(immediate || window.isCallActive || isPostCall || window.isBtDisconnected || window.mediaSessionDestroyed || isRecentBtDisconnect);
            if (isUrgent) {
                this._cancelPendingPauseFade();
                this._resumeRampUntilCtxTime = 0;
                if (this._gainCtx && this._gainNode) {
                    try {
                        const now = this._gainCtx.currentTime;
                        if (typeof this._gainNode.gain.cancelScheduledValues === 'function') {
                            this._gainNode.gain.cancelScheduledValues(now);
                        }
                        this._gainNode.gain.setValueAtTime(0.0001, now);
                        this._gainSilenced = 'floor';
                    } catch (e) {}
                }
                return false;
            }
            if (this._pauseCommitTimer !== null) {
                return true;
            }
            if (!this._gainCtx || !this._gainNode || this._gainCtx.state !== 'running' || !this.active || this.active.paused || this.switching) {
                return false;
            }
            this._cancelPendingPauseFade();
            const myFadeSeq = this._pauseFadeSeq;
            const ctx = this._gainCtx;
            const gainNode = this._gainNode;
            const now = ctx.currentTime;
            const FLOOR = 0.0001;
            const FADE_OUT_S = 0.020;
            const curGain = Math.max(FLOOR, Math.min(1.0, typeof gainNode.gain.value === 'number' ? gainNode.gain.value : 1.0));
            this._resumeRampUntilCtxTime = 0;
            try {
                if (typeof gainNode.gain.cancelScheduledValues === 'function') {
                    gainNode.gain.cancelScheduledValues(now);
                }
                gainNode.gain.setValueAtTime(curGain, now);
                gainNode.gain.linearRampToValueAtTime(FLOOR, now + FADE_OUT_S);
                this._gainSilenced = 'ramp';
            } catch (e) {
                return false;
            }
            this._pauseCommitTimer = setTimeout(() => {
                this._pauseCommitTimer = null;
                if (this._pauseFadeSeq !== myFadeSeq || !window.wasPausedByUser) return;
                if (this.active && !this.active.paused) {
                    this._pendingDeferredPauseEvents = (this._pendingDeferredPauseEvents || 0) + 1;
                    if (fromInstantPause) {
                        this._pauseCommitHandledAt = Date.now();
                    }
                    this.active.pause();
                }
                if (this.active) this.active.volume = 1.0;
            }, 28);
            return true;
        }

        play() {
            if (typeof window !== 'undefined' && typeof window._logInterruptDiag === 'function') {
                window._logInterruptDiag('wrapper:play', {
                    blocked: Boolean(window.wasPausedByUser),
                    caller: (typeof window._interruptDiagCaller === 'function') ? window._interruptDiagCaller() : null,
                });
            }
            // Authorization choke-point: rogues (AVRCP blast, stray autoplay)
            // die here synchronously before touching the element. Legitimate
            // callers flip wasPausedByUser=false first (handlers, btnPlayPause,
            // executePlayback, devicechange resume, anchor auto-resume).
            if (window.wasPausedByUser) {
                return Promise.resolve();
            }
            this._preventAutoplay = false;
            this._pauseCommitHandledAt = 0;
            this._playSeq = (this._playSeq || 0) + 1;
            const myPlaySeq = this._playSeq;
            this._playPending = true;
            this._initMSE();
            const needsColdStartHydration = Boolean(
                this._currentUrl && !this.switching && (
                    this._needsInitialBuffer ||
                    (!this._isDirectAudio && this._mseEnabled && !this._streamDone && (!this._sourceBuffer || this._sourceBuffer.buffered.length === 0) && !this._activeInitialFetch)
                )
            );
            if (needsColdStartHydration) {
                const curPos = (this._pendingSeek !== null)
                    ? this._pendingSeek
                    : Math.max(this.lastKnownTime || 0, (this.active && this.active.currentTime) || 0);
                if (typeof this._triggerBufferRecovery === 'function') {
                    return Promise.resolve(this._triggerBufferRecovery());
                }
                return this.switchTrack(this._currentUrl, false, this._expectedDuration || 0, curPos > 0 ? curPos : null);
            }
            window._wasExternallyInterrupted = false;
            window.wasPlayingBeforeCall = true;
            window.isBtDisconnected = false;
            if (this.active.currentTime < (this.active.duration || Infinity) - 0.5) {
                this._endedFired = false;
            }
            // Always-on anchor in Mode 2: defer behind this.active.play() via a
            // microtask so suspended post-BT-disconnect sessions let real audio
            // acquire AudioFocus first without normal_players_.clear() race.
            if (window.playbackMode === 'mode2') {
                if (typeof startLiveAudioAnchor === 'function') {
                    Promise.resolve().then(() => {
                        if (window.playbackMode === 'mode2' && !window.wasPausedByUser && !window.isBtDisconnected && this.active && !this.active.paused) {
                            const _anchor = document.getElementById("live-stream-anchor");
                            if (!_anchor || _anchor.paused) {
                                startLiveAudioAnchor();
                            }
                        }
                    });
                }
            } else if (typeof stopLiveAudioAnchor === 'function') {
                stopLiveAudioAnchor();
            }
            if (typeof cancelAutoKillWatchdog === 'function') {
                cancelAutoKillWatchdog();
            }
            if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                navigator.mediaSession.playbackState = 'playing';
            }
            if (this.fadeInterval) {
                clearInterval(this.fadeInterval);
                this.fadeInterval = null;
            }
            // Past the gate: legitimate start, keep HTMLMediaElement volume=1.0 and unmuted
            // (so Android never evicts the media card) and use sample-accurate Web Audio
            // GainNode ramps on mobile to suppress pause/resume transient clicks and stale
            // AudioTrack/A2DP bursts.
            const isResumeFromPause = Boolean(
                this.active &&
                this.active.paused &&
                !this.switching &&
                this.active.readyState >= 1 &&
                this.active.currentTime > 0.05 &&
                this._pendingSeek === null
            );
            this.active.muted = false;
            this.active.volume = 1.0;
            if (!this.switching) {
                if (isResumeFromPause) {
                    this._applyResumeGainRamp(true);
                } else {
                    this._ensureGainGraph();
                    this._resumeGainIfNeeded(false);
                }
            }

            if (this._pendingSeek !== null) {
                const target = this._pendingSeek;
                const dur = this._expectedDuration || (this.active && this.active.duration) || 0;
                if (dur > 0 && target > dur) {
                    this._pendingSeek = Math.max(0, dur - 1.0);
                }
                const effectiveTarget = this._pendingSeek !== null ? this._pendingSeek : target;

                if (!this._isDirectAudio && this._mseEnabled) {
                    if (this._sourceBuffer && this._sourceBuffer.buffered.length > 0) {
                        const bEnd = this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1);
                        const reqLead = (this._streamDone || (dur > 0 && effectiveTarget >= dur - 2.0)) ? 0 : 2.0;
                        if (bEnd >= effectiveTarget + reqLead || (this._streamDone && bEnd >= effectiveTarget - 0.5)) {
                            this._pendingSeek = null;
                            const seekTarget = Math.min(effectiveTarget, Math.max(0, bEnd - 0.1));
                            this._seekingTo = seekTarget;
                            this.active.currentTime = seekTarget;
                        } else if (this._streamDone) {
                            this._pendingSeek = null;
                            const seekTarget = Math.max(0, bEnd - 0.1);
                            this._seekingTo = seekTarget;
                            this.active.currentTime = seekTarget;
                        } else {
                            this._playPending = !window.wasPausedByUser && !this._preventAutoplay;
                            this._parkAtPendingSeek(effectiveTarget, this._playPending);
                            return Promise.resolve();
                        }
                    } else {
                        this.active.pause();
                        this._playPending = !window.wasPausedByUser && !this._preventAutoplay;
                        return Promise.resolve();
                    }
                } else if (this._isDirectAudio) {
                    if (this.active.readyState >= 1) {
                        this._pendingSeek = null;
                        this._seekingTo = effectiveTarget;
                        this.active.currentTime = effectiveTarget;
                    } else {
                        const onReady = () => {
                            this.active.removeEventListener('loadedmetadata', onReady);
                            this.active.removeEventListener('canplay', onReady);
                            if (this._pendingSeek !== null) {
                                const t = this._pendingSeek;
                                this._pendingSeek = null;
                                this._seekingTo = t;
                                this.active.currentTime = t;
                                if (!window.wasPausedByUser) {
                                    const deferredP = this.active.play();
                                    if (deferredP && typeof deferredP.then === 'function') {
                                        deferredP.then(
                                            () => { if (this._playSeq === myPlaySeq) this._playPending = false; },
                                            () => { if (this._playSeq === myPlaySeq) this._playPending = false; }
                                        );
                                    } else {
                                        this._playPending = false;
                                    }
                                } else {
                                    this._playPending = false;
                                }
                            }
                        };
                        this.active.addEventListener('loadedmetadata', onReady, { once: true });
                        this.active.addEventListener('canplay', onReady, { once: true });
                        this.active.pause();
                        this._playPending = !window.wasPausedByUser && !this._preventAutoplay;
                        return Promise.resolve();
                    }
                } else {
                    this._pendingSeek = null;
                    this._seekingTo = effectiveTarget;
                    this.active.currentTime = effectiveTarget;
                }
            }
            return this.active.play();
        }

        recoverTrack(url) {
            if (url && this._currentUrl === url && !this._isDirectAudio && this._mseEnabled && this._sourceBuffer && this._sourceBuffer.buffered.length > 0) {
                if (this._streamDone) {
                    this.switching = false;
                    return;
                }
                if (typeof this._triggerBufferRecovery === 'function') {
                    this.switching = false;
                    this._triggerBufferRecovery();
                    return;
                }
            }
            const ct = (this._pendingSeek !== null)
                ? this._pendingSeek
                : Math.max((this.active && this.active.currentTime) || 0, this.lastKnownTime || 0);
            const dur = this._expectedDuration || (this.active && this.active.duration) || 0;
            const safeCt = dur > 0 ? Math.min(ct, Math.max(0, dur - 1.0)) : ct;
            this.switchTrack(url, false, this._expectedDuration, safeCt);
        }

        pause() {
            if (typeof window !== 'undefined' && typeof window._logInterruptDiag === 'function') {
                window._logInterruptDiag('wrapper:pause', {
                    caller: (typeof window._interruptDiagCaller === 'function') ? window._interruptDiagCaller() : null,
                });
            }
            this._preventAutoplay = true;
            this._isBufferStalled = false;
            this._playSeq = (this._playSeq || 0) + 1;
            this._playPending = false;
            window.wasPausedByUser = true;
            window._wasExternallyInterrupted = false;
            window.wasPlayingBeforeCall = false;
            if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                    ? window.declaredPausedState() : 'paused';
            }
            if (window.playbackMode === 'mode2' && !window.isCallActive && typeof startLiveAudioAnchor === 'function') {
                const _anchor = document.getElementById("live-stream-anchor");
                if (!_anchor || _anchor.paused) {
                    startLiveAudioAnchor();
                }
            }
            if (this.active.paused || this.fadeInterval) return Promise.resolve();
            if (document.hidden || window.playbackMode === 'mode1') {
                if (!this._pauseWithGainRamp(false)) {
                    this.active.pause();
                }
                // Keep volume at 1.0 while paused: volume 0 marks the player
                // muted to the OS and gets the card evicted (m2 60 regression).
                // Rogue plays die at the play() gate above, so this is safe.
                this.active.volume = 1.0;
                return Promise.resolve();
            }
            if (this._pauseWithGainRamp(false)) {
                this.active.volume = 1.0;
                return Promise.resolve();
            }
            return new Promise(resolve => {
                let currentVol = this.active.volume;
                const step = currentVol / 10;
                this.fadeInterval = setInterval(() => {
                    currentVol -= step;
                    if (currentVol > 0) {
                        this.active.volume = currentVol;
                    } else {
                        clearInterval(this.fadeInterval);
                        this.fadeInterval = null;
                        this.active.pause();
                        this.active.volume = 1.0;
                        resolve();
                    }
                }, 5);
            });
        }

        load() { return this.active.load(); }
        removeAttribute(attr) { if (attr === 'src') { this._currentUrl = ''; } }
        getAttribute(attr) { if (attr === 'src') { return this._currentUrl || null; } return null; }
        fastSeek(t) {
            if (!this._isDirectAudio && this._mseEnabled) {
                this.currentTime = t;
            } else if ('fastSeek' in this.active) {
                this.active.fastSeek(t);
            } else {
                this.currentTime = t;
            }
        }
        addEventListener(type, listener) { super.addEventListener(type, listener); }
        removeEventListener(type, listener) { super.removeEventListener(type, listener); }

        instantPause() {
            if (typeof window !== 'undefined' && typeof window._logInterruptDiag === 'function') {
                window._logInterruptDiag('wrapper:instantPause', {
                    caller: (typeof window._interruptDiagCaller === 'function') ? window._interruptDiagCaller() : null,
                });
            }
            this._preventAutoplay = true;
            this._isBufferStalled = false;
            this._playSeq = (this._playSeq || 0) + 1;
            this._playPending = false;
            window.wasPausedByUser = true;
            window._wasExternallyInterrupted = false;
            window.wasPlayingBeforeCall = false;
            if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                    ? window.declaredPausedState() : 'paused';
            }
            if (window.playbackMode === 'mode2' && !window.isCallActive && typeof startLiveAudioAnchor === 'function') {
                const _anchor = document.getElementById("live-stream-anchor");
                if (!_anchor || _anchor.paused) {
                    startLiveAudioAnchor();
                }
            }
            if (this.fadeInterval) {
                clearInterval(this.fadeInterval);
                this.fadeInterval = null;
            }
            if (!this._pauseWithGainRamp(false, true)) {
                if (this.active && !this.active.paused) {
                    this._pauseCommitHandledAt = Date.now();
                }
                this.active.pause();
            }
            // Keep volume at 1.0 while paused (see above): the play() gate
            // blocks rogues before the element is touched.
            this.active.volume = 1.0;
        }

        _pulseSuspendActiveSession() {
            const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
            if (!isMobile || !this.active || !this.active.paused || this.active.ended || this.switching || !this._preventAutoplay || !window.wasPausedByUser || this.active.readyState < 1) {
                return false;
            }
            const gainNode = this._ensureGainGraph();
            if (!gainNode || !this._gainCtx) {
                return false;
            }
            this._cancelPendingPauseFade();
            this._resumeRampUntilCtxTime = 0;
            try {
                const now = this._gainCtx.currentTime;
                if (typeof gainNode.gain.cancelScheduledValues === 'function') {
                    gainNode.gain.cancelScheduledValues(now);
                }
                gainNode.gain.setValueAtTime(0.0001, now);
                this._gainSilenced = 'floor';
            } catch (e) {
                return false;
            }
            const el = this.active;
            const savedPos = el.currentTime;
            const pulsePlaySeq = this._playSeq;
            el.muted = false;
            el.volume = 1.0;
            const finishPulse = () => {
                if (window.playbackMode !== 'mode1' || !window.wasPausedByUser || !this._preventAutoplay || this._playSeq !== pulsePlaySeq) {
                    return;
                }
                if (this.active === el && !el.paused) {
                    this._pauseCommitHandledAt = Date.now();
                    el.pause();
                }
                try {
                    if (typeof savedPos === 'number' && isFinite(savedPos) && Math.abs((el.currentTime || 0) - savedPos) > 0.05) {
                        el.currentTime = savedPos;
                    }
                } catch (e) {}
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession && navigator.mediaSession) {
                    navigator.mediaSession.playbackState = 'paused';
                }
            };
            try {
                const p = el.play();
                if (p && typeof p.then === 'function') {
                    p.then(() => { setTimeout(finishPulse, 0); }, () => {});
                } else {
                    finishPulse();
                }
                return true;
            } catch (e) {
                return false;
            }
        }

        _armInitialBufferRecovery(url, streamId, expectedDuration) {
            this._needsInitialBuffer = true;
            this._triggerBufferRecovery = () => {
                if (!this._streamDone && this._currentUrl === url && this._streamId === streamId) {
                    this._needsInitialBuffer = false;
                    this._triggerBufferRecovery = null;
                    const keepPaused = Boolean((typeof window !== 'undefined' && window.wasPausedByUser) || this._preventAutoplay);
                    const curPos = (this._pendingSeek !== null)
                        ? this._pendingSeek
                        : Math.max(this.lastKnownTime || 0, (this.active && this.active.currentTime) || 0);
                    return this.switchTrack(url, keepPaused, expectedDuration, curPos > 0 ? curPos : null);
                }
            };
        }

        async switchTrack(url, preventAutoplay, expectedDuration = 0, resumePosition = null, suppressInitialPosSync = false) {
            if (this._isSwitchCoroutineRunning) {
                this._streamId = (this._streamId || 0) + 1;
                this._currentUrl = url || '';
                this._preventAutoplay = Boolean(preventAutoplay || window.wasPausedByUser);
                this._playPending = Boolean(url && !preventAutoplay && !window.wasPausedByUser);
                this._expectedDuration = expectedDuration || 0;
                this.switching = Boolean(url);
                this._pendingSwitchArgs = [url, preventAutoplay, expectedDuration, resumePosition, suppressInitialPosSync];
                if (this._streamAbortController) {
                    try { this._streamAbortController.abort(); } catch (e) {}
                }
                return this._switchDrainPromise || Promise.resolve();
            }
            this._isSwitchCoroutineRunning = true;
            const run = async (args) => {
                let currentArgs = args;
                while (currentArgs) {
                    this._pendingSwitchArgs = null;
                    await this._executeSwitchTrack(...currentArgs);
                    currentArgs = this._pendingSwitchArgs;
                }
            };
            this._switchDrainPromise = run([url, preventAutoplay, expectedDuration, resumePosition, suppressInitialPosSync]).finally(() => {
                this._isSwitchCoroutineRunning = false;
                this._switchDrainPromise = null;
            });
            return this._switchDrainPromise;
        }

        async _executeSwitchTrack(url, preventAutoplay, expectedDuration = 0, resumePosition = null, suppressInitialPosSync = false) {
            this._expectedDuration = expectedDuration || 0;
            this._initMSE();
            this.switching = true;
            this._endedFired = false;
            this._lastChunkAt = 0;
            this._triggerBufferRecovery = null;
            this._needsInitialBuffer = false;
            this._activeInitialFetch = false;
            const isDifferentUrl = (this._lastExecutedUrl !== (url || ''));
            if (isDifferentUrl) {
                this._streamDone = false;
                this._initialRecoveryAutoCount = 0;
            }
            this._isBufferStalled = false;
            const preservedPendingSeek = (resumePosition === null && this._pendingSeek !== null && this._pendingSeek > 0 && url && this._pendingSeekUrl === url)
                ? this._pendingSeek
                : null;
            const effectiveResumePos = (resumePosition !== null && resumePosition > 0) ? resumePosition : preservedPendingSeek;
            const hasResumePos = effectiveResumePos !== null && effectiveResumePos > 0;
            this.lastKnownTime = hasResumePos ? effectiveResumePos : 0;
            this._currentUrl = url || '';
            this._lastExecutedUrl = url || '';
            this._preventAutoplay = Boolean(preventAutoplay || window.wasPausedByUser);
            this._playSeq = (this._playSeq || 0) + 1;
            this._playPending = Boolean(url && !preventAutoplay && !window.wasPausedByUser);
            this._cancelPendingPauseFade();
            if (this.fadeInterval) {
                clearInterval(this.fadeInterval);
                this.fadeInterval = null;
            }
            if (this.active) {
                this.active.muted = false;
                this.active.volume = 1.0;
            }
            const isM4aDirectEarly = Boolean(url && /\.m4a(?:[?#]|$)/i.test(url));
            const isOpusDirectEarly = Boolean((url && url.includes('.opus') && !(typeof window !== 'undefined' && 'MediaSource' in window && MediaSource.isTypeSupported('audio/ogg; codecs="opus"'))) || isM4aDirectEarly);
            const hasLoadedBuffer = Boolean(this._sourceBuffer && this._sourceBuffer.buffered && this._sourceBuffer.buffered.length > 0);
            const keepActiveUnpausedForSwitch = Boolean(
                typeof isMobileDevice !== 'undefined' && isMobileDevice &&
                !this._isDirectAudio &&
                this._mseEnabled &&
                !this._msePoisoned &&
                !(this.active && this.active.error) &&
                !isOpusDirectEarly &&
                this._mediaSource &&
                this._mediaSource.readyState !== 'closed' &&
                url &&
                !this._preventAutoplay &&
                !window.wasPausedByUser &&
                this.active &&
                (!this.active.paused || hasLoadedBuffer)
            );
            let silencedViaGain = false;
            if (keepActiveUnpausedForSwitch) {
                const swGainNode = this._ensureGainGraph();
                if (swGainNode && this._gainCtx) {
                    this._resumeRampUntilCtxTime = 0;
                    try {
                        const now = this._gainCtx.currentTime;
                        if (typeof swGainNode.gain.cancelScheduledValues === 'function') {
                            swGainNode.gain.cancelScheduledValues(now);
                        }
                        swGainNode.gain.setValueAtTime(0.0001, now);
                        this._gainSilenced = 'floor';
                        silencedViaGain = true;
                    } catch (e) {}
                }
            }
            if (hasResumePos) {
                this._pendingSeek = effectiveResumePos;
                this._pendingSeekUrl = url || '';
            } else {
                this._pendingSeek = null;
                this._pendingSeekUrl = '';
            }

            // Stop old playhead immediately before clearing buffer.
            // On mobile MSE active switches (including Pause->Next with a loaded buffer),
            // keep active.paused === false (silenced via GainNode) so Chromium Android / HyperOS
            // keeps delivering mediaCard pause actions and avoids empty-player eviction during hydration.
            if (silencedViaGain) {
                this.active.muted = false;
                this.active.volume = 1.0;
                if (this.active.paused) {
                    try {
                        const silentStart = this.active.play();
                        if (silentStart && typeof silentStart.catch === 'function') silentStart.catch(() => {});
                    } catch (e) {}
                }
            } else {
                if (this.active && !this.active.paused) {
                    this._pendingDeferredPauseEvents = (this._pendingDeferredPauseEvents || 0) + 1;
                }
                this.active.pause();
            }
            try {
                if (!hasResumePos) {
                    this.active.currentTime = 0;
                }
            } catch (e) {}
            if (typeof window !== 'undefined') window._pendingTrackInitialPos = null;

            if (!suppressInitialPosSync && typeof updateMediaSessionPosition === 'function') {
                if (hasResumePos) {
                    updateMediaSessionPosition(effectiveResumePos, expectedDuration || 0, 0.00001);
                } else {
                    updateMediaSessionPosition(0, expectedDuration || 0, 0.00001);
                }
            }

            if (isDifferentUrl) {
                const bc = document.getElementById("buffer-container");
                if (bc) bc.innerHTML = '';
                if (typeof lastBufferSignature !== 'undefined') lastBufferSignature = 'empty';
                if (typeof updateBufferProgress === 'function') updateBufferProgress();
            }

            if (!url) {
                this.switching = false;
                return Promise.resolve();
            }

            this._streamId = (this._streamId || 0) + 1;
            const activeStreamId = this._streamId;

            if (this._streamAbortController) {
                try { this._streamAbortController.abort(); } catch (e) {}
            }
            this._streamAbortController = new AbortController();
            const currentAbortSignal = this._streamAbortController.signal;

            if (resumePosition !== null && resumePosition > 0) {
                this._pendingSeek = resumePosition;
            }

            const rollbackPlayFailure = (err) => {
                if (this._streamId !== activeStreamId || this._currentUrl !== url || currentAbortSignal.aborted) {
                    return;
                }
                if (err && err.name === 'AbortError') {
                    return;
                }
                if (this.switching) {
                    return;
                }
                this._preventAutoplay = true;
                this._playPending = false;
                if (typeof window !== 'undefined' && typeof window.rollbackFailedResumeState === 'function') {
                    window.rollbackFailedResumeState();
                }
                if (err && err.name === 'NotAllowedError' && typeof document !== 'undefined' && !window._pendingNotAllowedUnlock) {
                    window._pendingNotAllowedUnlock = true;
                    const onFirstGesture = (ev) => {
                        const tgt = ev && ev.target;
                        if (tgt && tgt.closest && (tgt.closest('#btn-play-pause, #btn-next, #btn-prev, #track-list li'))) {
                            window._pendingNotAllowedUnlock = false;
                            return;
                        }
                        if (!window._pendingNotAllowedUnlock) return;
                        window._pendingNotAllowedUnlock = false;
                        if (window.wasPausedByUser && this._currentUrl && !this.switching) {
                            window.wasPausedByUser = false;
                            this._preventAutoplay = false;
                            if (typeof setPlayUI === 'function') setPlayUI(true);
                            this.play().catch(() => {});
                        }
                    };
                    document.addEventListener('pointerdown', onFirstGesture, { once: true, capture: true });
                    document.addEventListener('keydown', onFirstGesture, { once: true, capture: true });
                }
            };

            const safePlay = () => {
                if (this._isDirectAudio && this._pendingSeek !== null && this.active.readyState >= 1) {
                    try { this.active.currentTime = this._pendingSeek; } catch (e) {}
                    this._pendingSeek = null;
                }
                if (this._pendingSeek !== null) {
                    const buff = (!this._isDirectAudio && this._mseEnabled && this._sourceBuffer) ? this._sourceBuffer.buffered : null;
                    const bEnd = (buff && buff.length > 0) ? buff.end(buff.length - 1) : 0;
                    const dur = this._expectedDuration || (this.active && this.active.duration) || 0;
                    const reqLead = (this._streamDone || (dur > 0 && this._pendingSeek >= dur - 2.0)) ? 0 : 2.0;
                    if (bEnd < this._pendingSeek + reqLead && !this._streamDone) {
                        this._parkAtPendingSeek(this._pendingSeek, !this._preventAutoplay && !window.wasPausedByUser);
                        return;
                    }
                }
                if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                    if (this.fadeInterval) {
                        clearInterval(this.fadeInterval);
                        this.fadeInterval = null;
                    }
                    if (this.active) {
                        this.active.muted = false;
                        this.active.volume = 1.0;
                    }
                    this._ensureGainGraph();
                    this._resumeGainIfNeeded(false);
                    const safePlaySeq = ++this._playSeq;
                    this._playPending = true;
                    const p = this.active.play();
                    if (p && p.catch) {
                        if (p.then) {
                            p.then(() => {
                                if (this._playSeq === safePlaySeq) this._playPending = false;
                                if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                                    let dur = this._expectedDuration || (this.active && this.active.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                                    if (dur <= 0 && typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                                        const tr = currentPlaylistData[globalActiveOriginalIndex];
                                        if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                                        if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                                        if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                                        if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
                                    }
                                    if (typeof updateMediaSessionPosition === 'function') {
                                        updateMediaSessionPosition(this.currentTime, dur > 0 ? dur : null, 1.0, true);
                                    }
                                }
                            }, () => {});
                        }
                        p.catch(e => {
                            const shouldScheduleAbortRetry = Boolean(e && e.name === 'AbortError' && !window.wasPausedByUser && this._streamId === activeStreamId);
                            const willHoldPendingForRetry = Boolean(shouldScheduleAbortRetry && !this._preventAutoplay && this._pendingSeek === null && !currentAbortSignal.aborted);
                            if (!willHoldPendingForRetry && this._playSeq === safePlaySeq) this._playPending = false;
                            if (shouldScheduleAbortRetry) {
                                setTimeout(() => {
                                    if (!window.wasPausedByUser && !this._preventAutoplay && this._pendingSeek === null && !currentAbortSignal.aborted && this._streamId === activeStreamId && this.active.paused) {
                                        if (this.fadeInterval) {
                                            clearInterval(this.fadeInterval);
                                            this.fadeInterval = null;
                                        }
                                        this.active.muted = false;
                                        this.active.volume = 1.0;
                                        this._ensureGainGraph();
                                        this._resumeGainIfNeeded(false);
                                        const retrySeq = ++this._playSeq;
                                        this._playPending = true;
                                        const retryP = this.active.play();
                                        if (retryP && typeof retryP.catch === 'function') {
                                            if (retryP.then) {
                                                retryP.then(() => {
                                                    if (this._playSeq === retrySeq) this._playPending = false;
                                                    if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                                                        let dur = this._expectedDuration || (this.active && this.active.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                                                        if (dur <= 0 && typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                                                            const tr = currentPlaylistData[globalActiveOriginalIndex];
                                                            if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                                                            if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                                                            if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                                                            if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
                                                        }
                                                        if (typeof updateMediaSessionPosition === 'function') {
                                                            updateMediaSessionPosition(this.currentTime, dur > 0 ? dur : null, 1.0, true);
                                                        }
                                                    }
                                                }).catch(retryErr => {
                                                    if (this._playSeq === retrySeq) this._playPending = false;
                                                    if (this._streamId !== activeStreamId || currentAbortSignal.aborted || (retryErr && retryErr.name === 'AbortError')) return;
                                                    rollbackPlayFailure(retryErr);
                                                });
                                            } else {
                                                retryP.catch(retryErr => {
                                                    if (this._playSeq === retrySeq) this._playPending = false;
                                                    if (this._streamId !== activeStreamId || currentAbortSignal.aborted || (retryErr && retryErr.name === 'AbortError')) return;
                                                    rollbackPlayFailure(retryErr);
                                                });
                                            }
                                        }
                                    } else if (this._playSeq === safePlaySeq) {
                                        this._playPending = false;
                                    }
                                }, 60);
                            } else {
                                console.warn("MSE play error:", e);
                                if (this._streamId === activeStreamId && !currentAbortSignal.aborted && e && e.name !== 'AbortError') rollbackPlayFailure(e);
                            }
                        });
                    } else {
                        if (this._playSeq === safePlaySeq) this._playPending = false;
                    }
                } else {
                    if (this._streamId === activeStreamId) this._playPending = false;
                }
            };

            const fulfillPendingSeekOnStreamDone = () => {
                if (this._pendingSeek === null || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                    return;
                }
                const buffEnd = (this._sourceBuffer && this._sourceBuffer.buffered && this._sourceBuffer.buffered.length > 0)
                    ? this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1)
                    : 0;
                const target = this._pendingSeek;
                const expectedDur = (this._expectedDuration && this._expectedDuration > 0) ? this._expectedDuration : 0;
                const endRef = (expectedDur > 0 && buffEnd > 0) ? Math.min(expectedDur, buffEnd) : (buffEnd > 0 ? buffEnd : expectedDur);
                const isEndSeek = (endRef > 0 && target >= endRef - 0.6)
                    || (buffEnd > 0 && target >= buffEnd - 0.6)
                    || (expectedDur > 0 && target >= expectedDur - 0.6);
                if (buffEnd <= 0 && !isEndSeek) {
                    return;
                }
                const seekTarget = buffEnd > 0 ? Math.min(target, Math.max(0, buffEnd - 0.1)) : Math.max(0, target);
                this._pendingSeek = null;
                this._pendingSeekUrl = '';
                this._seekingTo = seekTarget;
                this.lastKnownTime = seekTarget;
                try { this.active.currentTime = seekTarget; } catch (e) {}
                if (typeof lastRenderTime !== 'undefined') lastRenderTime = -1;
                if (this._streamId === activeStreamId) this.switching = false;
                if (isEndSeek && !this._preventAutoplay && !window.wasPausedByUser) {
                    this._seekingTo = null;
                    this._endedFired = true;
                    this._playPending = false;
                    this.dispatchEvent(new Event('seeked'));
                    this.dispatchEvent(new Event('ended'));
                    return;
                }
                if (typeof updateMediaSessionPosition === 'function') {
                    const totalDur = this.duration || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const rate = (!this._preventAutoplay && !window.wasPausedByUser)
                        ? 1.0
                        : ((typeof window !== 'undefined' && window.playbackMode === 'mode2') ? 0.00001 : 1.0);
                    updateMediaSessionPosition(seekTarget, totalDur, rate, true);
                }
                if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId && !currentAbortSignal.aborted) {
                    if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                        navigator.mediaSession.playbackState = 'playing';
                    }
                    safePlay();
                }
                this.dispatchEvent(new Event('seeked'));
                this.dispatchEvent(new Event('timeupdate'));
            };

            const isMseSupported = ('MediaSource' in window && MediaSource.isTypeSupported('audio/webm; codecs="opus"'));
            const isM4aDirect = Boolean(url && /\.m4a(?:[?#]|$)/i.test(url));
            const isOpusDirect = (url && url.includes('.opus') && !('MediaSource' in window && MediaSource.isTypeSupported('audio/ogg; codecs="opus"'))) || isM4aDirect;

            if (isMseSupported && !isOpusDirect) {
                const isMsePoisoned = Boolean(
                    this._msePoisoned ||
                    (this.active && this.active.error)
                );
                if (!this._mseInitialized || !this._mediaSource || this._mediaSource.readyState === 'closed' || isMsePoisoned || (!this._mseEnabled && !this._resolveMseReady) || this.active.src !== this._mediaSourceUrl) {
                    this._resetMSE();
                }
                if (this._mseReady) {
                    await new Promise(resolve => {
                        let done = false;
                        const finish = () => {
                            if (done) return;
                            done = true;
                            clearTimeout(tId);
                            currentAbortSignal.removeEventListener('abort', finish);
                            resolve();
                        };
                        const tId = setTimeout(finish, 2500);
                        currentAbortSignal.addEventListener('abort', finish, { once: true });
                        this._mseReady.then(finish, finish);
                    });
                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                        if (this._streamId === activeStreamId) this.switching = false;
                        return Promise.resolve();
                    }
                }
            }

            if (this._mseEnabled && this._sourceBuffer && !isOpusDirect) {
                this._isDirectAudio = false;
                if (this._mediaSource && this._mediaSource.readyState === 'open' && this._expectedDuration > 0) {
                    try { this._mediaSource.duration = this._expectedDuration; } catch (e) {}
                }

                if (!this._preventAutoplay && typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = "playing";
                }

                // Parallelize MSE buffer clearance and CacheStorage lookup
                const clearBufferPromise = (this._mseEnabled && this._sourceBuffer)
                    ? this._clearSourceBuffer(activeStreamId, currentAbortSignal)
                    : Promise.resolve();

                // 1. FAST PATH / PARTIAL RESUME: If full or partial track is cached in CacheStorage, load instantly (0ms)
                let cachedPartialBytes = 0;
                let cachedArrayBuffer = null;
                let cachedRes = null;

                try {
                    const cacheLookupPromise = (window.caches)
                        ? Promise.race([
                            (typeof window.awaitPreloadFlush === 'function' ? window.awaitPreloadFlush(url) : Promise.resolve())
                                .then(() => caches.open('yt-player-media'))
                                .then(cache => cache.match(url).then(r => r || cache.match(url, { ignoreSearch: true })))
                                .catch(() => null),
                            new Promise(resolve => setTimeout(() => resolve(null), 1500))
                        ])
                        : Promise.resolve(null);

                    const [, matchResult] = await Promise.all([clearBufferPromise, cacheLookupPromise]);
                    cachedRes = matchResult;

                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                        if (this._streamId === activeStreamId) this.switching = false;
                        return Promise.resolve();
                    }

                    if (cachedRes && (this._currentUrl === url && this._streamId === activeStreamId)) {
                        let isPartial = cachedRes.status === 206 || cachedRes.headers.get('X-Partial-Cached') === 'true';
                        cachedArrayBuffer = await cachedRes.arrayBuffer();
                        cachedPartialBytes = cachedArrayBuffer ? cachedArrayBuffer.byteLength : 0;

                        if (this._currentUrl !== url || this._streamId !== activeStreamId) return Promise.resolve();

                        if (cachedPartialBytes > 0) {
                            try {
                                this._sourceBuffer.abort();
                                this._sourceBuffer.timestampOffset = 0;
                            } catch (e) {}

                                try {
                                    const appended = await this._appendToSourceBuffer(cachedArrayBuffer, activeStreamId, currentAbortSignal);
                                    if (appended === false || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                        if (this._streamId === activeStreamId) this.switching = false;
                                        return Promise.resolve();
                                    }
                                    this._lastChunkAt = Date.now();
                                } catch (appendErr) {
                                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                        if (this._streamId === activeStreamId) this.switching = false;
                                        return Promise.resolve();
                                    }
                                    const keepMobileMse = (typeof isMobileDevice !== 'undefined' && isMobileDevice && isMseSupported && !isOpusDirect);
                                    if (keepMobileMse) {
                                        let recoveredOnFreshMse = false;
                                        try {
                                            this._resetMSE();
                                            if (this._mseReady) {
                                                await new Promise(resolve => {
                                                    let done = false;
                                                    const finish = () => {
                                                        if (done) return;
                                                        done = true;
                                                        clearTimeout(tId);
                                                        currentAbortSignal.removeEventListener('abort', finish);
                                                        resolve();
                                                    };
                                                    const tId = setTimeout(finish, 2500);
                                                    currentAbortSignal.addEventListener('abort', finish, { once: true });
                                                    this._mseReady.then(finish, finish);
                                                });
                                            }
                                            if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                                if (this._streamId === activeStreamId) this.switching = false;
                                                return Promise.resolve();
                                            }
                                            if (this._mseEnabled && this._sourceBuffer) {
                                                if (this._mediaSource && this._mediaSource.readyState === 'open' && this._expectedDuration > 0) {
                                                    try { this._mediaSource.duration = this._expectedDuration; } catch (e) {}
                                                }
                                                const retried = await this._appendToSourceBuffer(cachedArrayBuffer, activeStreamId, currentAbortSignal);
                                                if (retried === false || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                                    if (this._streamId === activeStreamId) this.switching = false;
                                                    return Promise.resolve();
                                                }
                                                this._lastChunkAt = Date.now();
                                                recoveredOnFreshMse = true;
                                            }
                                        } catch (retryAppendErr) {
                                            appendErr = retryAppendErr;
                                        }
                                        if (!recoveredOnFreshMse) {
                                            console.warn("Cached audio buffer MSE append error on mobile; preserving permanent MSE src:", appendErr);
                                            if (this._msePoisoned || (this.active && this.active.error) || !this._mediaSource || this._mediaSource.readyState === 'closed' || this._mediaSource.readyState === 'ended') {
                                                this._resetMSE();
                                            }
                                            this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                                            if (this._streamId === activeStreamId) this.switching = false;
                                            this.dispatchEvent(new Event('error'));
                                            return Promise.resolve();
                                        }
                                    } else {
                                        console.warn("Cached audio buffer MSE append error, falling back to HTML5 Audio:", appendErr);
                                        this._isDirectAudio = true;
                                        const startedOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);
                                        this._streamDone = !startedOffline;
                                        if (startedOffline) {
                                            this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                                        }
                                        if (this._streamId === activeStreamId) this.switching = false;
                                        this.active.src = url;
                                        safePlay();
                                        return Promise.resolve();
                                    }
                                }
                                if (this._currentUrl !== url || this._streamId !== activeStreamId) return Promise.resolve();

                                const buffEnd = (this._sourceBuffer && this._sourceBuffer.buffered.length > 0)
                                    ? this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1)
                                    : 0;

                                const reportedLength = cachedRes.headers.get('Content-Length') ? parseInt(cachedRes.headers.get('Content-Length'), 10) : 0;
                                const isExplicitlyComplete = cachedRes.headers.get('X-Partial-Cached') === 'false' && (this._expectedDuration <= 0 || cachedPartialBytes >= (this._expectedDuration * 4000));
                                const isExplicitlyPartial = cachedRes.headers.get('X-Partial-Cached') === 'true' || (!isExplicitlyComplete && this._expectedDuration > 0 && cachedPartialBytes < (this._expectedDuration * 4000));

                                const isDurationIncomplete = !isExplicitlyComplete && this._expectedDuration > 0 && buffEnd < (this._expectedDuration - 15);
                                const isSizeIncomplete = !isExplicitlyComplete && this._expectedDuration > 0 && cachedPartialBytes < (this._expectedDuration * 4000);
                                const isLengthIncomplete = reportedLength > 0 && cachedPartialBytes < reportedLength;

                                if (isExplicitlyPartial || isDurationIncomplete || isSizeIncomplete || isLengthIncomplete) {
                                    isPartial = true;
                                    if (cachedRes.headers.get('X-Partial-Cached') !== 'true') {
                                        (async () => {
                                            try {
                                                const mediaCache = await caches.open('yt-player-media');
                                                const contentType = cachedRes.headers.get('Content-Type') || (url.includes('.opus') ? 'audio/ogg; codecs=opus' : (url.includes('.m4a') ? 'audio/mp4' : 'audio/webm'));
                                                const partialRes = new Response(cachedArrayBuffer, {
                                                    status: 200,
                                                    headers: {
                                                        'Content-Type': contentType,
                                                        'Content-Length': cachedPartialBytes.toString(),
                                                        'X-Partial-Cached': 'true'
                                                    }
                                                });
                                                await mediaCache.put(url, partialRes);
                                            } catch (e) {}
                                        })();
                                    }
                                }

                                // Unlock switching flag immediately so the buffer bar can render the cached portion in 0ms
                                if (this._streamId === activeStreamId) this.switching = false;
                                this.dispatchEvent(new Event('loadedmetadata'));
                                this.dispatchEvent(new Event('canplay'));
                                this.dispatchEvent(new Event('progress'));

                                if (!isPartial) {
                                    if (this._mediaSource && this._mediaSource.readyState === 'open') {
                                        try { this._mediaSource.endOfStream(); } catch (e) {}
                                    }
                                    this._streamDone = true;
                                    this.dispatchEvent(new Event('progress'));

                                    if (this._pendingSeek !== null) {
                                        fulfillPendingSeekOnStreamDone();
                                        return Promise.resolve();
                                    } else {
                                        this.active.currentTime = 0;
                                    }

                                    if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                                        safePlay();
                                        this.dispatchEvent(new Event('play'));
                                        this.dispatchEvent(new Event('playing'));
                                    }
                                    return Promise.resolve();
                                }

                                // If partial, start playing cached portion in 0ms while resuming background download
                                const canPlayPartial = (this._pendingSeek === null) || (buffEnd >= this._pendingSeek - 0.5);
                                if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId && canPlayPartial) {
                                    safePlay();
                                    this.dispatchEvent(new Event('play'));
                                    this.dispatchEvent(new Event('playing'));
                                } else if (this._preventAutoplay) {
                                    if (this._pendingSeek !== null && buffEnd >= this._pendingSeek - 0.5) {
                                        this.active.currentTime = Math.min(this._pendingSeek, Math.max(0, buffEnd - 0.1));
                                        this._pendingSeek = null;
                                    } else if (this._pendingSeek === null && (isDifferentUrl || this.active.currentTime === 0)) {
                                        this.active.currentTime = 0;
                                    }
                                }
                            }
                        }
                } catch (e) {
                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                        if (this._streamId === activeStreamId) this.switching = false;
                        return Promise.resolve();
                    }
                    console.warn("Cache fast-path fallback:", e);
                }

                // 2. NETWORK PATH & RESUMABLE RANGE FETCH
                let totalBytesAppended = cachedPartialBytes;
                try {
                    let streamDone = false;
                    const accumulatedChunks = cachedArrayBuffer ? [new Uint8Array(cachedArrayBuffer)] : [];

                    const canonMediaUrl = url.split('?')[0];
                    const saveProgress = async (isComplete = false) => {
                        let totalSaved = 0;
                        for (let i = 0; i < accumulatedChunks.length; i++) {
                            if (accumulatedChunks[i]) totalSaved += accumulatedChunks[i].length;
                        }
                        if (totalSaved > 0) totalBytesAppended = totalSaved;
                        if (totalBytesAppended > 0 && window.caches) {
                            try {
                                const mediaCache = await caches.open('yt-player-media');
                                const contentType = (response && response.headers && response.headers.get('Content-Type'))
                                    || (cachedRes && cachedRes.headers && cachedRes.headers.get('Content-Type'))
                                    || (url.includes('.opus') ? 'audio/ogg; codecs=opus' : (url.includes('.m4a') ? 'audio/mp4' : 'audio/webm'));
                                let payload;
                                if (typeof Blob === 'function') {
                                    payload = new Blob(accumulatedChunks, { type: contentType });
                                } else {
                                    const combined = new Uint8Array(totalBytesAppended);
                                    let off = 0;
                                    for (const c of accumulatedChunks) {
                                        combined.set(c, off);
                                        off += c.length;
                                    }
                                    payload = combined.buffer;
                                }
                                const responseToCache = new Response(payload, {
                                    status: 200,
                                    headers: {
                                        'Content-Type': contentType,
                                        'Content-Length': totalBytesAppended.toString(),
                                        'X-Partial-Cached': isComplete ? 'false' : 'true'
                                    }
                                });
                                await mediaCache.put(canonMediaUrl, responseToCache);
                                if (typeof window !== 'undefined' && typeof window.markTrackAudioCached === 'function') {
                                    window.markTrackAudioCached(canonMediaUrl);
                                }
                            } catch (e) {}
                        }
                    };

                    let reader = null;
                    let response = null;
                    let activeAttemptController = null;
                    const abortInitialAttempt = () => {
                        if (activeAttemptController) {
                            try { activeAttemptController.abort(); } catch (e) {}
                            activeAttemptController = null;
                        }
                    };
                    const cancelInitialStream = () => {
                        if (reader) {
                            try { reader.cancel().catch(() => {}); } catch (e) {}
                            reader = null;
                        }
                        abortInitialAttempt();
                    };

                    if (cachedPartialBytes > 0) {
                        if (this._pendingSeek !== null) {
                            const buffEnd = (this._sourceBuffer && this._sourceBuffer.buffered.length > 0)
                                ? this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1)
                                : 0;
                            const dur = this._expectedDuration || (this.active && this.active.duration) || 0;
                            const isEndSeekTarget = (dur > 0 && this._pendingSeek >= dur - 0.6);
                            const reqLead = (this._streamDone || (dur > 0 && this._pendingSeek >= dur - 2.0)) ? 0 : 2.0;
                            if ((!isEndSeekTarget || this._streamDone) && (buffEnd >= this._pendingSeek + reqLead || this._streamDone)) {
                                const seekTarget = Math.min(this._pendingSeek, Math.max(0, buffEnd - 0.1));
                                this._pendingSeek = null;
                                this._seekingTo = seekTarget;
                                this.active.currentTime = seekTarget;
                                if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                                    safePlay();
                                }
                            } else {
                                this._parkAtPendingSeek(this._pendingSeek, !this._preventAutoplay && !window.wasPausedByUser);
                            }
                        } else if (this.active.currentTime === 0) {
                            if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                                safePlay();
                            }
                        }

                        if (this._streamId === activeStreamId) this.switching = false;
                        this.dispatchEvent(new Event('loadedmetadata'));
                        this.dispatchEvent(new Event('canplay'));
                        if (this._pendingSeek === null && !this._preventAutoplay && !window.wasPausedByUser && !this.active.paused) {
                            this.dispatchEvent(new Event('play'));
                            this.dispatchEvent(new Event('playing'));
                        }
                        this.dispatchEvent(new Event('progress'));

                        const fetchUrl = url.includes('?') ? `${url}&bypass=true` : `${url}?bypass=true`;
                        const fetchHeaders = { 'Range': `bytes=${cachedPartialBytes}-` };
                        try {
                            response = await fetch(fetchUrl, { headers: fetchHeaders, signal: currentAbortSignal, priority: 'high' });
                            if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                if (this._streamId === activeStreamId) this.switching = false;
                                return Promise.resolve();
                            }
                            if (response && response.status === 416) {
                                const demuxedBuffEnd = (this._sourceBuffer && this._sourceBuffer.buffered.length > 0)
                                    ? this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1)
                                    : 0;
                                const isDurationComplete = this._expectedDuration <= 0 || demuxedBuffEnd >= (this._expectedDuration - 15);
                                if (isDurationComplete) {
                                    streamDone = true;
                                    const startedOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);
                this._streamDone = !startedOffline;
                if (startedOffline) {
                    this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                }
                                    if (this._mediaSource && this._mediaSource.readyState === 'open') {
                                        try { this._mediaSource.endOfStream(); } catch (e) {}
                                    }
                                    await saveProgress(true);
                                    reader = null;
                                } else {
                                    totalBytesAppended = 0;
                                    accumulatedChunks.length = 0;
                                    const cleared = await this._clearSourceBuffer(activeStreamId, currentAbortSignal);
                                    if (cleared === false || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                        if (this._streamId === activeStreamId) this.switching = false;
                                        return Promise.resolve();
                                    }
                                    cachedPartialBytes = 0;
                                    const freshUrl = url.includes('?') ? `${url}&bypass=true` : `${url}?bypass=true`;
                                    response = await fetch(freshUrl, { signal: currentAbortSignal, priority: 'high' });
                                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                        if (this._streamId === activeStreamId) this.switching = false;
                                        return Promise.resolve();
                                    }
                                    if (response && response.ok && response.body) {
                                        reader = response.body.getReader();
                                    } else {
                                        reader = null;
                                    }
                                }
                            } else if (response && (response.ok || response.status === 206) && response.body) {
                                reader = response.body.getReader();
                                if (response.status === 200 && cachedPartialBytes > 0) {
                                    let skipped = 0;
                                    while (skipped < cachedPartialBytes) {
                                        const { value: sChunk, done: sDone } = await reader.read();
                                        if (sDone || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                            try { reader.cancel().catch(() => {}); } catch (e) {}
                                            break;
                                        }
                                        if (sChunk) skipped += sChunk.length;
                                    }
                                }
                            } else {
                                reader = null;
                            }
                        } catch (fetchErr) {
                            reader = null;
                        }
                    } else {
                        const initialChunks = [];
                        let initialBytes = 0;
                        const INITIAL_TARGET_BYTES = 40960;
                        const isSlowInitialNet = Boolean(typeof window !== 'undefined' && typeof window.isSlowNetwork === 'function' && window.isSlowNetwork());
                        const effectiveInitialTargetBytes = isSlowInitialNet
                            ? 24576
                            : INITIAL_TARGET_BYTES;
                        let fetchBackoff = 300;

                        let fetchAttempts = 0;
                        let wakeInitialRetry = null;
                        const onInitialOnlineResume = () => {
                            if (typeof wakeInitialRetry === 'function') {
                                const fn = wakeInitialRetry;
                                wakeInitialRetry = null;
                                fn();
                            }
                        };
                        window.addEventListener('online', onInitialOnlineResume);
                        const cleanupInitialOnlineListener = () => {
                            window.removeEventListener('online', onInitialOnlineResume);
                            wakeInitialRetry = null;
                        };
                        currentAbortSignal.addEventListener('abort', cleanupInitialOnlineListener, { once: true });
                        this._activeInitialFetch = true;

                        const raceWithTimeout = (promise, ms, onTimeout) => {
                            let tId = null;
                            const timeoutPromise = new Promise((_, reject) => {
                                tId = setTimeout(() => {
                                    if (typeof onTimeout === 'function') onTimeout();
                                    reject(new Error('Initial fetch timeout'));
                                }, ms);
                            });
                            return Promise.race([promise, timeoutPromise]).finally(() => clearTimeout(tId));
                        };

                        const recordInitialFetchDiag = (targetFetchUrl, attemptIdx, timeoutMs, elapsedMs, resObj, errObj) => {
                            try {
                                const file = (String(url || '').split('?')[0].split('/').pop()) || '';
                                let proto = null;
                                let dnsMs = null;
                                let connMs = null;
                                let tlsMs = null;
                                let ttfbMs = null;
                                let transferSize = null;
                                if (typeof performance !== 'undefined' && typeof performance.getEntriesByName === 'function') {
                                    const entries = performance.getEntriesByName(targetFetchUrl);
                                    const pe = (entries && entries.length > 0) ? entries[entries.length - 1] : null;
                                    if (pe) {
                                        proto = pe.nextHopProtocol || null;
                                        dnsMs = pe.domainLookupEnd > 0 ? Math.round(pe.domainLookupEnd - pe.domainLookupStart) : null;
                                        connMs = pe.connectEnd > 0 ? Math.round(pe.connectEnd - pe.connectStart) : null;
                                        tlsMs = pe.secureConnectionStart > 0 ? Math.round(pe.connectEnd - pe.secureConnectionStart) : null;
                                        ttfbMs = pe.responseStart > 0 ? Math.round(pe.responseStart - pe.startTime) : null;
                                        transferSize = typeof pe.transferSize === 'number' ? pe.transferSize : null;
                                    }
                                }
                                const rec = {
                                    t: Date.now(),
                                    file,
                                    attempt: attemptIdx,
                                    timeoutMs,
                                    elapsedMs,
                                    status: resObj ? resObj.status : null,
                                    edgeCache: (resObj && resObj.headers && typeof resObj.headers.get === 'function') ? resObj.headers.get('X-Edge-Cache') : null,
                                    serverTiming: (resObj && resObj.headers && typeof resObj.headers.get === 'function') ? resObj.headers.get('Server-Timing') : null,
                                    err: errObj ? (errObj.name || 'Error') : null,
                                    msg: errObj ? String(errObj.message || errObj).slice(0, 120) : null,
                                    online: (typeof navigator !== 'undefined' ? navigator.onLine !== false : true),
                                    isSlow: isSlowInitialNet,
                                    proto,
                                    dnsMs,
                                    connMs,
                                    tlsMs,
                                    ttfbMs,
                                    transferSize,
                                };
                                if (typeof window !== 'undefined') {
                                    if (!Array.isArray(window._audioFetchDiag)) window._audioFetchDiag = [];
                                    window._audioFetchDiag.push(rec);
                                    while (window._audioFetchDiag.length > 20) window._audioFetchDiag.shift();
                                }
                                if (typeof console !== 'undefined' && typeof console.warn === 'function') {
                                    console.warn('[audioFetchDiag]', rec);
                                }
                            } catch (_) {}
                        };

                        try {
                            while (initialBytes < effectiveInitialTargetBytes && !streamDone) {
                                if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                    await saveProgress(false);
                                    if (this._streamId === activeStreamId) this.switching = false;
                                    return Promise.resolve();
                                }

                                const attemptTimeoutMs = (fetchAttempts === 0 && !isSlowInitialNet) ? 5000 : 10000;
                                const attemptStartAt = Date.now();
                                let attemptFetchUrl = '';
                                try {
                                    if (!response || !reader) {
                                        const fetchUrl = url.includes('?') ? `${url}&bypass=true` : `${url}?bypass=true`;
                                        attemptFetchUrl = fetchUrl;
                                        const fetchHeaders = initialBytes > 0 ? { 'Range': `bytes=${initialBytes}-` } : {};
                                        const attemptController = new AbortController();
                                        activeAttemptController = attemptController;
                                        const onParentAbort = () => {
                                            try { attemptController.abort(); } catch (e) {}
                                        };
                                        currentAbortSignal.addEventListener('abort', onParentAbort, { once: true });
                                        try {
                                            response = await raceWithTimeout(
                                                fetch(fetchUrl, { headers: fetchHeaders, signal: attemptController.signal, priority: 'high' }),
                                                attemptTimeoutMs,
                                                () => { try { attemptController.abort(); } catch (e) {} }
                                            );
                                        } finally {
                                            currentAbortSignal.removeEventListener('abort', onParentAbort);
                                        }
                                        const hdrElapsedMs = Math.max(0, Date.now() - attemptStartAt);
                                        if (hdrElapsedMs >= 3000) {
                                            recordInitialFetchDiag(fetchUrl, fetchAttempts, attemptTimeoutMs, hdrElapsedMs, response, null);
                                        }
                                        if (!response.ok && response.status !== 206) throw new Error(`Fetch status: ${response.status}`);
                                        if (!response.body) throw new Error("ReadableStream not supported");
                                        reader = response.body.getReader();
                                        if (initialBytes > 0 && response.status === 200) {
                                            let skippedInit = 0;
                                            while (skippedInit < initialBytes) {
                                                const { value: sChunk, done: sDone } = await raceWithTimeout(
                                                    reader.read(),
                                                    attemptTimeoutMs,
                                                    () => { try { reader.cancel().catch(() => {}); } catch (e) {} }
                                                );
                                                if (sDone || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                                    try { reader.cancel().catch(() => {}); } catch (e) {}
                                                    break;
                                                }
                                                if (sChunk) skippedInit += sChunk.length;
                                            }
                                        }
                                    }

                                    const { value: chunk, done } = await raceWithTimeout(
                                        reader.read(),
                                        attemptTimeoutMs,
                                        () => { try { reader.cancel().catch(() => {}); } catch (e) {} }
                                    );
                                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                        try { reader.cancel().catch(() => {}); } catch (e) {}
                                        abortInitialAttempt();
                                        await saveProgress(false);
                                        if (this._streamId === activeStreamId) this.switching = false;
                                        return Promise.resolve();
                                    }
                                    if (done) {
                                        streamDone = true;
                                        break;
                                    }
                                    if (chunk && chunk.length > 0) {
                                        this._initialRecoveryAutoCount = 0;
                                        initialChunks.push(chunk);
                                        accumulatedChunks.push(chunk);
                                        initialBytes += chunk.length;
                                        totalBytesAppended = initialBytes;
                                    }
                                } catch (initErr) {
                                    if (currentAbortSignal.aborted || this._currentUrl !== url || this._streamId !== activeStreamId) {
                                        cancelInitialStream();
                                        await saveProgress(false);
                                        if (this._streamId === activeStreamId) this.switching = false;
                                        return Promise.resolve();
                                    }
                                    recordInitialFetchDiag(
                                        attemptFetchUrl || (url.includes('?') ? `${url}&bypass=true` : `${url}?bypass=true`),
                                        fetchAttempts,
                                        attemptTimeoutMs,
                                        Math.max(0, Date.now() - attemptStartAt),
                                        response,
                                        initErr
                                    );
                                    fetchAttempts++;
                                    if ((fetchAttempts >= 3 && typeof navigator !== 'undefined' && navigator.onLine === false) || fetchAttempts >= 5) {
                                        cancelInitialStream();
                                        if (this._streamId === activeStreamId) {
                                            this.switching = false;
                                            this._playPending = false;
                                        }
                                        this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                                        await saveProgress(false);
                                        const canAutoRestart = (typeof navigator !== 'undefined' && navigator.onLine !== false && (this._initialRecoveryAutoCount || 0) < 2);
                                        if (canAutoRestart && this._currentUrl === url && this._streamId === activeStreamId && typeof this._triggerBufferRecovery === 'function') {
                                            this._initialRecoveryAutoCount = (this._initialRecoveryAutoCount || 0) + 1;
                                            this._triggerBufferRecovery();
                                            return Promise.resolve();
                                        }
                                        this.dispatchEvent(new Event('error'));
                                        return Promise.resolve();
                                    }
                                    cancelInitialStream();
                                    response = null;
                                    const retryDelay = (typeof navigator !== 'undefined' && navigator.onLine === false) ? 20 : fetchBackoff;
                                    await new Promise(resolve => {
                                        let doneWait = false;
                                        const finish = () => {
                                            if (doneWait) return;
                                            doneWait = true;
                                            clearTimeout(tId);
                                            wakeInitialRetry = null;
                                            resolve();
                                        };
                                        wakeInitialRetry = finish;
                                        const tId = setTimeout(finish, retryDelay);
                                    });
                                    fetchBackoff = Math.min(fetchBackoff * 1.5, 2000);
                                }
                            }
                        } finally {
                            this._activeInitialFetch = false;
                            cleanupInitialOnlineListener();
                            if (typeof window !== 'undefined' && typeof window.notifyInitialAudioFetchSettled === 'function') {
                                window.notifyInitialAudioFetchSettled();
                            }
                        }

                        if (initialChunks.length === 0) throw new Error("Empty audio stream");

                        const combineInitialChunks = () => {
                            const buf = new Uint8Array(initialBytes);
                            let off = 0;
                            for (const c of initialChunks) {
                                buf.set(c, off);
                                off += c.length;
                            }
                            return buf;
                        };
                        let initialCombined = combineInitialChunks();

                        if (this._currentUrl !== url || this._streamId !== activeStreamId) {
                            if (reader) { try { reader.cancel().catch(() => {}); } catch (e) {} }
                            abortInitialAttempt();
                            await saveProgress(false);
                            if (this._streamId === activeStreamId) this.switching = false;
                            return Promise.resolve();
                        }

                        try {
                            this._sourceBuffer.abort();
                            this._sourceBuffer.timestampOffset = 0;
                        } catch (e) {}
                        try {
                            const appendedInit = await this._appendToSourceBuffer(initialCombined.buffer, activeStreamId, currentAbortSignal);
                            if (appendedInit === false || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                if (reader) { try { reader.cancel().catch(() => {}); } catch (e) {} }
                                abortInitialAttempt();
                                if (this._streamId === activeStreamId) this.switching = false;
                                return Promise.resolve();
                            }
                        } catch (initAppendErr) {
                            if (initialBytes < INITIAL_TARGET_BYTES && !streamDone && reader && this._currentUrl === url && this._streamId === activeStreamId && !currentAbortSignal.aborted) {
                                try {
                                    while (initialBytes < INITIAL_TARGET_BYTES && !streamDone) {
                                        const { value: extraChunk, done: extraDone } = await reader.read();
                                        if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) break;
                                        if (extraDone) {
                                            streamDone = true;
                                            break;
                                        }
                                        if (extraChunk && extraChunk.length > 0) {
                                            initialChunks.push(extraChunk);
                                            accumulatedChunks.push(extraChunk);
                                            initialBytes += extraChunk.length;
                                            totalBytesAppended = initialBytes;
                                        }
                                    }
                                    initialCombined = combineInitialChunks();
                                    try {
                                        this._sourceBuffer.abort();
                                        this._sourceBuffer.timestampOffset = 0;
                                    } catch (e) {}
                                    const appendedRetry = await this._appendToSourceBuffer(initialCombined.buffer, activeStreamId, currentAbortSignal);
                                    if (appendedRetry === false || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                        if (reader) { try { reader.cancel().catch(() => {}); } catch (e) {} }
                                        abortInitialAttempt();
                                        if (this._streamId === activeStreamId) this.switching = false;
                                        return Promise.resolve();
                                    }
                                } catch (retryInitAppendErr) {
                                    cancelInitialStream();
                                    if (!(retryInitAppendErr && retryInitAppendErr.name === 'QuotaExceededError')) {
                                        this._msePoisoned = true;
                                    }
                                    throw retryInitAppendErr;
                                }
                            } else {
                                cancelInitialStream();
                                if (!(initAppendErr && initAppendErr.name === 'QuotaExceededError')) {
                                    this._msePoisoned = true;
                                }
                                throw initAppendErr;
                            }
                        }
                        this._lastChunkAt = Date.now();
                        totalBytesAppended = initialBytes;

                        if (this._currentUrl !== url || this._streamId !== activeStreamId) {
                            if (reader) { try { reader.cancel().catch(() => {}); } catch (e) {} }
                            abortInitialAttempt();
                            await saveProgress(false);
                            if (this._streamId === activeStreamId) this.switching = false;
                            return Promise.resolve();
                        }

                        if (this._pendingSeek !== null) {
                            const buffEnd = (this._sourceBuffer && this._sourceBuffer.buffered.length > 0)
                                ? this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1)
                                : 0;
                            const dur = this._expectedDuration || (this.active && this.active.duration) || 0;
                            const isEndSeekTarget = (dur > 0 && this._pendingSeek >= dur - 0.6);
                            const reqLead = (this._streamDone || (dur > 0 && this._pendingSeek >= dur - 2.0)) ? 0 : 2.0;
                            if ((!isEndSeekTarget || this._streamDone) && (buffEnd >= this._pendingSeek + reqLead || this._streamDone)) {
                                const seekTarget = Math.min(this._pendingSeek, Math.max(0, buffEnd - 0.1));
                                this._pendingSeek = null;
                                this._seekingTo = seekTarget;
                                this.active.currentTime = seekTarget;
                                if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                                    safePlay();
                                }
                            } else {
                                this._parkAtPendingSeek(this._pendingSeek, !this._preventAutoplay && !window.wasPausedByUser);
                            }
                        } else {
                            this.active.currentTime = 0;
                            if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                                safePlay();
                            }
                        }

                        if (this._streamId === activeStreamId) this.switching = false;
                        this.dispatchEvent(new Event('loadedmetadata'));
                        this.dispatchEvent(new Event('canplay'));
                        if (this._pendingSeek === null && !this._preventAutoplay && !window.wasPausedByUser && !this.active.paused) {
                            this.dispatchEvent(new Event('play'));
                            this.dispatchEvent(new Event('playing'));
                        }
                        this.dispatchEvent(new Event('progress'));
                    }

                    // Resilient background ingestion stream with network-switch / Range auto-recovery
                    (async () => {
                        let currentActiveReader = null;
                        const readStream = async (activeReader, activeRes = null) => {
                            currentActiveReader = activeReader;
                            try {
                                while (true) {
                                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                        try { activeReader.cancel().catch(() => {}); } catch (e) {}
                                        await saveProgress(false);
                                        break;
                                    }

                                    const { value: nextChunk, done } = await activeReader.read();

                                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                        try { activeReader.cancel().catch(() => {}); } catch (e) {}
                                        await saveProgress(false);
                                        break;
                                    }

                                    if (done) {
                                        const demuxedBuffEnd = (this._sourceBuffer && this._sourceBuffer.buffered.length > 0)
                                            ? this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1)
                                            : 0;

                                        let isLengthComplete = true;
                                        let hasExplicitLength = false;
                                        if (activeRes && activeRes.headers) {
                                            const cr = activeRes.headers.get('Content-Range');
                                            if (cr) {
                                                const m = cr.match(/\/(\d+)$/);
                                                if (m && m[1]) {
                                                    hasExplicitLength = true;
                                                    const totalExpected = parseInt(m[1], 10);
                                                    if (totalBytesAppended < totalExpected) isLengthComplete = false;
                                                }
                                            } else {
                                                const cl = activeRes.headers.get('Content-Length');
                                                if (cl && cachedPartialBytes === 0) {
                                                    hasExplicitLength = true;
                                                    const totalExpected = parseInt(cl, 10);
                                                    if (totalBytesAppended < totalExpected) isLengthComplete = false;
                                                }
                                            }
                                        }

                                        const isDurationComplete = this._expectedDuration <= 0 || demuxedBuffEnd >= (this._expectedDuration - 15);
                                        const isPremature = !isLengthComplete || (!hasExplicitLength && !isDurationComplete);

                                        if (isPremature) {
                                            console.warn("MSE audio stream terminated prematurely. Bytes:", totalBytesAppended, "Demuxed:", demuxedBuffEnd, "Expected:", this._expectedDuration);
                                            await saveProgress(false);
                                            attemptRecovery();
                                            break;
                                        }

                                        streamDone = true;
                                        const startedOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);
                this._streamDone = !startedOffline;
                if (startedOffline) {
                    this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                }
                                        if (this._mediaSource && this._mediaSource.readyState === 'open') {
                                            try { this._mediaSource.endOfStream(); } catch (e) {}
                                        }
                                        await saveProgress(true);
                                        this.dispatchEvent(new Event('progress'));

                                        // Fulfill any pending seek targeting the end of the song
                                        if (this._pendingSeek !== null) {
                                            fulfillPendingSeekOnStreamDone();
                                        }
                                        break;
                                    }

                                    if (nextChunk && nextChunk.length > 0) {
                                        const appendedChunk = await this._appendToSourceBuffer(nextChunk, activeStreamId, currentAbortSignal);
                                        if (appendedChunk === false || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                            try { activeReader.cancel().catch(() => {}); } catch (e) {}
                                            break;
                                        }
                                        accumulatedChunks.push(nextChunk);
                                        totalBytesAppended += nextChunk.length;
                                        this._lastChunkAt = Date.now();
                                        this.dispatchEvent(new Event('progress'));

                                        // Re-anchor lock-screen seekbar on each incoming chunk to keep button as Playing and prevent timer drift
                                        if (typeof updateMediaSessionPosition === 'function') {
                                            const totalDur = this.duration || parseFloat(seekBar.max) || 0;
                                            if (this._pendingSeek !== null) {
                                                updateMediaSessionPosition(this._pendingSeek, totalDur, 0.00001);
                                            } else if (this.switching) {
                                                updateMediaSessionPosition(0, totalDur, 0.00001);
                                            }
                                        }

                                        // Auto-resume playback ONLY if playback stalled due to buffer underrun and player is not paused
                                        if (this._isBufferStalled && !window.wasPausedByUser && !this.active.paused && this._pendingSeek === null && this.active.readyState >= 3) {
                                            this._isBufferStalled = false;
                                        }

                                        // Catch-up seek check: If user requested a seek beyond buffer, fulfill it as soon as target is reached with lead buffer
                                        // End-of-track seeks wait for streamDone so the full current track finishes buffering before advancing.
                                        if (this._pendingSeek !== null && this._sourceBuffer && this._sourceBuffer.buffered.length > 0) {
                                            const buffEnd = this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1);
                                            const dur = this._expectedDuration || (this.active && this.active.duration) || 0;
                                            const isEndSeekTarget = (dur > 0 && this._pendingSeek >= dur - 0.6);
                                            const reqLead = (this._streamDone || (dur > 0 && this._pendingSeek >= dur - 2.0)) ? 0 : 2.0;
                                            if ((!isEndSeekTarget || this._streamDone) && (buffEnd >= this._pendingSeek + reqLead || this._streamDone)) {
                                                const seekTarget = Math.min(this._pendingSeek, Math.max(0, buffEnd - 0.1));
                                                this._pendingSeek = null;
                                                this._pendingSeekUrl = '';
                                                this._isBufferStalled = false;
                                                this._seekingTo = seekTarget;
                                                if (this.active.seeking || Math.abs((this.active.currentTime || 0) - seekTarget) > 0.25) {
                                                    this.active.currentTime = seekTarget;
                                                }
                                                if (typeof lastRenderTime !== 'undefined') lastRenderTime = -1;
                                                if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId && !currentAbortSignal.aborted) {
                                                    if (typeof updateMediaSessionPosition === 'function') {
                                                        const totalDur = this.duration || parseFloat(seekBar.max) || 0;
                                                        updateMediaSessionPosition(seekTarget, totalDur, 1.0);
                                                    }
                                                    this._ensureGainGraph();
                                                    this._resumeGainIfNeeded(false);
                                                    this.active.play().catch(e => {
                                                        if (this._streamId === activeStreamId && (!e || e.name !== 'AbortError')) console.warn("Catch-up seek play:", e);
                                                    });
                                                    if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                                                        navigator.mediaSession.playbackState = 'playing';
                                                    }
                                                    this.dispatchEvent(new Event('play'));
                                                    this.dispatchEvent(new Event('playing'));
                                                }
                                                this.dispatchEvent(new Event('seeked'));
                                                this.dispatchEvent(new Event('timeupdate'));
                                            }
                                        }
                                    }
                                }
                            } catch (streamErr) {
                                if (this._msePoisoned && !currentAbortSignal.aborted && this._streamId === activeStreamId && !streamDone) {
                                    if (currentActiveReader) {
                                        try { currentActiveReader.cancel().catch(() => {}); } catch (e) {}
                                        currentActiveReader = null;
                                    }
                                    if (activeAttemptController) {
                                        try { activeAttemptController.abort(); } catch (e) {}
                                        activeAttemptController = null;
                                    }
                                    console.warn("Background MSE append error poisoned MediaSource; resetting MSE:", streamErr);
                                    this._resetMSE();
                                    if (this._streamId === activeStreamId) {
                                        this.switching = false;
                                        this._playPending = false;
                                    }
                                    if (typeof isMobileDevice !== 'undefined' && isMobileDevice && isMseSupported && !isOpusDirect) {
                                        this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                                    }
                                    this.dispatchEvent(new Event('error'));
                                    return;
                                }
                                await saveProgress(false);
                                if (!currentAbortSignal.aborted && this._streamId === activeStreamId && !streamDone) {
                                    console.warn("Background MSE stream interrupted (network switch). Triggering recovery...");
                                    attemptRecovery();
                                }
                            }
                        };

                        let isRecovering = false;
                        const attemptRecovery = async () => {
                            if (isRecovering || streamDone || currentAbortSignal.aborted || this._currentUrl !== url || this._streamId !== activeStreamId) return;
                            isRecovering = true;
                            if (currentActiveReader) {
                                try { currentActiveReader.cancel().catch(() => {}); } catch (e) {}
                                currentActiveReader = null;
                            }

                            let backoff = 300;
                            while (!streamDone && !currentAbortSignal.aborted && this._currentUrl === url && this._streamId === activeStreamId) {
                                if (typeof navigator !== 'undefined' && navigator.onLine === false) {
                                    await saveProgress(false);
                                    await new Promise(resolve => {
                                        let settled = false;
                                        const doneWait = () => {
                                            if (settled) return;
                                            settled = true;
                                            window.removeEventListener('online', doneWait);
                                            currentAbortSignal.removeEventListener('abort', doneWait);
                                            clearTimeout(waitTimer);
                                            resolve();
                                        };
                                        const waitTimer = setTimeout(doneWait, Math.max(backoff, 1000));
                                        window.addEventListener('online', doneWait, { once: true });
                                        currentAbortSignal.addEventListener('abort', doneWait, { once: true });
                                    });
                                    backoff = 300;
                                    continue;
                                }
                                try {
                                    const resumeUrl = url.includes('?') ? `${url}&bypass=true` : `${url}?bypass=true`;
                                    const resumeRes = await fetch(resumeUrl, {
                                        headers: { 'Range': `bytes=${totalBytesAppended}-` },
                                        signal: currentAbortSignal,
                                        priority: 'high'
                                    });

                                    if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) return;

                                    if (resumeRes.status === 416) {
                                        const demuxedBuffEnd = (this._sourceBuffer && this._sourceBuffer.buffered.length > 0)
                                            ? this._sourceBuffer.buffered.end(this._sourceBuffer.buffered.length - 1)
                                            : 0;
                                        const isDurationComplete = this._expectedDuration <= 0 || demuxedBuffEnd >= (this._expectedDuration - 15);
                                        const cr416 = (resumeRes.headers && resumeRes.headers.get && resumeRes.headers.get('Content-Range')) || '';
                                        const m416 = /\/(\d+)$/.exec(cr416);
                                        const actualTotal416 = (m416 && m416[1]) ? parseInt(m416[1], 10) : 0;
                                        const isAtEnd416 = actualTotal416 > 0 && totalBytesAppended >= actualTotal416;
                                        if (isDurationComplete || isAtEnd416) {
                                            streamDone = true;
                                            const startedOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);
                this._streamDone = !startedOffline;
                if (startedOffline) {
                    this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                }
                                            if (this._mediaSource && this._mediaSource.readyState === 'open') {
                                                try { this._mediaSource.endOfStream(); } catch (e) {}
                                            }
                                            await saveProgress(true);
                                            isRecovering = false;
                                            this.dispatchEvent(new Event('progress'));
                                            if (this._pendingSeek !== null) {
                                                fulfillPendingSeekOnStreamDone();
                                            }
                                            return;
                                        } else {
                                            totalBytesAppended = 0;
                                            accumulatedChunks.length = 0;
                                            const clearedRec = await this._clearSourceBuffer(activeStreamId, currentAbortSignal);
                                            if (clearedRec === false || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                                isRecovering = false;
                                                return;
                                            }
                                            cachedPartialBytes = 0;
                                            continue;
                                        }
                                    }

                                    if (resumeRes.ok || resumeRes.status === 206) {
                                        const isPartial = resumeRes.status === 206;
                                        const newReader = resumeRes.body.getReader();

                                        if (isPartial) {
                                            const crHeader = (resumeRes.headers && resumeRes.headers.get && resumeRes.headers.get('Content-Range')) || '';
                                            const rangeStartMatch = /^bytes\s+(\d+)-/i.exec(crHeader);
                                            const rangeStart = rangeStartMatch ? parseInt(rangeStartMatch[1], 10) : totalBytesAppended;
                                            let overlapLeft = Math.max(0, totalBytesAppended - rangeStart);
                                            let overlapFailed = false;
                                            while (overlapLeft > 0) {
                                                const { value: sChunk, done: sDone } = await newReader.read();
                                                if (sDone || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                                    try { newReader.cancel().catch(() => {}); } catch (e) {}
                                                    overlapFailed = true;
                                                    break;
                                                }
                                                if (sChunk) {
                                                    if (sChunk.length <= overlapLeft) {
                                                        overlapLeft -= sChunk.length;
                                                    } else {
                                                        const rem = sChunk.subarray(overlapLeft);
                                                        overlapLeft = 0;
                                                        const appendedRem = await this._appendToSourceBuffer(rem, activeStreamId, currentAbortSignal);
                                                        if (appendedRem === false || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                                            try { newReader.cancel().catch(() => {}); } catch (e) {}
                                                            overlapFailed = true;
                                                            break;
                                                        }
                                                        accumulatedChunks.push(rem);
                                                        totalBytesAppended += rem.length;
                                                        this._lastChunkAt = Date.now();
                                                        this.dispatchEvent(new Event('progress'));
                                                    }
                                                }
                                            }
                                            if (!overlapFailed) {
                                                isRecovering = false;
                                                await readStream(newReader, resumeRes);
                                                return;
                                            }
                                        } else {
                                            // Fallback if CDN/server ignored Range header: discard leading totalBytesAppended bytes
                                            let skipped = 0;
                                            let skipFailed = false;
                                            while (skipped < totalBytesAppended) {
                                                const { value: sChunk, done: sDone } = await newReader.read();
                                                if (sDone || this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                                    try { newReader.cancel().catch(() => {}); } catch (e) {}
                                                    skipFailed = true;
                                                    break;
                                                }
                                                if (sChunk) skipped += sChunk.length;
                                            }
                                            if (!skipFailed) {
                                                isRecovering = false;
                                                await readStream(newReader, resumeRes);
                                                return;
                                            }
                                        }
                                    }
                                } catch (recErr) {
                                    // Connection still transitioning, wait and retry
                                }

                                await new Promise(r => setTimeout(r, backoff));
                                backoff = Math.min(backoff * 1.5, 3000);
                            }
                            isRecovering = false;
                        };

                        this._triggerBufferRecovery = () => {
                            if (!streamDone && !currentAbortSignal.aborted && this._currentUrl === url && this._streamId === activeStreamId) {
                                attemptRecovery();
                            }
                        };

                        const onOnlineResume = () => {
                            if (!streamDone && !currentAbortSignal.aborted && this._currentUrl === url && this._streamId === activeStreamId) {
                                attemptRecovery();
                            }
                        };
                        const onOfflinePersist = () => {
                            if (!streamDone && !currentAbortSignal.aborted && this._currentUrl === url && this._streamId === activeStreamId) {
                                saveProgress(false);
                            }
                        };

                        window.addEventListener('online', onOnlineResume);
                        window.addEventListener('offline', onOfflinePersist);
                        currentAbortSignal.addEventListener('abort', () => {
                            window.removeEventListener('online', onOnlineResume);
                            window.removeEventListener('offline', onOfflinePersist);
                            if (this._triggerBufferRecovery) this._triggerBufferRecovery = null;
                        });

                        if (streamDone) {
                            if (this._currentUrl !== url || this._streamId !== activeStreamId || currentAbortSignal.aborted) {
                                return;
                            }
                            const startedOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);
                            this._streamDone = !startedOffline;
                            if (startedOffline) {
                                this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                            }
                            if (this._mediaSource && this._mediaSource.readyState === 'open') {
                                try { this._mediaSource.endOfStream(); } catch (e) {}
                            }
                            await saveProgress(true);
                            this.dispatchEvent(new Event('progress'));
                            if (this._pendingSeek !== null) {
                                fulfillPendingSeekOnStreamDone();
                            }
                        } else if (reader) {
                            readStream(reader, response);
                        } else {
                            attemptRecovery();
                        }
                    })();
                } catch (e) {
                    if (!currentAbortSignal.aborted && this._streamId === activeStreamId) {
                        if (totalBytesAppended > 0 && this._sourceBuffer && this._sourceBuffer.buffered.length > 0) {
                            console.warn("MSE network fetch error with partial buffer already playing; retaining MSE and attempting recovery:", e);
                            if (typeof this._triggerBufferRecovery === 'function') {
                                this._triggerBufferRecovery();
                            }
                        } else if (typeof navigator !== 'undefined' && navigator.onLine === false) {
                            if (this._streamId === activeStreamId) {
                                this.switching = false;
                                this._playPending = false;
                            }
                            this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                            this.dispatchEvent(new Event('error'));
                        } else if (typeof isMobileDevice !== 'undefined' && isMobileDevice && isMseSupported && !isOpusDirect) {
                            console.warn("MSE streaming error on mobile; preserving permanent MSE src:", e);
                            if (this._msePoisoned || (this.active && this.active.error) || !this._mediaSource || this._mediaSource.readyState === 'closed' || this._mediaSource.readyState === 'ended') {
                                this._resetMSE();
                            }
                            if (this._streamId === activeStreamId) {
                                this.switching = false;
                                this._playPending = false;
                            }
                            this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                            this.dispatchEvent(new Event('error'));
                        } else {
                            console.warn("MSE streaming error, falling back to standard HTML5 Audio:", e);
                            this._isDirectAudio = true;
                            this._clearSourceBuffer(activeStreamId, currentAbortSignal).catch(() => {});
                            const startedOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);
                this._streamDone = !startedOffline;
                if (startedOffline) {
                    this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                }
                            if (this._streamId === activeStreamId) this.switching = false;
                            const fallbackSeek = (this._pendingSeek !== null)
                                ? this._pendingSeek
                                : ((resumePosition !== null && resumePosition > 0) ? resumePosition : Math.max(this.lastKnownTime || 0, this.active.currentTime || 0));
                            this.active.src = url;
                            if (fallbackSeek > 0) {
                                const onFallbackMeta = () => {
                                    this.active.removeEventListener('loadedmetadata', onFallbackMeta);
                                    if (this._streamId === activeStreamId) {
                                        this._pendingSeek = null;
                                        this._pendingSeekUrl = '';
                                    }
                                    try { this.active.currentTime = fallbackSeek; } catch (_) {}
                                };
                                if (this.active.readyState >= 1) {
                                    this._pendingSeek = null;
                                    this._pendingSeekUrl = '';
                                    try { this.active.currentTime = fallbackSeek; } catch (_) {}
                                } else {
                                    this.active.addEventListener('loadedmetadata', onFallbackMeta, { once: true });
                                }
                            }
                            if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                                safePlay();
                            }
                        }
                    }
                }
            } else {
                this._isDirectAudio = true;
                if (typeof this._resolveMseReady === 'function') {
                    const prevResolve = this._resolveMseReady;
                    this._resolveMseReady = null;
                    try { prevResolve(); } catch (e) {}
                }
                if (this._sourceBuffer) {
                    try {
                        if (this._mediaSource && this._mediaSource.readyState !== 'closed') {
                            this._mediaSource.removeSourceBuffer(this._sourceBuffer);
                        }
                    } catch (e) {}
                    this._sourceBuffer = null;
                }
                if (this._mediaSourceUrl) {
                    try { URL.revokeObjectURL(this._mediaSourceUrl); } catch (e) {}
                    this._mediaSourceUrl = null;
                }
                this._mediaSource = null;
                this._mseInitialized = false;
                this._mseEnabled = false;
                if (this._streamAbortController) {
                    try { this._streamAbortController.abort(); } catch (e) {}
                    this._streamAbortController = null;
                }
                const startedOffline = (typeof navigator !== 'undefined' && navigator.onLine === false);
                this._streamDone = !startedOffline;
                if (startedOffline) {
                    this._armInitialBufferRecovery(url, activeStreamId, this._expectedDuration || expectedDuration || 0);
                }
                if (!this._preventAutoplay && !window.wasPausedByUser && this._streamId === activeStreamId) {
                    if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                        navigator.mediaSession.playbackState = "playing";
                    }
                    this.active.src = url;
                    if (this._pendingSeek !== null) {
                        if (this.active.readyState >= 1) {
                            try { this.active.currentTime = this._pendingSeek; } catch (e) {}
                            this._pendingSeek = null;
                        } else {
                            const onReady = () => {
                                this.active.removeEventListener('loadedmetadata', onReady);
                                this.active.removeEventListener('canplay', onReady);
                                if (this._pendingSeek !== null && this._streamId === activeStreamId) {
                                    try { this.active.currentTime = this._pendingSeek; } catch (e) {}
                                    this._pendingSeek = null;
                                }
                            };
                            this.active.addEventListener('loadedmetadata', onReady, { once: true });
                            this.active.addEventListener('canplay', onReady, { once: true });
                        }
                    }
                    safePlay();
                } else {
                    this.active.src = url;
                    if (this._pendingSeek !== null) {
                        if (this.active.readyState >= 1) {
                            try { this.active.currentTime = this._pendingSeek; } catch (e) {}
                            this._pendingSeek = null;
                        } else {
                            const onReady = () => {
                                this.active.removeEventListener('loadedmetadata', onReady);
                                this.active.removeEventListener('canplay', onReady);
                                if (this._pendingSeek !== null && this._streamId === activeStreamId) {
                                    try { this.active.currentTime = this._pendingSeek; } catch (e) {}
                                    this._pendingSeek = null;
                                }
                            };
                            this.active.addEventListener('loadedmetadata', onReady, { once: true });
                            this.active.addEventListener('canplay', onReady, { once: true });
                        }
                    }
                    this.active.load();
                }
                if (this._streamId === activeStreamId) {
                    this.switching = false;
                    if (this._preventAutoplay || window.wasPausedByUser) {
                        this._playPending = false;
                    }
                }
            }

            return Promise.resolve();
        }
    }
    const audioPlayer = new DualAudioPingPong();

    const currentTitle = document.getElementById("current-title");
    const currentChannel = document.getElementById("current-channel");
    const albumArtContainer = document.getElementById("album-art-container");
    const albumArt = document.getElementById("album-art-image");
    const thumbToggleHint = document.getElementById("thumb-toggle-hint");
    
    const btnPlayPause = document.getElementById("btn-play-pause");
    const iconPlay = document.getElementById("icon-play");
    const iconPause = document.getElementById("icon-pause");
    
    const btnPrev = document.getElementById("btn-prev");
    const btnNext = document.getElementById("btn-next");
    const btnShuffle = document.getElementById("btn-shuffle");
    const iconShuffle = document.getElementById("icon-shuffle");
    const iconShuffleOne = document.getElementById("icon-shuffle-one");
    const btnRepeat = document.getElementById("btn-repeat");
    const iconRepeat = document.getElementById("icon-repeat");
    const iconRepeatOne = document.getElementById("icon-repeat-one");

    const nowPlaying = document.getElementById("now-playing");
    const btnCollapse = document.getElementById("btn-collapse");

    const seekBar = document.getElementById("seek-bar");
    const currentTimeDisplay = document.getElementById("current-time");
    const totalTimeDisplay = document.getElementById("total-time");
    
    const lyricsToggleHint = document.getElementById("lyrics-toggle-hint");
    const lyricsContainer = document.getElementById("lyrics-container");
    const lyricsContent = document.getElementById("lyrics-content");
