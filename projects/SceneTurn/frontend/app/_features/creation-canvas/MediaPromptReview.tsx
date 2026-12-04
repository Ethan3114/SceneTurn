import { Modal } from 'antd';
import type { TextGenerationView } from '@/app/_utils/cloudApi';
import { textGenerationStatus } from './TextGenerationTaskCard';
import './generation-review.css';

export function isMediaPromptTask(task: TextGenerationView) {
  return task.task === 'video_prompt' || task.task === 'image_prompt';
}

export function mediaPromptLabel(task: TextGenerationView) {
  return task.task === 'video_prompt' ? '视频提示词 · sd25-pe' : '图片提示词';
}

type Props = {
  task: TextGenerationView;
  value: string;
  editable: boolean;
  busy: boolean;
  error: string;
  onChange: (value: string) => void;
  onClose: () => void;
  onConfirm: () => void;
  onAdoptImagePrompt: () => void;
};

export function MediaPromptReview({ task, value, editable, busy, error, onChange, onClose, onConfirm, onAdoptImagePrompt }: Props) {
  const label = mediaPromptLabel(task);
  const taskError = typeof task.error === 'string' ? task.error : task.error?.message;
  const image = task.task === 'image_prompt';
  return <Modal title={label} open centered width={720} footer={null} onCancel={onClose}
    keyboard={!busy} mask={{ closable: !busy }} closable={!busy} className="fmv-video-review-dialog">
    <div className="fmv-video-review" data-testid="media-prompt-review" data-task-status={task.status}>
      <div className="fmv-video-review-inputs">
        {editable ? <>
          <label htmlFor="media-prompt-draft">{image ? '编辑改写结果' : '核对并编辑将要提交的提示词'}</label>
          <textarea id="media-prompt-draft" data-testid="media-prompt-draft" value={value} disabled={busy}
            maxLength={20000} onChange={(event) => onChange(event.target.value)} rows={12} />
        </> : <p role="status">{task.status === 'ready' ? '正在同步提示词节点…' : textGenerationStatus[task.status] ?? task.status}</p>}
        {taskError && <p role="alert">{taskError}</p>}
        {error && <p role="alert">{error}</p>}
      </div>
      <footer className="fmv-video-review-actions" data-image-rewrite={image || undefined}>
        <button type="button" disabled={busy} onClick={onClose}>返回画布</button>
        {editable && <button type="button" disabled={busy || !value.trim()} data-testid="media-prompt-accept"
          className={image ? undefined : 'fmv-video-review-primary'} onClick={onConfirm}>{image ? '核对生图参数' : '确认提示词并核对生成参数'}</button>}
        {editable && image && <button type="button" disabled={busy || !value.trim()} data-testid="image-prompt-adopt"
          className="fmv-video-review-primary" onClick={onAdoptImagePrompt}>采用到图片节点</button>}
      </footer>
    </div>
  </Modal>;
}
