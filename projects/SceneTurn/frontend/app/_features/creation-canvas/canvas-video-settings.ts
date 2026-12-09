import type { ModelProfile } from '@/app/_utils/providerApi';
import type { CanvasNodeMetadata } from './upstream/canvas';
import type { NodeGenerationInput } from './upstream/canvas-node-generation';

export type CanvasVideoSourceMode = NonNullable<CanvasNodeMetadata['videoSourceMode']>;
export type CanvasVideoCharge = { label: string; maxChargeCents?: number };
type VideoCapabilities = ModelProfile['capabilities'];

export function canvasVideoResolution(metadata?: CanvasNodeMetadata, capabilities?: VideoCapabilities) {
  const quality = metadata?.vquality || '720P';
  const supported = capabilities?.resolutions;
  if (!supported?.length || supported.includes(quality)) return quality;
  return supported.includes('720P') ? '720P' : supported[0];
}

export function followsSourceVideoDuration(profileId?: string, mode?: CanvasVideoSourceMode) {
  return profileId === 'happywan' && mode === 'edit';
}

export function canvasVideoReferenceImageLimit(profile: ModelProfile | undefined, mode: CanvasVideoSourceMode) {
  if (mode === 'extend' && profile?.id === 'happywan') return 0;
  return profile?.capabilities.maxReferenceImages ?? 0;
}

function selectedVideoMilliseconds(metadata: CanvasNodeMetadata | undefined, inputs: NodeGenerationInput[]) {
  if (!metadata?.referenceVideoNodeId) return undefined;
  return inputs.flatMap(input => input.type === 'group' ? input.children : [input])
    .find(input => input.type === 'video' && input.nodeId === metadata.referenceVideoNodeId)?.video?.durationMs;
}

export function canvasVideoDuration(profileId: string | undefined, metadata: CanvasNodeMetadata | undefined, inputs: NodeGenerationInput[], capabilities?: VideoCapabilities) {
  if (!followsSourceVideoDuration(profileId, metadata?.videoSourceMode)) {
    const saved = Number(metadata?.seconds || 5);
    const seconds = capabilities && (!Number.isSafeInteger(saved) || saved <= 0) ? 5 : saved;
    return Math.max(capabilities?.minDuration ?? -Infinity, Math.min(capabilities?.maxDuration ?? Infinity, seconds));
  }
  const durationMs = selectedVideoMilliseconds(metadata, inputs);
  return durationMs != null && Number.isFinite(durationMs) && durationMs > 0 ? Math.ceil(durationMs / 1000) : undefined;
}

export function canvasVideoCharge(profile: (Pick<ModelProfile, 'available' | 'unavailableReason'> & Partial<Pick<ModelProfile, 'id' | 'capabilities'>>) | undefined, rates: Record<string, unknown> | null | undefined,
  metadata: CanvasNodeMetadata | undefined, inputs: NodeGenerationInput[]): CanvasVideoCharge {
  if (!profile) return { label: '正在读取视频模型配置' };
  if (!profile.available) return { label: profile.unavailableReason || '请在模型设置中连接视频模型' };
  const rate = rates?.[canvasVideoResolution(metadata, profile.capabilities)];
  if (typeof rate !== 'number' || !Number.isSafeInteger(rate) || rate <= 0) return { label: '请在模型设置中核对视频价格' };
  const seconds = canvasVideoDuration(profile.id, metadata, inputs, profile.capabilities);
  if (seconds === undefined) return { label: '需要原视频的时长才能计算费用' };
  if (!Number.isSafeInteger(seconds) || seconds <= 0) return { label: '请选择视频时长' };
  if (seconds < (profile.capabilities?.minDuration ?? 0) || seconds > (profile.capabilities?.maxDuration ?? Infinity)) {
    return { label: '原视频时长超出当前模型支持的范围' };
  }
  const mode = metadata?.videoSourceMode ?? 'text';
  let billableSeconds = seconds;
  if (mode !== 'text' && mode !== 'frames' && metadata?.referenceVideoNodeId) {
    const durationMs = selectedVideoMilliseconds(metadata, inputs);
    if (durationMs == null || !Number.isFinite(durationMs) || durationMs <= 0) return { label: '需要参考视频的时长才能计算费用' };
    billableSeconds += Math.ceil(durationMs / 1000);
  }
  const maxChargeCents = billableSeconds * rate;
  return { label: `本次费用上限 ¥${(maxChargeCents / 100).toFixed(2)}`, maxChargeCents };
}

