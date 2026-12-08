import { expect, test } from 'vitest';

import { canvasVideoCharge } from '@/app/_features/creation-canvas/canvas-video-settings';
import type { NodeGenerationInput } from '@/app/_features/creation-canvas/upstream/canvas-node-generation';

const available = { available: true };
const rates = { '720P': 60, '1080P': 120 };
const videoInput: NodeGenerationInput = {
  nodeId: 'original', title: '原片', type: 'video',
  video: { id: 'original', name: '原片.mp4', type: 'video/mp4', url: 'original.mp4', durationMs: 3001 },
};

test('引用视频按照整秒向上取整，同一视频经过两条连线只计算一次费用', () => {
  const inputs: NodeGenerationInput[] = [videoInput, { nodeId: 'group', title: '素材组', type: 'group', children: [videoInput] }];
  expect(canvasVideoCharge(available, rates, { videoSourceMode: 'extend', referenceVideoNodeId: 'original', seconds: '6', vquality: '1080P' }, inputs))
    .toEqual({ label: '本次费用上限 ¥12.00', maxChargeCents: 1200 });
});

test('切换至文生视频或首尾帧时按照输出时长计费', () => {
  for (const mode of ['text', 'frames'] as const) {
    expect(canvasVideoCharge(available, rates, { videoSourceMode: mode, referenceVideoNodeId: 'original' }, [videoInput]).maxChargeCents).toBe(300);
  }
});

test('参考视频的时长或所选清晰度的费率未知时须等待金额确定', () => {
  expect(canvasVideoCharge(available, rates, { videoSourceMode: 'edit', referenceVideoNodeId: 'original' }, []).maxChargeCents).toBeUndefined();
  expect(canvasVideoCharge(available, rates, { vquality: '480P' }, []).maxChargeCents).toBeUndefined();
});
