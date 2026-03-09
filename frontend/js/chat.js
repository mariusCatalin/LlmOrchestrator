/**
 * Chat SSE streaming logic.
 */
const Chat = {
    _currentConversationId: null,
    _isStreaming: false,
    _eventSource: null,
    _totalCost: 0,

    /**
     * Send a question via the chat API and handle SSE events.
     * @param {string} question - The user's question
     */
    async send(question) {
        if (this._isStreaming || !question.trim()) return;
        this._isStreaming = true;
        this._totalCost = 0;

        const messagesContainer = document.getElementById('messages-container');
        const welcomeScreen = document.getElementById('welcome-screen');

        // Hide welcome screen
        if (welcomeScreen) welcomeScreen.classList.add('hidden');
        messagesContainer.classList.remove('hidden');

        // Add user message bubble
        this._appendUserMessage(question);

        // Create the assistant message container
        const assistantBlock = this._createAssistantBlock();
        messagesContainer.appendChild(assistantBlock);
        this._scrollToBottom();

        // Disable send button
        const sendBtn = document.getElementById('btn-send');
        if (sendBtn) sendBtn.disabled = true;

        try {
            const response = await fetch('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    question: question,
                    conversation_id: this._currentConversationId,
                    orchestrator_model: Providers.getSelectedOrchestrator(),
                    enabled_providers: Providers.getEnabledForQuery(),
                }),
            });

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop(); // Keep the incomplete line in buffer

                let eventType = '';
                let eventData = '';

                for (const line of lines) {
                    if (line.startsWith('event:')) {
                        eventType = line.slice(6).trim();
                    } else if (line.startsWith('data:')) {
                        eventData = line.slice(5).trim();
                    } else if (line === '' && eventType && eventData) {
                        this._handleSSEEvent(eventType, eventData, assistantBlock);
                        eventType = '';
                        eventData = '';
                    }
                }
            }
        } catch (e) {
            console.error('Chat error:', e);
            this._showError(assistantBlock, e.message);
        } finally {
            this._isStreaming = false;
            if (sendBtn) sendBtn.disabled = false;
            // Remove streaming cursor
            const cursor = assistantBlock.querySelector('.cursor');
            if (cursor) cursor.remove();
        }
    },

    /**
     * Handle an incoming SSE event.
     */
    _handleSSEEvent(type, data, block) {
        let parsed;
        try {
            parsed = JSON.parse(data);
        } catch {
            return;
        }

        switch (type) {
            case 'cost_estimate':
                this._handleCostEstimate(parsed);
                break;
            case 'status':
                this._handleStatus(parsed, block);
                break;
            case 'individual':
                this._handleIndividualResponse(parsed, block);
                break;
            case 'synthesis':
                this._handleSynthesisToken(parsed, block);
                break;
            case 'done':
                this._handleDone(parsed, block);
                break;
            case 'error':
                this._showError(block, parsed.error);
                break;
        }
    },

    _handleCostEstimate(data) {
        if (data.total_usd !== undefined) {
            Cost.updateBadge(data.total_usd);
        }
    },

    _handleStatus(data, block) {
        const statusEl = block.querySelector('.status-indicator');
        if (!statusEl) return;

        if (data.phase === 'querying') {
            statusEl.innerHTML = `
                <div class="spinner"></div>
                <div>
                    <div>Querying ${data.providers.length} models...</div>
                    <div class="status-provider-checks">
                        ${data.providers.map(p => `<span class="provider-check" data-provider="${p}">⏳ ${p}</span>`).join('')}
                    </div>
                </div>
            `;
        } else if (data.phase === 'synthesizing') {
            statusEl.innerHTML = `
                <div class="spinner"></div>
                <span>Synthesizing with ${data.orchestrator}...</span>
            `;
        }

        if (data.conversation_id) {
            this._currentConversationId = data.conversation_id;
        }
    },

    _handleIndividualResponse(data, block) {
        // Mark the provider as done in status
        const check = block.querySelector(`.provider-check[data-provider="${data.provider}"]`);
        if (check) {
            if (data.error) {
                check.className = 'provider-check error';
                check.textContent = `✗ ${data.provider}`;
            } else {
                check.className = 'provider-check done';
                check.textContent = `✓ ${data.provider}`;
            }
        }

        // Add to individual responses
        const responsesContainer = block.querySelector('.individual-responses');
        if (!responsesContainer) return;

        const latency = data.latency_ms ? `${Math.round(data.latency_ms)}ms` : '';
        const tokens = data.tokens_out ? `${data.tokens_out} tok` : '';
        const cost = data.cost_usd ? Cost.format(data.cost_usd) : '';

        const respEl = document.createElement('div');
        respEl.className = 'individual-response';
        respEl.innerHTML = `
            <div class="individual-response-header">
                <span class="provider-name">${data.error ? '⚠️' : '✓'} ${data.provider} <small style="color:var(--text-muted)">(${data.model})</small></span>
                <span class="response-meta">
                    ${latency ? `<span>${latency}</span>` : ''}
                    ${tokens ? `<span>${tokens}</span>` : ''}
                    ${cost ? `<span>${cost}</span>` : ''}
                    <span class="expand-icon">▼</span>
                </span>
            </div>
            <div class="individual-response-body">
                <div class="individual-response-content">${data.error ? `Error: ${data.error}` : this._escapeHtml(data.content)}</div>
            </div>
        `;

        // Toggle expand/collapse
        const header = respEl.querySelector('.individual-response-header');
        header.addEventListener('click', () => {
            respEl.classList.toggle('expanded');
        });

        responsesContainer.appendChild(respEl);
        this._totalCost += data.cost_usd || 0;

        this._scrollToBottom();
    },

    _handleSynthesisToken(data, block) {
        const statusEl = block.querySelector('.status-indicator');
        if (statusEl) statusEl.classList.add('hidden');

        const synthesisContainer = block.querySelector('.synthesis-container');
        if (synthesisContainer) synthesisContainer.classList.remove('hidden');

        const content = block.querySelector('.synthesis-content');
        if (!content) return;

        // Remove cursor before adding text, then re-add
        let cursor = content.querySelector('.cursor');
        if (cursor) cursor.remove();

        content.insertAdjacentText('beforeend', data.token);

        // Re-add cursor
        cursor = document.createElement('span');
        cursor.className = 'cursor';
        content.appendChild(cursor);

        this._scrollToBottom();
    },

    _handleDone(data, block) {
        if (data.conversation_id) {
            this._currentConversationId = data.conversation_id;
        }

        // Update total cost with actual cost
        if (data.total_cost_usd) {
            this._totalCost = data.total_cost_usd;
        }
        Cost.updateBadge(this._totalCost);

        // Add cost info to message
        const costEl = block.querySelector('.message-cost');
        if (costEl) {
            costEl.textContent = `💰 Total: ${Cost.format(this._totalCost)}`;
        }

        // Remove status indicator
        const statusEl = block.querySelector('.status-indicator');
        if (statusEl) statusEl.remove();

        // Refresh conversation list
        if (typeof App !== 'undefined') {
            App.loadConversations();
        }
    },

    _showError(block, message) {
        const content = block.querySelector('.synthesis-content');
        if (content) {
            content.innerHTML = `<span style="color: var(--error);">⚠️ Error: ${this._escapeHtml(message)}</span>`;
        }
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
            </div>
            <div class="message-cost"></div>
        `;
        return block;
    },

    _scrollToBottom() {
        const chatView = document.getElementById('chat-view');
        if (chatView) {
            chatView.scrollTop = chatView.scrollHeight;
        }
    },

    _escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    },

    /**
     * Load a conversation from history.
     * @param {string} conversationId
     */
    async loadConversation(conversationId) {
        this._currentConversationId = conversationId;
        const container = document.getElementById('messages-container');
        const welcomeScreen = document.getElementById('welcome-screen');

        try {
            const resp = await fetch(`/api/history/${conversationId}`);
            const data = await resp.json();

            if (welcomeScreen) welcomeScreen.classList.add('hidden');
            container.innerHTML = '';
            container.classList.remove('hidden');

            for (const msg of data.messages || []) {
                if (msg.role === 'user') {
                    this._appendUserMessage(msg.content);
                } else if (msg.role === 'assistant') {
                    const block = this._createAssistantBlock();
                    // Remove status indicator for loaded messages
                    const status = block.querySelector('.status-indicator');
                    if (status) status.remove();

                    // Show individual responses
                    const responsesContainer = block.querySelector('.individual-responses');
                    for (const resp of msg.individual_responses || []) {
                        const respEl = document.createElement('div');
                        respEl.className = 'individual-response';
                        respEl.innerHTML = `
                            <div class="individual-response-header">
                                <span class="provider-name">✓ ${resp.provider} <small style="color:var(--text-muted)">(${resp.model})</small></span>
                                <span class="response-meta">
                                    <span>${Math.round(resp.latency_ms)}ms</span>
                                    <span>${resp.tokens_out} tok</span>
                                    <span>${Cost.format(resp.cost_usd)}</span>
                                    <span class="expand-icon">▼</span>
                                </span>
                            </div>
                            <div class="individual-response-body">
                                <div class="individual-response-content">${this._escapeHtml(resp.content)}</div>
                            </div>
                        `;
                        const header = respEl.querySelector('.individual-response-header');
                        header.addEventListener('click', () => respEl.classList.toggle('expanded'));
                        responsesContainer.appendChild(respEl);
                    }

                    // Show synthesis
                    const synthesisContainer = block.querySelector('.synthesis-container');
                    synthesisContainer.classList.remove('hidden');
                    const content = block.querySelector('.synthesis-content');
                    content.textContent = msg.content;

                    container.appendChild(block);
                }
            }
        } catch (e) {
            console.error('Failed to load conversation:', e);
        }
    },

    /**
     * Start a new conversation.
     */
    newConversation() {
        this._currentConversationId = null;
        const container = document.getElementById('messages-container');
        const welcomeScreen = document.getElementById('welcome-screen');
        container.innerHTML = '';
        if (welcomeScreen) welcomeScreen.classList.remove('hidden');
        Cost.reset();
    }
};
