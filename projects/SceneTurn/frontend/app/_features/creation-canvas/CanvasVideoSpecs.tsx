import { useId, type CSSProperties } from 'react';

import * as Popover from '@radix-ui/react-popover';
import { ChevronDown, Check, SlidersHorizontal, Volume2, VolumeX } from 'lucide-react';

import { canvasVideoDuration, canvasVideoRatio, canvasVideoRatios, canvasVideoResolution, followsSourceVideoDuration } from './canvas-video-settings';
import type { CanvasNodeMetadata } from './upstream/canvas';
import type { NodeGenerationInput } from './upstream/canvas-node-generation';
import type { ModelProfile } from '@/app/_utils/providerApi';
import './canvas-video-specs.css';

const ratioOptions = [
  { id: 'adaptive', label: '自动', shape: 'auto' },
  { id: '16:9', label: '16:9', shape: 'wide' },
  { id: '9:16', label: '9:16', shape: 'tall' },
  { id: '4:3', label: '4:3', shape: 'standard' },
  { id: '1:1', label: '1:1', shape: 'square' },
  { id: '3:4', label: '3:4', shape: 'portrait' },
  { id: '21:9', label: '21:9', shape: 'cinema' },
] as const;

const resolutions = ['480P', '720P', '1080P', '4K'];

export function CanvasVideoSpecs({ metadata, profile, inputs, open, onOpenChange, update }: {
  metadata?: CanvasNodeMetadata;
  profile?: ModelProfile;
  inputs: NodeGenerationInput[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  update: (patch: Partial<CanvasNodeMetadata>) => void;
}) {
  const durationId = useId();
  const capabilities = profile?.capabilities;
  const supportedRatios = canvasVideoRatios(metadata, profile);
  const ratio = canvasVideoRatio(metadata, profile);
  const resolution = canvasVideoResolution(metadata, capabilities);
  const supportedResolutions = capabilities?.resolutions ?? [];
  const min = capabilities?.minDuration;
  const max = capabilities?.maxDuration;
  const sourceDuration = followsSourceVideoDuration(profile?.id, metadata?.videoSourceMode);
  const seconds = canvasVideoDuration(profile?.id, metadata, inputs, capabilities);
  const duration = seconds === undefined ? '跟随原视频' : `${seconds} 秒`;
  const hasAudio = capabilities?.audio === true;
  const audioOn = hasAudio && metadata?.generateAudio !== 'false';
  const ratioLabel = ratioOptions.find(option => option.id === ratio)?.label ?? ratio;
  const canSetDuration = !sourceDuration && min !== undefined && max !== undefined && seconds !== undefined && max > min;
  const durationFill = canSetDuration ? (seconds - min) / (max - min) * 100 : 0;

  return <div className="canvas-config-control canvas-video-specs-control">
    <Popover.Root open={open} onOpenChange={onOpenChange}>
      <Popover.Trigger asChild>
        <button type="button" className="canvas-config-menu-trigger canvas-video-specs-trigger" aria-label="生成规格"
          data-testid="generation-specifications-trigger" title={`${ratioLabel} · ${resolution} · ${duration}`}>
          <SlidersHorizontal size={14} aria-hidden="true" />
          <span>{ratioLabel} · {resolution} · {duration}</span>
          <ChevronDown size={12} aria-hidden="true" />
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content aria-label="视频生成规格" className="canvas-video-specs" side="top" align="start" sideOffset={8} collisionPadding={12}
          data-video-specifications data-canvas-no-zoom onPointerDown={event => event.stopPropagation()}
          onClick={event => event.stopPropagation()} onWheel={event => event.stopPropagation()}>
          <header className="canvas-video-specs-header"><span><SlidersHorizontal size={15} aria-hidden="true" />视频规格</span><span>{profile?.label ?? '正在读取模型'}</span></header>
          <fieldset>
            <legend>画面比例</legend>
            <div className="canvas-video-ratios">
              {ratioOptions.map(option => <button key={option.id} type="button" aria-label={`视频比例 ${option.label}`} aria-pressed={ratio === option.id}
                disabled={!supportedRatios.includes(option.id)} title={supportedRatios.includes(option.id) ? undefined : '当前模型或输入方式不支持此比例'}
                onClick={() => update({ videoRatio: option.id })}>
                <i data-shape={option.shape} aria-hidden="true" />{option.label}
              </button>)}
            </div>
          </fieldset>
          <div className="canvas-video-specs-detail">
            <fieldset>
              <legend>清晰度</legend>
              <div className="canvas-video-pairs">
                {[...new Set([...resolutions, ...supportedResolutions])].map(value => <button key={value} type="button" aria-label={`清晰度 ${value}`}
                  aria-pressed={resolution === value} disabled={!supportedResolutions.includes(value)}
                  title={supportedResolutions.includes(value) ? undefined : '当前模型不支持此清晰度'} onClick={() => update({ vquality: value })}>{value}</button>)}
              </div>
            </fieldset>
            <div className="canvas-video-timing">
              <div className="canvas-video-timing-heading"><label htmlFor={canSetDuration ? durationId : undefined}>视频时长</label><strong>{duration}</strong></div>
              {canSetDuration ? <>
                <input id={durationId} type="range" min={min} max={max} step={1} value={seconds} aria-valuetext={duration}
                  style={{ '--duration-fill': `${durationFill}%` } as CSSProperties} onChange={event => update({ seconds: event.target.value })} />
                <div className="canvas-video-timing-limits"><span>{min} 秒</span><span>{max} 秒</span></div>
              </> : sourceDuration ? <p>沿用所选原视频的时长</p> : null}
            </div>
          </div>
          <div className="canvas-video-specs-output">
            <fieldset>
              <legend>生成音频</legend>
              {hasAudio ? <div className="canvas-video-pairs">
                <button type="button" aria-label="生成音频 开启" aria-pressed={audioOn} onClick={() => update({ generateAudio: 'true' })}><Volume2 size={14} aria-hidden="true" />开启</button>
                <button type="button" aria-label="生成音频 关闭" aria-pressed={!audioOn} onClick={() => update({ generateAudio: 'false' })}><VolumeX size={14} aria-hidden="true" />关闭</button>
              </div> : <p>{profile ? '当前模型仅生成画面' : '选择模型后显示音频设置'}</p>}
            </fieldset>
            <div className="canvas-video-quantity"><span>生成数量</span><strong><Check size={14} aria-hidden="true" />1 个</strong></div>
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  </div>;
}
