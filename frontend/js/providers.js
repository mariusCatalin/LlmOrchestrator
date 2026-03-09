/**
 * Provider configuration and management.
 */
const Providers = {
    _providers: [],
    _orchestratorModels: [],
    _selectedOrchestrator: '',
    _perQuestionToggles: {},  // provider_name → boolean

    /**
     * Fetch provider list from API.
     */
    async load() {
        try {
            const resp = await fetch('/api/providers');
            const data = await resp.json();
            this._providers = data.providers || [];
        } catch (e) {
            console.error('Failed to load providers:', e);
            this._providers = [];
        }
    },

    /**
     * Fetch orchestrator models from API.
     */
    async loadOrchestratorModels() {
        try {
            const resp = await fetch('/api/orchestrator/models');
            const data = await resp.json();
            this._orchestratorModels = data.models || [];
            this._selectedOrchestrator = data.default || '';
        } catch (e) {
            console.error('Failed to load orchestrator models:', e);
        }
    },

    /**
     * Populate the orchestrator dropdown select.
     */
    renderOrchestratorSelect() {
        const select = document.getElementById('orchestrator-select');
        if (!select) return;

        select.innerHTML = '';
        for (const model of this._orchestratorModels) {
            const opt = document.createElement('option');
            opt.value = model.name;
            opt.textContent = `${model.name} (${model.model})`;
            if (model.name === this._selectedOrchestrator) {
                opt.selected = true;
            }
            select.appendChild(opt);
        }

        select.addEventListener('change', () => {
            this._selectedOrchestrator = select.value;
        });
    },

    /**
     * Render per-question provider toggles in the input bar.
     */
    renderToggles() {
        const container = document.getElementById('provider-toggles');
        if (!container) return;

        container.innerHTML = '';
        for (const provider of this._providers) {
            // Initialize toggle state (default to the provider's enabled status)
            if (this._perQuestionToggles[provider.name] === undefined) {
                this._perQuestionToggles[provider.name] = provider.enabled;
            }

            const chip = document.createElement('div');
            chip.className = `provider-toggle-chip${this._perQuestionToggles[provider.name] ? ' active' : ''}`;
            chip.dataset.provider = provider.name;
            chip.innerHTML = `
                <span class="chip-check">${this._perQuestionToggles[provider.name] ? '✓' : '○'}</span>
                <span>${provider.name}</span>
            `;
            chip.addEventListener('click', () => {
                this._perQuestionToggles[provider.name] = !this._perQuestionToggles[provider.name];
                this.renderToggles();
            });
            container.appendChild(chip);
        }
    },

    /**
     * Render the settings page provider cards.
     */
    renderSettings() {
        const container = document.getElementById('provider-cards');
        if (!container) return;

        container.innerHTML = '';
        for (const provider of this._providers) {
            const card = document.createElement('div');
            card.className = 'provider-card';
            card.innerHTML = `
                <div class="provider-card-header">
                    <span class="provider-card-name">${provider.name}</span>
                    <label class="toggle">
                        <input type="checkbox" ${provider.enabled ? 'checked' : ''} data-provider="${provider.name}">
                        <span class="toggle-slider"></span>
                    </label>
                </div>
                <div class="provider-card-model">${provider.model}</div>
                <div class="provider-card-status">
                    <span class="status-dot ${provider.auth_valid ? 'online' : 'offline'}"></span>
                    <span>${provider.auth_valid ? 'Authenticated' : 'Not configured'}</span>
                </div>
            `;

            const toggle = card.querySelector('input[type="checkbox"]');
            toggle.addEventListener('change', async () => {
                try {
                    await fetch(`/api/providers/${provider.name}`, {
                        method: 'PATCH',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ enabled: toggle.checked }),
                    });
                    provider.enabled = toggle.checked;
                    this._perQuestionToggles[provider.name] = toggle.checked;
                    this.renderToggles();
                } catch (e) {
                    console.error('Failed to update provider:', e);
                }
            });

            container.appendChild(card);
        }
    },

    /**
     * Get list of currently enabled provider names for the query.
     * @returns {string[]}
     */
    getEnabledForQuery() {
        return Object.entries(this._perQuestionToggles)
            .filter(([_, enabled]) => enabled)
            .map(([name]) => name);
    },

    /**
     * Get selected orchestrator model name.
     * @returns {string}
     */
    getSelectedOrchestrator() {
        return this._selectedOrchestrator;
    }
};
