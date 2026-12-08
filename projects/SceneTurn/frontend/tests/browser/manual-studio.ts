import { expect, type Page } from '@playwright/test';
import type { GenerationView, ProjectEnvelope, VideoPromptInputs } from '../../app/_utils/cloudApi';

export async function createProjectFromList(page: Page, title: string) {
  await page.getByTestId('project-new').click();
  const dialog = page.getByRole('dialog', { name: '新建项目' });
  await dialog.getByTestId('project-title').fill(title);
  await dialog.getByTestId('project-create').click();
}

export async function enterManualStudio(page: Page) {
  await expect(page).toHaveURL(/\/editor\?id=/);
  const id = new URL(page.url()).searchParams.get('id');
  if (!id) throw new Error('真实项目没有项目标识');
  await page.goto(`/zh-CN/studio?id=${id}`);
  await expect(page.getByTestId('canvas-add-node')).toBeEnabled();
}

export async function addCanvasNode(page: Page, kind: 'text' | 'script' | 'image' | 'video' | 'smart-edit' | 'audio') {
  const nodes = page.getByTestId('canvas-node');
  const before = await nodes.count();
  await page.getByTestId('canvas-add-node').click();
  if (kind === 'script') await page.getByTestId('canvas-create-script-menu').click();
  await page.getByTestId(`canvas-create-${kind}`).click();
  await expect(nodes).toHaveCount(before + 1);
  return nodes.last();
}

export async function createHistoricalQuote(page: Page, projectId: string, sourceId: string, withOutput = true) {
  const projectResponse = await page.request.get(`/api/v1/projects/${projectId}`);
  expect(projectResponse.ok()).toBe(true);
  const project = await projectResponse.json() as ProjectEnvelope;
  const canvas = project.canvases.find(item => item.nodes.some(node => node.id === sourceId));
  const source = canvas?.nodes.find(node => node.id === sourceId);
  if (!canvas || !source?.metadata) throw new Error('请先保存视频节点再创建历史报价。');
  // 早期画布用 generationMode 标记视频配置，报价独立保存。
  delete source.metadata.dramaTask;
  const outputId = withOutput ? crypto.randomUUID() : undefined;
  if (outputId) {
    source.metadata.outputNodeId = outputId;
    canvas.nodes.push({ id: outputId, type: 'video', title: '视频结果', position: source.position, width: 350, height: 200,
      metadata: { inlineResultOf: source.id, pendingResult: true } });
    canvas.connections.push({ id: crypto.randomUUID(), fromNodeId: source.id, toNodeId: outputId });
  }
  const stored = await page.request.put(`/api/v1/projects/${projectId}/canvases/${canvas.sceneId}`, {
    data: { expectedRevision: project.revision, operationId: crypto.randomUUID(), nodes: canvas.nodes, connections: canvas.connections, viewport: canvas.viewport },
  });
  expect(stored.ok(), stored.ok() ? undefined : await stored.text()).toBe(true);
  const { revision } = await stored.json() as { revision: number };
  const metadata = source.metadata;
  const mode = metadata.videoSourceMode || 'text';
  const media: VideoPromptInputs = mode === 'frames' ? { firstFrameNodeId: metadata.firstFrameNodeId, lastFrameNodeId: metadata.lastFrameNodeId }
    : mode === 'text' ? { videoInputMode: mode } : { videoInputMode: mode, referenceVideoNodeId: metadata.referenceVideoNodeId, referenceImageNodeIds: metadata.videoReferenceImageNodeIds };
  const quote = await page.request.post(`/api/v1/projects/${projectId}/generations/quote`, { data: {
    sceneId: canvas.sceneId, sourceNodeId: source.id, outputNodeId: outputId,
    prompt: metadata.composerContent ?? metadata.prompt ?? '', duration: Number(metadata.seconds || 5), resolution: metadata.vquality || '720P',
    ratio: metadata.videoRatio, ...media, operationId: crypto.randomUUID(),
  } });
  expect(quote.status(), quote.ok() ? undefined : await quote.text()).toBe(201);
  const { generation } = await quote.json() as { generation: GenerationView };
  expect(generation.projectRevision).toBe(revision);
  expect(generation.status).toBe('awaiting_confirmation');
  expect(generation.reservedCents).toBe(0);
  await page.reload();
  await page.locator(`[data-testid="canvas-node"][data-node-id="${source.id}"]`).getByTestId('canvas-node-header').click();
  return generation;
}

export async function restoreLegacyCanvasAssistant(page: Page) {
  const url = new URL(page.url());
  const projectId = url.searchParams.get('id');
  if (!projectId) throw new Error('真实项目没有项目标识');
  const response = await page.request.get(`/api/v1/projects/${projectId}`);
  expect(response.ok()).toBe(true);
  const envelope = await response.json();
  const sceneId = url.searchParams.get('sceneId') ?? envelope.project.graphData.nodes.find((node: { type: string }) => node.type === 'scene')?.id;
  if (!sceneId) throw new Error('真实项目没有剧情场景');
  const current = await page.request.get(`/api/v1/projects/${projectId}/canvases/${sceneId}`);
  expect(current.ok()).toBe(true);
  const { canvas, revision } = await current.json();
  const id = crypto.randomUUID();
  const node = { id, type: 'agent', title: '素材创作助手', position: { x: 490, y: 85 }, width: 460, height: 720, metadata: { agentWorkspace: 'scene', agentRole: 'writer', agentGoal: '', agentExecutor: 'platform', agentTargetIds: [] } };
  const saved = await page.request.put(`/api/v1/projects/${projectId}/canvases/${sceneId}`, { data: {
    nodes: [...canvas.nodes, node], connections: canvas.connections, viewport: canvas.viewport,
    expectedRevision: revision, operationId: crypto.randomUUID(),
  } });
  expect(saved.ok(), saved.ok() ? undefined : await saved.text()).toBe(true);
  await page.reload();
  await expect(page.locator(`[data-agent-node][data-node-id="${id}"]`)).toBeVisible();
}
