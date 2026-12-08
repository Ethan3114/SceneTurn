import type { CanvasSnapshot } from '@/app/_utils/cloudApi';
import type { CanvasNodeData } from './upstream/canvas';
import { buildNodeGenerationInputs, imagePromptInputs } from './upstream/canvas-node-generation';

export const sameValue = (left: unknown, right: unknown) => JSON.stringify(left) === JSON.stringify(right);
const objectValue = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value);

function mergeValue(base: unknown, local: unknown, remote: unknown): unknown {
  if (sameValue(local, base)) return remote;
  if (sameValue(remote, base) || sameValue(local, remote)) return local;
  if (!objectValue(local) || !objectValue(remote)) return local;
  const previous = objectValue(base) ? base : {};
  return Object.fromEntries([...new Set([...Object.keys(local), ...Object.keys(remote)])].flatMap((key) => {
    const value = mergeValue(previous[key], local[key], remote[key]);
    return value === undefined ? [] : [[key, value]];
  }));
}

function mergeItems<T extends { id: string }>(base: T[], local: T[], remote: T[]): T[] {
  if (sameValue(local, base)) return remote;
  const previous = new Map(base.map((item) => [item.id, item]));
  const incoming = new Map(remote.map((item) => [item.id, item]));
  const currentIds = new Set(local.map((item) => item.id));
  return [
    ...local.flatMap((item) => {
      const next = incoming.get(item.id), before = previous.get(item.id);
      if (!next && before && sameValue(item, before)) return [];
      return [mergeValue(before, item, next) as T];
    }),
    ...remote.filter((item) => !currentIds.has(item.id) && !previous.has(item.id)),
  ];
}

function overlaps(base: unknown, local: unknown, remote: unknown): boolean {
  if (sameValue(local, base) || sameValue(remote, base) || sameValue(local, remote)) return false;
  if (!objectValue(local) || !objectValue(remote) || (base !== undefined && !objectValue(base))) return true;
  return [...new Set([...Object.keys(local), ...Object.keys(remote), ...Object.keys(base ?? {})])]
    .some((key) => overlaps(base?.[key], local[key], remote[key]));
}

function byId<T extends { id: string }>(items: T[]) {
  return Object.fromEntries(items.map((item) => [item.id, item]));
}

export function canMergeCanvasEdits(base: CanvasSnapshot, local: CanvasSnapshot, remote: CanvasSnapshot) {
  if (base.sceneId !== local.sceneId || local.sceneId !== remote.sceneId) return false;
  if (overlaps(byId(base.nodes), byId(local.nodes), byId(remote.nodes))
    || overlaps(byId(base.connections), byId(local.connections), byId(remote.connections))) return false;

  const merged = mergeCanvasSnapshots(base, local, remote);
  const originalConnections = byId(base.connections);
  const keptConnections = new Set(merged.connections.map((edge) => edge.id));
  return [local, remote].every((canvas) => canvas.connections.every((edge) =>
    keptConnections.has(edge.id) || sameValue(edge, originalConnections[edge.id])));
}

export function mergeCanvasSnapshots(base: CanvasSnapshot, local: CanvasSnapshot, remote: CanvasSnapshot): CanvasSnapshot {
  if (base.sceneId !== local.sceneId || local.sceneId !== remote.sceneId) throw new Error('无法合并不同场景的画布。');
  const baseById = byId(base.nodes), localById = byId(local.nodes), remoteById = byId(remote.nodes);
  const nodes = mergeItems(base.nodes, local.nodes, remote.nodes).map(node => {
    const before = baseById[node.id], edited = localById[node.id], incoming = remoteById[node.id];
    if (!before || !edited || !incoming?.metadata || incoming.metadata.composerContent === before.metadata?.composerContent) return node;
    if (incoming.metadata.videoPromptAppliedContext) {
      if (sameValue(videoRewriteInputs(base, before), videoRewriteInputs(local, edited))) return node;
      return { ...node, metadata: { ...node.metadata, composerContent: edited.metadata?.composerContent,
        videoPromptAppliedContext: edited.metadata?.videoPromptAppliedContext } };
    }
    if (!incoming.metadata.imagePromptAppliedContext) return node;
    if (sameValue(imageRewriteInputs(base, before), imageRewriteInputs(local, edited))) return node;
    return { ...node, metadata: { ...node.metadata, composerContent: edited.metadata?.composerContent,
      imagePromptReferences: edited.metadata?.imagePromptReferences, imagePromptAppliedContext: edited.metadata?.imagePromptAppliedContext } };
  });
  const nodeIds = new Set(nodes.map((node) => node.id));
  return {
    sceneId: remote.sceneId,
    nodes,
    connections: mergeItems(base.connections, local.connections, remote.connections).filter((edge) => nodeIds.has(edge.fromNodeId) && nodeIds.has(edge.toNodeId)),
    viewport: mergeValue(base.viewport, local.viewport, remote.viewport) as CanvasSnapshot['viewport'],
  };
}

function videoRewriteInputs(canvas: CanvasSnapshot, node: CanvasNodeData) {
  const metadata = node.metadata;
  return {
    prompt: metadata?.composerContent ?? metadata?.prompt, guidance: metadata?.filmGuidance,
    settings: [metadata?.dramaTask, metadata?.videoSourceMode, metadata?.seconds, metadata?.vquality, metadata?.videoRatio],
    references: [metadata?.firstFrameNodeId, metadata?.lastFrameNodeId, metadata?.referenceVideoNodeId, metadata?.videoReferenceImageNodeIds],
    inputs: buildNodeGenerationInputs(node.id, canvas.nodes, canvas.connections),
  };
}

function imageRewriteInputs(canvas: CanvasSnapshot, node: CanvasNodeData) {
  const metadata = node.metadata;
  return {
    prompt: metadata?.composerContent ?? metadata?.prompt, guidance: metadata?.filmGuidance, task: metadata?.dramaTask, purpose: metadata?.composerTask,
    size: [metadata?.imageWidth, metadata?.imageHeight],
    links: canvas.connections.filter(edge => edge.toNodeId === node.id).map(edge => edge.fromNodeId),
    resources: imagePromptInputs(node, buildNodeGenerationInputs(node.id, canvas.nodes, canvas.connections)),
  };
}
