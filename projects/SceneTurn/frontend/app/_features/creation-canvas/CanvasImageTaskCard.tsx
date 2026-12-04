import type { CanvasImageJob } from '@/app/_utils/canvasImageApi';
import { assetContentUrl } from '@/app/_utils/cloudApi';

export const canvasImageStatus: Record<CanvasImageJob['status'], string> = {
  awaiting_confirmation: '等待确认',
  queued: '排队中',
  claimed: '准备生成',
  submitting: '正在生成',
  response_saved: '正在保存图片',
  waiting_connection: '等待个人 Codex 连接',
  submission_unknown: '提交结果待核实',
  ready: '图片已保存',
  failed: '生成失败',
  cancelled: '已取消',
};

export function CanvasImageTaskCard({ task, name, busy, canConfirm, onConfirm, onFocus }: {
  task: CanvasImageJob;
  name: string;
  busy: boolean;
  canConfirm: boolean;
  onConfirm: (task: CanvasImageJob) => void;
  onFocus: (nodeId: string) => void;
}) {
  return <article className="fmv-node-task" data-testid="canvas-image-task">
    <h3>图片生成 · {canvasImageStatus[task.status]}</h3>
    <p>{name} · {task.width} × {task.height} · 1 张</p>
    {task.referenceAssets && (task.referenceAssets.length ? <section aria-label="本次生成的参考图">
      <h4>参考图 · {task.referenceAssets.length} 张</h4>
      <ol className="flex list-none flex-wrap gap-2 p-0">
        {task.referenceAssets.map((asset, index) => <li key={asset.assetId} className="w-24">
          <a href={assetContentUrl(asset.assetId)} target="_blank" rel="noreferrer" className="block break-all" title={asset.name}>
            <img src={assetContentUrl(asset.assetId)} alt={asset.name} width={96} height={64} loading="lazy" className="h-16 w-24 rounded bg-black/30 object-contain" />
            <span>图 {index + 1} · {asset.name}</span>
          </a>
        </li>)}
      </ol>
    </section> : <p>本次输入为纯文字</p>)}
    {(task.reviewedPrompt || task.directPrompt) && <details open={task.status === 'awaiting_confirmation'}>
      <summary>{task.reviewedPrompt ? '已确认的图片提示词' : '本次图片提示词'}</summary><pre>{task.reviewedPrompt ?? task.directPrompt}</pre>
    </details>}
    {task.status === 'awaiting_confirmation' && <>
      <p>{canConfirm ? '确认后会使用所选模型生成这张图片。' : '画布内容已有修改，请重新核对生成内容。'}</p>
      <button className="fmv-node-primary" data-testid="canvas-image-confirm" disabled={busy || !canConfirm} onClick={() => onConfirm(task)}>确认生成图片</button>
    </>}
    {task.status === 'ready' && <button onClick={() => onFocus(task.outputNodeId)}>定位结果</button>}
    {task.errorMessage && <p role="status">{task.errorMessage}</p>}
  </article>;
}
