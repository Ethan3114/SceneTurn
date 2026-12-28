import { useEffect, useRef } from 'react';

import { api } from '@/app/_utils/cloudApi';

export function recordProjectExperience(projectId: string, event: 'editor' | 'play') {
  if (window.sceneturn) return;
  void api(`/projects/${encodeURIComponent(projectId)}/experience`, {
    method: 'POST', keepalive: true, body: JSON.stringify({ event, operationId: crypto.randomUUID() }),
  }).catch(() => { console.warn('体验行为记录未保存。'); });
}

export function useProjectExperience(projectId: string | null | undefined, event: 'editor' | 'play', ready: boolean) {
  const sent = useRef<string | undefined>(undefined);

  useEffect(() => {
    if (!ready || !projectId || window.sceneturn) return;
    const key = `${projectId}:${event}`;
    if (sent.current === key) return;
    sent.current = key;
    recordProjectExperience(projectId, event);
  }, [event, projectId, ready]);
}
