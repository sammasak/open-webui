<script lang="ts">
	import { getContext } from 'svelte';
	import { NodeResizer, type NodeProps } from '@xyflow/svelte';

	import type { CanvasNode } from '$lib/apis/canvases';
	import type { CanvasContext } from './elements';
	import CanvasShapeNode from './CanvasShapeNode.svelte';
	import { panelFor, planningAvailable } from './panels';

	type $$Props = NodeProps;
	export let id: $$Props['id'];
	export let data: $$Props['data'];
	export let selected: $$Props['selected'] = false;

	const canvas = getContext<CanvasContext>('canvas');

	let held = false;

	$: node = data.node as CanvasNode;
	$: panel = $planningAvailable ? panelFor(node) : null;
</script>

<svelte:window on:pointerup={() => (held = false)} on:pointercancel={() => (held = false)} />

{#if panel}
	<NodeResizer
		isVisible={selected && canvas.canEdit}
		minWidth={200}
		minHeight={140}
		onResizeStart={() => (held = true)}
		onResizeEnd={(_, params) => {
			held = false;
			canvas.updateNode(id, {
				x: Math.round(params.x),
				y: Math.round(params.y),
				width: Math.round(params.width),
				height: Math.round(params.height)
			});
		}}
	/>
	<div
		class="flex flex-col overflow-hidden rounded-lg border border-base-300 bg-base-0 dark:border-base-700 dark:bg-base-950"
		style="width: {node.width ?? 360}px; height: {node.height ?? 280}px;"
		data-planning-panel={panel.kind}
	>
		<div
			class="h-5 shrink-0 cursor-move bg-base-100 dark:bg-base-900"
			data-planning-drag
			on:pointerdown={() => (held = true)}
			aria-hidden="true"
		></div>
		<iframe
			class="nodrag nowheel h-full w-full border-0"
			class:pointer-events-none={held}
			title="Plan"
			src={panel.src}
			sandbox="allow-scripts allow-same-origin"
		></iframe>
	</div>
{:else}
	<CanvasShapeNode {id} {data} {selected} />
{/if}
