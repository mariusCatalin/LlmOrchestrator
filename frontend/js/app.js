/**
 * Main application controller.
 */
const App = {
    _currentView: 'chat', // 'chat' | 'settings'
    _viewportHandler: null,

    /**
     * Initialize the application.
     */
    async init() {
        // Load providers and orchestrator models
        await Promise.all([
            Providers.load(),
            Providers.loadOrchestratorModels(),
        ]);

        // Render UI components
        Providers.renderOrchestratorSelect();
        Providers.renderToggles();

        // Load conversation history
        await this.loadConversations();

        this._setupViewportHeight();

        // Bind event listeners
        this._bindEvents();
    },

    /**
     * Bind all UI event listeners.
     */
    _bindEvents() {
        // Send button
        const sendBtn = document.getElementById('btn-send');
        sendBtn.addEventListener('click', () => this._sendMessage());

        // Enter to send (Shift+Enter for newline)
        const input = document.getElementById('message-input');
        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                this._sendMessage();
            }
        });

        // Auto-resize textarea
        input.addEventListener('input', () => {
            input.style.height = 'auto';
            input.style.height = Math.min(input.scrollHeight, 160) + 'px';
            Chat.scrollToBottom();
        });

        input.addEventListener('focus', () => {
            this._queueInputVisibilityUpdate();
        });

        // New chat button
        document.getElementById('btn-new-chat').addEventListener('click', () => {
            Chat.newConversation();
            this._clearActiveConversation();
            this.closeSidebarOnMobile();
        });

        // Settings button
        document.getElementById('btn-settings').addEventListener('click', () => {
            this._toggleView();
            this.closeSidebarOnMobile();
        });

        // Sidebar toggle (mobile)
        document.getElementById('btn-sidebar-toggle').addEventListener('click', () => {
            const sidebar = document.getElementById('sidebar');
            sidebar.classList.toggle('open');
        });

        window.addEventListener('resize', () => this._syncViewportHeight());
        window.addEventListener('orientationchange', () => this._queueInputVisibilityUpdate());

        if (window.visualViewport) {
            window.visualViewport.addEventListener('resize', this._viewportHandler);
            window.visualViewport.addEventListener('scroll', this._viewportHandler);
        }
    },

    /**
     * Send the current message.
     */
    _sendMessage() {
        const input = document.getElementById('message-input');
        const question = input.value.trim();
        if (!question) return;

        input.value = '';
        input.style.height = 'auto';

        // Switch to chat view if in settings
        if (this._currentView === 'settings') {
            this._showView('chat');
        }

        Chat.send(question);
        this.closeSidebarOnMobile();
    },

    /**
     * Toggle between chat and settings views.
     */
    _toggleView() {
        if (this._currentView === 'chat') {
            this._showView('settings');
            Providers.renderSettings();
        } else {
            this._showView('chat');
        }
    },

    /**
     * Show a specific view.
     * @param {'chat'|'settings'} view
     */
    _showView(view) {
        const chatView = document.getElementById('chat-view');
        const settingsView = document.getElementById('settings-view');
        const inputBar = document.getElementById('input-bar');

        if (view === 'chat') {
            chatView.classList.remove('hidden');
            settingsView.classList.add('hidden');
            inputBar.classList.remove('hidden');
            Chat.scrollToBottom();
        } else {
            chatView.classList.add('hidden');
            settingsView.classList.remove('hidden');
            inputBar.classList.add('hidden');
        }

        this._currentView = view;
    },

    /**
     * Load conversation history into the sidebar.
     */
    async loadConversations() {
        const list = document.getElementById('conversation-list');
        try {
            const resp = await fetch('/api/history');
            const data = await resp.json();
            list.innerHTML = '';

            for (const conv of data.conversations || []) {
                const item = document.createElement('div');
                item.className = 'conversation-item';
                item.dataset.id = conv.id;

                if (conv.id === Chat._currentConversationId) {
                    item.classList.add('active');
                }

                item.innerHTML = `
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="flex-shrink:0"><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/></svg>
                    <span class="conv-title">${this._escapeHtml(conv.title)}</span>
                    <span class="conv-delete" data-id="${conv.id}" title="Delete">✕</span>
                `;

                item.addEventListener('click', (e) => {
                    if (e.target.classList.contains('conv-delete')) {
                        e.stopPropagation();
                        this._deleteConversation(e.target.dataset.id);
                        return;
                    }
                    this._setActiveConversation(conv.id);
                    Chat.loadConversation(conv.id);
                    this.closeSidebarOnMobile();
                });

                list.appendChild(item);
            }
        } catch (e) {
            console.error('Failed to load conversations:', e);
        }
    },

    /**
     * Set the active conversation in the sidebar.
     * @param {string} id - Conversation ID
     */
    _setActiveConversation(id) {
        document.querySelectorAll('.conversation-item').forEach(el => {
            el.classList.toggle('active', el.dataset.id === id);
        });
    },

    _clearActiveConversation() {
        document.querySelectorAll('.conversation-item').forEach(el => {
            el.classList.remove('active');
        });
    },

    closeSidebarOnMobile() {
        if (!window.matchMedia('(max-width: 768px)').matches) return;

        const sidebar = document.getElementById('sidebar');
        if (sidebar) sidebar.classList.remove('open');
    },

    /**
     * Delete a conversation.
     * @param {string} id
     */
    async _deleteConversation(id) {
        try {
            await fetch(`/api/history/${id}`, { method: 'DELETE' });
            if (Chat._currentConversationId === id) {
                Chat.newConversation();
            }
            await this.loadConversations();
        } catch (e) {
            console.error('Failed to delete conversation:', e);
        }
    },

    _escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    },

    _setupViewportHeight() {
        this._viewportHandler = () => {
            this._syncViewportHeight();
            this._queueInputVisibilityUpdate();
        };
        this._syncViewportHeight();
    },

    _syncViewportHeight() {
        const viewportHeight = window.visualViewport
            ? window.visualViewport.height
            : window.innerHeight;
        document.documentElement.style.setProperty('--app-height', `${viewportHeight}px`);
    },

    _queueInputVisibilityUpdate() {
        window.setTimeout(() => {
            const inputBar = document.getElementById('input-bar');
            if (inputBar && typeof inputBar.scrollIntoView === 'function') {
                inputBar.scrollIntoView({ block: 'end', inline: 'nearest' });
            }
            Chat.scrollToBottom('smooth');
        }, 120);
    }
};

// --- Boot ---
document.addEventListener('DOMContentLoaded', () => {
    App.init();
});