export const videoSourceLabels = {
  text: '文生视频',
  frames: '首尾帧',
  reference: '全能参考',
  edit: '视频编辑',
  extend: '视频续写',
} satisfies Record<CanvasVideoSourceMode, string>;

type CanvasVideoOption = { id: string; label: string; mode?: CanvasVideoSourceMode };

const videoOption = (mode: CanvasVideoSourceMode): CanvasVideoOption => ({ id: mode, label: videoSourceLabels[mode], mode });
const wanVideoOptions = (['text', 'reference', 'frames', 'extend'] as const).map(videoOption);
const seedanceFlashVideoOptions: CanvasVideoOption[] = [
  videoOption('text'), videoOption('reference'),
  { id: 'image-to-video', label: '图生视频', mode: 'frames' }, videoOption('frames'),
  { id: 'image-reference', label: '图片参考', mode: 'reference' }, videoOption('edit'), videoOption('extend'),
  { id: 'long-video', label: '超长视频 Beta' },
];

export function canvasVideoModeSupported(mode: CanvasVideoSourceMode, profile?: ModelProfile) {
  if (mode === 'text') return true;
  if (mode === 'frames') return Boolean(profile?.capabilities.firstFrame);
  return Boolean(profile?.capabilities.videoInputModes?.includes(mode));
}

export function canvasVideoModeOptions(profile: ModelProfile | undefined, imageCount: number, videoCount: number) {
  const options = profile?.id === 'wan-3-0' ? wanVideoOptions : profile?.id === 'seedance-2-5-flash' ? seedanceFlashVideoOptions : [
    videoOption('text'),
    ...(profile?.capabilities.firstFrame ? [{ ...videoOption('frames'), label: profile.capabilities.lastFrame ? '首尾帧' : '首帧' }] : []),
    ...(profile?.capabilities.videoInputModes ?? []).map(videoOption),
  ];
  return options.map((option) => {
    const { id, mode } = option;
    const supported = Boolean(mode && canvasVideoModeSupported(mode, profile) && (id !== 'image-reference' || profile?.capabilities.maxReferenceImages));
    const hasInput = mode === 'text' || (mode === 'frames' || id === 'image-reference' ? imageCount > 0
      : mode === 'reference' ? videoCount > 0 || Boolean(profile?.capabilities.maxReferenceImages && imageCount) : videoCount > 0);
    return { ...option, disabled: !supported || !hasInput, reason: !supported ? '当前模型连接未开放此方式' : !hasInput ? '请先添加该方式需要的参考素材' : undefined };
  });
}

export function canvasVideoReferenceImageIds(metadata: CanvasNodeMetadata | undefined, connectedImageNodeIds: string[]) {
  const connected = new Set(connectedImageNodeIds);
  if (metadata?.videoReferenceImageNodeIds === undefined) return [...connected];
  return [...new Set(metadata.videoReferenceImageNodeIds)].filter((id) => connected.has(id));
}

export function canvasVideoRatios(metadata?: CanvasNodeMetadata, profile?: ModelProfile) {
  if (metadata?.videoSourceMode === 'edit' || metadata?.videoSourceMode === 'extend'
    || (metadata?.videoSourceMode === 'frames' && profile?.capabilities.fixedFrameRatioMode === 'adaptive')) return ['adaptive'];
  return profile?.capabilities.ratios ?? ['16:9'];
}

export function canvasVideoRatio(metadata?: CanvasNodeMetadata, profile?: ModelProfile) {
  const ratios = canvasVideoRatios(metadata, profile);
  const ratio = metadata?.videoRatio ?? (profile?.id === 'wan-3-0' ? 'adaptive' : '16:9');
  return ratios.includes(ratio) ? ratio : ratios[0];
}
