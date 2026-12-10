import { useEffect, useState } from 'react';

import { Button } from '@/app/_components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/app/_components/ui/dialog';
import { useTaskPolling } from '@/app/_hooks/useTaskPolling';
import { createCodexPairing, getCodexConnections } from '@/app/_utils/agentApi';
import { api, assetContentUrl } from '@/app/_utils/cloudApi';
import { handOffCodexPairing, openCodexLauncher } from '@/app/_utils/codexLauncher';

type Job = {
  id: string;
  status: 'queued' | 'running' | 'ready' | 'failed' | 'cancelled';
  progress: number;
  assetId: string | null;
  error: string | null;
};

type Props = {
  projectId: string;
  assetId: string;
  title: string;
  onClose: () => void;
  onReady?: () => void;
};

export function LocalVideoEnhancementDialog({ projectId, assetId, title, onClose, onReady }: Props) {
  const url = `/projects/${encodeURIComponent(projectId)}/video-enhancements/${encodeURIComponent(assetId)}`;
  const [job, setJob] = useState<Job | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    void api<{ job: Job | null }>(url, { signal: controller.signal }).then(({ job: current }) => {
      if (!controller.signal.aborted) { setJob(current); setLoaded(true); }
    }).catch((problem: Error) => {
      if (!controller.signal.aborted) setError(problem.message);
    });
    return () => controller.abort();
  }, [url]);

  const pending = job?.status === 'queued' || job?.status === 'running';
  useTaskPolling(Boolean(pending), 3000, async () => {
    await api<{ job: Job | null }>(url).then(({ job: current }) => {
      setJob(current);
      if (current?.status === 'ready') onReady?.();
      setError('');
    }).catch((problem: Error) => setError(problem.message));
  });

  async function run(action: 'create' | 'connect' | 'cancel') {
    if (busy) return;
    const launched = action !== 'cancel' && openCodexLauncher();
    setError('');
    setNotice('');
    setBusy(true);
    try {
      if (action === 'cancel') {
        setJob((await api<{ job: Job }>(`${url}/cancel`, { method: 'POST' })).job);
        return;
      }
      if (action === 'create') setJob((await api<{ job: Job }>(url, { method: 'POST' })).job);
      if (!launched) {
        setNotice('请在此项目的「问问 AI」连接同一台 Mac。');
        return;
      }
      const connections = await getCodexConnections(projectId);
      if (connections.some((connection) => connection.status === 'online' && connection.canEnhanceVideo)) return;
      if (action === 'create' && connections.some((connection) => connection.canEnhanceVideo && connection.status === 'offline')) return;
      const pairing = await createCodexPairing(projectId, ['read_project']);
      setNotice(await handOffCodexPairing(pairing)
        ? '连接请求已发送。请保持 SceneTurn 连接程序运行。'
        : '请先安装或打开 SceneTurn 连接程序，并允许浏览器访问本机。');
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : '操作未完成，请重试。');
    } finally {
      setBusy(false);
    }
  }

  return <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
    <DialogContent className="max-w-lg" data-testid="local-video-enhancement">
      <DialogHeader>
        <DialogTitle>本机超分与插帧</DialogTitle>
        <DialogDescription className="break-all">{title}</DialogDescription>
      </DialogHeader>
      <p className="text-sm leading-6">保留画幅与声音，将画面最高提升至 1080p，并把帧率翻倍。新视频会存回本项目素材。</p>
      {job?.status === 'queued' && <p role="status">等待已连接的 Mac 领取任务。</p>}
      {job?.status === 'running' && <div role="status" className="grid gap-2">
        <span>{job.progress >= 96 ? '正在上传增强视频' : '正在本机处理'} · {job.progress}%</span>
        <progress aria-label="本机处理进度" className="w-full" max={100} value={job.progress} />
      </div>}
      {job?.status === 'ready' && job.assetId && <div className="space-y-2">
        <p role="status">增强视频已保存</p>
        <video controls playsInline preload="metadata" className="w-full rounded" src={assetContentUrl(job.assetId)} />
        <a className="text-sm underline" href={assetContentUrl(job.assetId)} download>下载增强视频</a>
      </div>}
      {job?.status === 'cancelled' && <p role="status">任务已取消</p>}
      {(error || job?.error) && <p role="alert" className="text-sm text-red-400">{error || job?.error}</p>}
      {notice && <p role="status" className="text-sm">{notice}</p>}
      {job?.status !== 'ready' && <p className="text-xs leading-5">支持安装了视频增强组件的 Apple 芯片 Mac。首次使用请运行安装包中的「安装SceneTurn视频增强」和「安装SceneTurn连接程序」。处理期间请保持电脑开机。</p>}
      <div className="flex flex-wrap gap-2">
        {!pending && job?.status !== 'ready' && <Button disabled={!loaded || busy} onClick={() => void run('create')}>开始本机增强</Button>}
        {job?.status === 'queued' && <Button disabled={busy} onClick={() => void run('connect')}>连接此电脑</Button>}
        {pending && <Button variant="outline" disabled={busy} onClick={() => void run('cancel')}>取消任务</Button>}
      </div>
    </DialogContent>
  </Dialog>;
}
