/**
 * Cost estimation display utilities.
 */
const Cost = {
    /**
     * Format a USD cost for display.
     * @param {number} cost - Cost in USD
     * @returns {string} Formatted cost string
     */
    format(cost) {
        if (cost < 0.0001) return '$0.0000';
        if (cost < 0.01) return `$${cost.toFixed(4)}`;
        return `$${cost.toFixed(4)}`;
    },

    /**
     * Update the cost badge in the top bar.
     * @param {number} cost - Total cost in USD
     */
    updateBadge(cost) {
        const badge = document.getElementById('cost-badge');
        if (!badge) return;
        badge.textContent = `💰 ${this.format(cost)}`;
        badge.classList.add('updated');
        setTimeout(() => badge.classList.remove('updated'), 2000);
    },

    /**
     * Create a cost breakdown tooltip HTML.
     * @param {Object} estimate - Cost estimate from the API
     * @returns {string} HTML string
     */
    createBreakdownHTML(estimate) {
        if (!estimate || !estimate.breakdown) return '';

        let html = '<div class="cost-breakdown">';
        for (const [name, data] of Object.entries(estimate.breakdown)) {
            if (name.startsWith('_')) {
                html += `<div class="cost-row orchestrator-cost">
                    <span>🧠 ${data.model || name}</span>
                    <span>${this.format(data.cost_usd)}</span>
                </div>`;
            } else {
                html += `<div class="cost-row">
                    <span>${name}</span>
                    <span>${this.format(data.cost_usd)}</span>
                </div>`;
            }
        }
        html += `<div class="cost-row total">
            <span><strong>Total</strong></span>
            <span><strong>${this.format(estimate.total_usd)}</strong></span>
        </div>`;
        html += '</div>';
        return html;
    },

    /**
     * Reset the cost badge.
     */
    reset() {
        const badge = document.getElementById('cost-badge');
        if (badge) badge.textContent = '💰 $0.0000';
    }
};
