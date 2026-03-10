/**
 * Chat logic with reliable non-streaming rendering and history hydration.
 */
const Chat = {
    _currentConversationId: null,
    _isLoading: false,
    _totalCost: 0,

    /**
     * Send a question via the chat API.
     * @param {string} question
     */
    async send(question) {
        if (this._isLoading || !question.trim()) return;

        this._isLoading = true;
        this._totalCost = 0;

        const messagesContainer = document.getElementById('messages-container');
        const welcomeScreen = document.getElementById('welcome-screen');
        const sendBtn = document.getElementById('btn-send');

        if (welcomeScreen) welcomeScreen.classList.add('hidden');
        messagesContainer.classList.remove('hidden');

        this._appendUserMessage(question);

        const assistantBlock = this._createAssistantBlock();
        messagesContainer.appendChild(assistantBlock);
        this._setStatus(assistantBlock, 'Querying models and synthesizing the final answer...');
        this._scrollToBottom();

        if (sendBtn) sendBtn.disabled = true;

        try {
            const response = await fetch('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    question,
                    conversation_id: this._currentConversationId,
                    orchestrator_model: Providers.getSelectedOrchestrator(),
                    enabled_providers: Providers.getEnabledForQuery(),
                    stream: false,
                }),
            });

            if (!response.ok) {
                throw new Error(await this._readErrorMessage(response));
            }

            const payload = await this._readChatPayload(response);
            this._currentConversationId = payload.conversation_id || this._currentConversationId;
            this._totalCost = payload.total_cost_usd || 0;

            this._renderAssistantResult(assistantBlock, payload);
            Cost.updateBadge(this._totalCost);

            if (typeof App !== 'undefined') {
                await App.loadConversations();
                if (typeof App.closeSidebarOnMobile === 'function') {
                    App.closeSidebarOnMobile();
                }
            }
        } catch (error) {
            console.error('Chat error:', error);
            this._showError(assistantBlock, error.message || 'Request failed');
        } finally {
            this._isLoading = false;
            if (sendBtn) sendBtn.disabled = false;
            this._scrollToBottom();
        }
    },

    /**
     * Load a conversation from history.
     * @param {string} conversationId
     */
    async loadConversation(conversationId) {
        this._currentConversationId = conversationId;

        const container = document.getElementById('messages-container');
        const welcomeScreen = document.getElementById('welcome-screen');
        container.innerHTML = '';
        if (welcomeScreen) welcomeScreen.classList.add('hidden');
        container.classList.remove('hidden');

        try {
            const resp = await fetch(`/api/history/${conversationId}`);
            if (!resp.ok) {
                throw new Error(await this._readErrorMessage(resp));
            }

            const data = await resp.json();
            const messages = data.messages || [];

            if (!messages.length) {
                if (welcomeScreen) welcomeScreen.classList.remove('hidden');
                return;
            }

            for (const msg of messages) {
                if (msg.role === 'user') {
                    this._appendUserMessage(msg.content || '');
                    continue;
                }

                if (msg.role === 'assistant') {
                    const block = this._createAssistantBlock();
                    container.appendChild(block);

                    this._renderAssistantResult(block, {
                        individual_responses: msg.individual_responses || [],
                        synthesis: {
                            content: (msg.content || '').trim() || this._buildFallbackSynthesis(msg.individual_responses || []),
                            used_fallback: !(msg.content || '').trim(),
                            error: null,
                        },
                        total_cost_usd: this._sumResponseCosts(msg.individual_responses || []),
                    });
                }
            }

            this._scrollToBottom();
        } catch (error) {
            console.error('Failed to load conversation:', error);
            if (!container.children.length) {
                this._showHistoryLoadError(container, error.message || 'Failed to load conversation');
            }
        }
    },

    /**
     * Start a new conversation.
     */
    newConversation() {
        this._currentConversationId = null;
        this._totalCost = 0;

        const container = document.getElementById('messages-container');
        const welcomeScreen = document.getElementById('welcome-screen');

        container.innerHTML = '';
        container.classList.add('hidden');
        if (welcomeScreen) welcomeScreen.classList.remove('hidden');

        Cost.reset();
        this._focusInput();
    },

    scrollToBottom(behavior = 'auto') {
        this._scrollToBottom(behavior);
    },

    async _readChatPayload(response) {
        const contentType = response.headers.get('content-type') || '';

        if (contentType.includes('application/json')) {
            const payload = await response.json();
            return this._normalizePayload(payload);
        }

        // Backward-compatible path for older SSE responses.
        const text = await response.text();
        return this._normalizePayload(this._payloadFromSSE(text));
    },

    async _readErrorMessage(response) {
        const contentType = response.headers.get('content-type') || '';
        try {
            if (contentType.includes('application/json')) {
                const payload = await response.json();
                return payload.detail || payload.error || `HTTP ${response.status}`;
            }

            const text = await response.text();
            return text || `HTTP ${response.status}`;
        } catch (error) {
            return `HTTP ${response.status}`;
        }
    },

    _normalizePayload(payload) {
        const normalized = payload || {};
        normalized.individual_responses = normalized.individual_responses || [];
        normalized.synthesis = normalized.synthesis || {};
        normalized.synthesis.content = normalized.synthesis.content || '';
        normalized.synthesis.error = normalized.synthesis.error || null;
        normalized.synthesis.used_fallback = Boolean(normalized.synthesis.used_fallback);
        normalized.total_cost_usd = normalized.total_cost_usd || this._sumResponseCosts(normalized.individual_responses);
        return normalized;
    },

    _payloadFromSSE(text) {
        const events = this._parseSSE(text);
        const payload = {
            individual_responses: [],
            synthesis: {
                content: '',
                error: null,
                used_fallback: false,
            },
            total_cost_usd: 0,
            conversation_id: null,
        };

        for (const event of events) {
            if (event.type === 'individual' && event.data) {
                payload.individual_responses.push(event.data);
                payload.total_cost_usd += Number(event.data.cost_usd || 0);
            } else if (event.type === 'synthesis') {
                const token = typeof event.data === 'object' && event.data !== null
                    ? event.data.token
                    : event.data;
                if (token) {
                    payload.synthesis.content += token;
                }
                if (event.data && typeof event.data === 'object' && event.data.used_fallback) {
                    payload.synthesis.used_fallback = true;
                }
            } else if (event.type === 'done' && event.data) {
                payload.conversation_id = event.data.conversation_id || payload.conversation_id;
                payload.total_cost_usd = event.data.total_cost_usd || payload.total_cost_usd;
            } else if (event.type === 'error' && event.data) {
                payload.synthesis.error = event.data.error || 'Unknown error';
            }
        }

        return payload;
    },

    _parseSSE(text) {
        const events = [];
        const lines = text.split('\n');
        let currentEvent = null;

        for (const line of lines) {
            if (line.startsWith('event:')) {
                if (currentEvent) events.push(currentEvent);
                currentEvent = { type: line.slice(6).trim(), data: null };
                continue;
            }

            if (line.startsWith('data:') && currentEvent) {
                const raw = line.slice(5).trim();
                try {
                    currentEvent.data = JSON.parse(raw);
                } catch (error) {
                    currentEvent.data = raw;
                }
                continue;
            }

            if (!line.trim() && currentEvent) {
                events.push(currentEvent);
                currentEvent = null;
            }
        }

        if (currentEvent) events.push(currentEvent);
        return events;
    },

    _renderAssistantResult(block, payload) {
        const responses = payload.individual_responses || [];
        const synthesis = payload.synthesis || {};
        const synthesisText = (synthesis.content || '').trim() || this._buildFallbackSynthesis(responses);

        this._clearStatus(block);
        this._renderIndividualResponses(block, responses);

        if (synthesisText) {
            this._setSynthesis(block, synthesisText, {
                note: synthesis.used_fallback
                    ? 'Fallback content is shown because the orchestrator response was unavailable.'
                    : '',
            });
        } else if (synthesis.error) {
            this._showError(block, synthesis.error);
        } else {
            this._showError(block, 'No synthesized answer was returned.');
        }

        const costEl = block.querySelector('.message-cost');
        if (costEl) {
            costEl.textContent = `Total: ${Cost.format(payload.total_cost_usd || this._sumResponseCosts(responses))}`;
        }

        this._scrollToBottom();
    },

    _renderIndividualResponses(block, responses) {
        const responsesContainer = block.querySelector('.individual-responses');
        if (!responsesContainer) return;

        responsesContainer.innerHTML = '';
        for (const response of responses) {
            responsesContainer.appendChild(this._createIndividualResponseElement(response));
        }
    },

    _createIndividualResponseElement(data) {
        const latency = data.latency_ms ? `${Math.round(data.latency_ms)}ms` : '';
        const tokens = data.tokens_out ? `${data.tokens_out} tok` : '';
        const cost = data.cost_usd ? Cost.format(data.cost_usd) : '';
        const responseEl = document.createElement('div');

        responseEl.className = 'individual-response';
        responseEl.innerHTML = `
            <div class="individual-response-header" role="button" tabindex="0" aria-expanded="false">
                <span class="provider-name">${data.error ? '⚠️' : '✓'} ${this._escapeHtml(data.provider || 'unknown')} <small style="color:var(--text-muted)">(${this._escapeHtml(data.model || 'unknown')})</small></span>
                <span class="response-meta">
                    ${latency ? `<span>${latency}</span>` : ''}
                    ${tokens ? `<span>${tokens}</span>` : ''}
                    ${cost ? `<span>${cost}</span>` : ''}
                    <span class="expand-icon">▼</span>
                </span>
            </div>
            <div class="individual-response-body">
                <div class="individual-response-content">${data.error ? `Error: ${this._escapeHtml(data.error)}` : this._escapeHtml(data.content || '')}</div>
            </div>
        `;

        const header = responseEl.querySelector('.individual-response-header');
        const toggle = () => {
            const expanded = responseEl.classList.toggle('expanded');
            header.setAttribute('aria-expanded', String(expanded));
        };

        header.addEventListener('click', toggle);
        header.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                toggle();
            }
        });

        return responseEl;
    },

    _setStatus(block, message) {
        const statusEl = block.querySelector('.status-indicator');
        if (!statusEl) return;

        statusEl.innerHTML = `
            <div class="spinner"></div>
            <span>${this._escapeHtml(message)}</span>
        `;
    },

    _clearStatus(block) {
        const statusEl = block.querySelector('.status-indicator');
        if (statusEl) statusEl.remove();
    },

    _setSynthesis(block, text, options = {}) {
        const synthesisContainer = block.querySelector('.synthesis-container');
        const content = block.querySelector('.synthesis-content');
        const note = block.querySelector('.synthesis-note');

        if (!synthesisContainer || !content || !note) return;

        synthesisContainer.classList.remove('hidden');
        content.textContent = text;

        if (options.note) {
            note.textContent = options.note;
            note.classList.remove('hidden');
        } else {
            note.textContent = '';
            note.classList.add('hidden');
        }
    },

    _showError(block, message) {
        this._clearStatus(block);
        this._setSynthesis(block, `Error: ${message}`);
        const synthesisContainer = block.querySelector('.synthesis-container');
        if (synthesisContainer) {
            synthesisContainer.classList.add('is-error');
        }
    },

    _showHistoryLoadError(container, message) {
        const block = this._createAssistantBlock();
        container.appendChild(block);
        this._showError(block, message);
    },

    _appendUserMessage(text) {
        const container = document.getElementById('messages-container');
        const msgEl = document.createElement('div');
        msgEl.className = 'message message-user';
        msgEl.innerHTML = `<div class="message-bubble">${this._escapeHtml(text)}</div>`;
        container.appendChild(msgEl);
    },

    _createAssistantBlock() {
        const block = document.createElement('div');
        block.className = 'message message-assistant';
        block.innerHTML = `
            <div class="status-indicator">
                <div class="spinner"></div>
                <span>Preparing query...</span>
            </div>
            <div class="individual-responses"></div>
            <div class="synthesis-container hidden">
                <div class="synthesis-label">
                    <span>✨</span>
                    <span>Synthesized Answer</span>
                </div>
                <div class="synthesis-content"></div>
                <div class="synthesis-note hidden"></div>
            </div>
            <div class="message-cost"></div>
        `;
        return block;
    },

    _buildFallbackSynthesis(responses) {
        const successfulResponse = (responses || []).find((resp) => {
            return !resp.error && resp.content && resp.content.trim();
        });

        if (successfulResponse) {
            return successfulResponse.content.trim();
        }

        if ((responses || []).length) {
            return 'No provider returned a usable synthesized answer for this turn.';
        }

        return '';
    },

    _sumResponseCosts(responses) {
        return (responses || []).reduce((total, response) => {
            return total + Number(response.cost_usd || 0);
        }, 0);
    },

    _scrollToBottom(behavior = 'auto') {
        const chatView = document.getElementById('chat-view');
        const container = document.getElementById('messages-container');

        if (!chatView || !container) return;

        const scroll = () => {
            const lastMessage = container.lastElementChild;
            if (lastMessage && typeof lastMessage.scrollIntoView === 'function') {
                lastMessage.scrollIntoView({ block: 'end', behavior });
            } else {
                chatView.scrollTop = chatView.scrollHeight;
            }
        };

        requestAnimationFrame(() => requestAnimationFrame(scroll));
    },

    _focusInput() {
        const input = document.getElementById('message-input');
        if (input) input.focus();
    },

    _escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    },
};
