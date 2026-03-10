/**
 * Chat logic - simplified version without streaming issues.
 */
const Chat = {
    _currentConversationId: null,
    _isStreaming: false,
    _totalCost: 0,

    /**
     * Send a question via the chat API.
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

        // Update status
        const statusEl = assistantBlock.querySelector('.status-indicator');
        if (statusEl) {
            statusEl.innerHTML = '<div class="spinner"></div><span>Querying models...</span>';
        }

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

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            const text = await response.text();
            
            // Parse SSE events from the response
            const events = this._parseSSE(text);
            
            // Process events
            let synthesisContent = '';
            let hasError = false;
            
            for (const event of events) {
                if (event.type === 'individual') {
                    this._handleIndividualResponse(event.data, assistantBlock);
                } else if (event.type === 'synthesis') {
                    if (event.data.token) {
                        synthesisContent += event.data.token;
                    }
                } else if (event.type === 'done') {
                    if (event.data.conversation_id) {
                        this._currentConversationId = event.data.conversation_id;
                    }
                    if (event.data.total_cost_usd) {
                        this._totalCost = event.data.total_cost_usd;
                    }
                } else if (event.type === 'error') {
                    hasError = true;
                    this._showError(assistantBlock, event.data.error || 'Unknown error');
                }
            }

            // Show synthesis
            if (!hasError && synthesisContent) {
                const synthesisContainer = assistantBlock.querySelector('.synthesis-container');
                if (synthesisContainer) {
                    synthesisContainer.classList.remove('hidden');
                    const content = assistantBlock.querySelector('.synthesis-content');
                    if (content) {
                        content.textContent = synthesisContent;
                    }
                }
                
                // Update cost
                const costEl = assistantBlock.querySelector('.message-cost');
                if (costEl) {
                    costEl.textContent = `💰 Total: ${Cost.format(this._totalCost)}`;
                }
            }

            // Remove status
            if (statusEl) statusEl.remove();

            // Refresh conversations
            if (typeof App !== 'undefined') {
                App.loadConversations();
            }

        } catch (e) {
            console.error('Chat error:', e);
            this._showError(assistantBlock, e.message);
            if (statusEl) {
                statusEl.innerHTML = `<span style="color: var(--error);">⚠️ Error: ${this._escapeHtml(e.message)}</span>`;
            }
        } finally {
            this._isStreaming = false;
            if (sendBtn) sendBtn.disabled = false;
        }
    },

    /**
     * Parse SSE response into events.
     */
    _parseSSE(text) {
        const events = [];
        const lines = text.split('\n');
        let currentEvent = null;
        
        for (const line of lines) {
            if (line.startsWith('event:')) {
                if (currentEvent) {
                    events.push(currentEvent);
                }
                currentEvent = { type: line.slice(6).trim(), data: null };
            } else if (line.startsWith('data:')) {
                if (currentEvent) {
                    try {
                        currentEvent.data = JSON.parse(line.slice(5).trim());
                    } catch (e) {
                        currentEvent.data = line.slice(5).trim();
                    }
                }
            } else if (line === '' && currentEvent) {
                events.push(currentEvent);
                currentEvent = null;
            }
        }
        
        if (currentEvent) {
            events.push(currentEvent);
        }
        
        return events;
    },

    _handleIndividualResponse(data, block) {
        if (!data) return;
        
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
                <div class="individual-response-content">${data.error ? `Error: ${data.error}` : this._escapeHtml(data.content || '')}</div>
            </div>
        `;

        const header = respEl.querySelector('.individual-response-header');
        header.addEventListener('click', () => {
            respEl.classList.toggle('expanded');
        });

        responsesContainer.appendChild(respEl);
        this._totalCost += data.cost_usd || 0;
        this._scrollToBottom();
    },

    _showError(block, message) {
        const content = block.querySelector('.synthesis-content');
        if (content) {
            content.innerHTML = `<span style="color: var(--error);">⚠️ Error: ${this._escapeHtml(message)}</span>`;
        }
        const synthesisContainer = block.querySelector('.synthesis-container');
        if (synthesisContainer) {
            synthesisContainer.classList.remove('hidden');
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
        container.innerHTML = '';
        if (welcomeScreen) welcomeScreen.classList.add('hidden');
        container.classList.remove('hidden');

        try {
            const resp = await fetch(`/api/history/${conversationId}`);
            const data = await resp.json();

            for (const msg of data.messages || []) {
                if (msg.role === 'user') {
                    this._appendUserMessage(msg.content);
                } else if (msg.role === 'assistant') {
                    const block = this._createAssistantBlock();
                    const status = block.querySelector('.status-indicator');
                    if (status) status.remove();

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
                                </span>
                            </div>
                            <div class="individual-response-body">
                                <div class="individual-response-content">${this._escapeHtml(resp.content)}</div>
                            </div>
                        `;
                        responsesContainer.appendChild(respEl);
                    }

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
