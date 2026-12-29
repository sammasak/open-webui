import { readable } from 'svelte/store';

import type { CanvasNode } from '$lib/apis/canvases';

const PANELS: Record<string, RegExp> = {
	'planning-panel/1': /^planning-panel\/1 (trip|day:\d{4}-\d{2}-\d{2})$/
};

export type Panel = { kind: string; scope: string; src: string };

export const planningAvailable = readable(false, (set) => {
	fetch('/planning/build.json', { cache: 'no-store' })
		.then((response) => (response.ok ? response.json() : null))
		.then((build) => set(build?.protocol === 1 && typeof build?.build === 'string'))
		.catch(() => set(false));
});

export const panelFor = (node: CanvasNode): Panel | null => {
	if (node.type !== 'ref' || node.ref?.type !== 'note' || !node.ref?.id || !node.label) return null;
	for (const [kind, pattern] of Object.entries(PANELS)) {
		const match = pattern.exec(node.label);
		if (match) {
			const query = new URLSearchParams({ plan: node.ref.id, scope: match[1] });
			return { kind, scope: match[1], src: `/planning/panel.html?${query}` };
		}
	}
	return null;
};
