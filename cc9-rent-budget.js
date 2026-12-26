(() => {
    const section = document.getElementById('cc9');
    if (!section) return;

    const bedrooms = section.querySelector('#cc9-bedrooms');
    const budget = section.querySelector('#cc9-budget');
    const budgetValue = section.querySelector('#cc9-budget-value');
    const region = section.querySelector('#cc9-region');
    const status = section.querySelector('#cc9-status');
    const pounds = new Intl.NumberFormat('en-GB', {
        style: 'currency',
        currency: 'GBP',
        maximumFractionDigits: 0
    });

    async function readJSON(filename) {
        const response = await fetch(filename);
        if (!response.ok) throw new Error(`Failed to load ${filename} (${response.status})`);
        return response.json();
    }

    async function embed(id, spec, values) {
        const figure = section.querySelector(id);
        const {view} = await vegaEmbed(figure, {...spec, data: {values}}, {
            renderer: 'svg',
            actions: false
        });
        let width = Math.floor(figure.clientWidth);
        if (width > 0) await view.width(width).runAsync();

        new ResizeObserver(() => {
            const nextWidth = Math.floor(figure.clientWidth);
            if (nextWidth <= 0 || nextWidth === width) return;
            width = nextWidth;
            view.width(width).runAsync();
        }).observe(figure);

        return view;
    }

    async function start() {
        const [rents, regionsSpec, historySpec] = await Promise.all([
            readJSON('cc9-budget-data.json'),
            readJSON('cc9-budget-regions.json'),
            readJSON('cc9-budget-history.json')
        ]);
        const views = await Promise.all([
            embed('#chart15', regionsSpec, rents),
            embed('#chart16', historySpec, rents)
        ]);

        function refresh() {
            const selectedBudget = Number(budget.value);
            const formattedBudget = pounds.format(selectedBudget);
            budgetValue.value = formattedBudget;
            budget.setAttribute('aria-valuetext', formattedBudget);
            for (const view of views) {
                view.signal('budget', selectedBudget)
                    .signal('bedrooms', Number(bedrooms.value))
                    .signal('region', region.value)
                    .runAsync();
            }
        }

        bedrooms.addEventListener('change', refresh);
        budget.addEventListener('input', refresh);
        region.addEventListener('change', refresh);

        views[0].addEventListener('click', (_event, item) => {
            const selectedRegion = item?.datum?.region;
            if (!Array.from(region.options).some(option => option.value === selectedRegion)) return;
            region.value = selectedRegion;
            refresh();
        });
        refresh();
    }

    start().catch(error => {
        status.hidden = false;
        status.textContent = 'The rent charts could not be loaded.';
        console.error(error);
    });
})();
