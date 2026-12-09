'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useLocale } from 'next-intl';
import { z } from 'zod';

import { api } from '@/app/_utils/cloudApi';
import { getLocalizedPath } from '@/app/_utils/localePaths';
import { errorText, useWorkspaceUser } from './WorkspaceShell';
import './admin-experience.css';

const stages = {
  registered: '注册账号', project: '创建或导入项目', editor: '打开项目编辑器', submitted: '提交素材生成',
  result: '获得首份生成结果', play: '进入项目试玩', delivered: '发布或导出作品',
};
const states = { completed: '已完成', running: '生成中', failed: '任务失败', stopped: '任务已停止', unknown: '暂无状态记录' };
const stageSchema = z.enum(['registered', 'project', 'editor', 'submitted', 'result', 'play', 'delivered']);
const stateSchema = z.enum(['completed', 'running', 'failed', 'stopped', 'unknown']);
type Stage = z.infer<typeof stageSchema>;
const accountSchema = z.object({ id: z.string(), label: z.string(), stage: stageSchema, status: stateSchema, lastAt: z.number() });
const dashboardSchema = z.object({ start: z.string(), end: z.string(), asOf: z.number(), page: z.number(), pageSize: z.number(), total: z.number(),
  funnel: z.array(z.object({ stage: stageSchema, count: z.number(), previous: z.number().nullable() })), accounts: z.array(accountSchema),
  pendingGeneration: z.object({ failed: z.number(), running: z.number(), stopped: z.number(), unknown: z.number() }) });
const detailSchema = z.object({ account: accountSchema,
  events: z.array(z.object({ stage: stageSchema.or(z.literal('generation_status')), status: stateSchema, at: z.number() })) });
const dateInput = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' });
const dateTime = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const timestamp = (seconds: number) => dateTime.format(seconds * 1000);
const percent = (numerator: number, denominator: number | null) => denominator ? `${(numerator / denominator * 100).toFixed(1)}%` : '—';

export default function AdminExperiencePage() {
  const { user, error: accountError } = useWorkspaceUser();
  const locale = useLocale();
  const projects = getLocalizedPath(locale, '/projects');
  const [range, setRange] = useState(() => ({ start: dateInput.format(Date.now() - 6 * 86400000), end: dateInput.format() }));
  const [criteria, setCriteria] = useState(range);
  const [stage, setStage] = useState<Stage | ''>('');
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [metrics, setMetrics] = useState<z.infer<typeof dashboardSchema> | null>(null);
  const [error, setError] = useState('');
  const [detailId, setDetailId] = useState<string | null>(null);
  const [detail, setDetail] = useState<z.infer<typeof detailSchema> | null>(null);
  const [detailError, setDetailError] = useState('');
  const detailDialog = useRef<HTMLDialogElement>(null);
  const allowed = user?.canViewAnalytics === true;
  const queryDates = new URLSearchParams(criteria).toString();

  useEffect(() => {
    if (!allowed) return;
    const request = new AbortController();
    const params = new URLSearchParams(queryDates);
    if (stage) params.set('stage', stage);
    if (query) params.set('q', query);
    params.set('page', String(page));
    void api(`/admin/experience?${params}`, { signal: request.signal }).then(payload => {
      if (!request.signal.aborted) setMetrics(dashboardSchema.parse(payload));
    }).catch((problem: unknown) => { if (!request.signal.aborted) setError(errorText(problem)); });
    return () => request.abort();
  }, [allowed, queryDates, stage, query, page, refresh]);

  useEffect(() => {
    if (!allowed || !detailId) return;
    const request = new AbortController();
    void api(`/admin/experience/accounts/${encodeURIComponent(detailId)}?${queryDates}`, { signal: request.signal }).then(payload => {
      if (!request.signal.aborted) setDetail(detailSchema.parse(payload));
    }).catch((problem: unknown) => { if (!request.signal.aborted) setDetailError(errorText(problem)); });
    return () => request.abort();
  }, [allowed, detailId, queryDates]);

  function chooseStep(step: Stage | '') {
    setError('');
    setStage(step === stage ? '' : step);
    setPage(1);
  }

  function openAccount(id: string) {
    setDetail(null);
    setDetailError('');
    setDetailId(id);
    detailDialog.current?.showModal();
  }

  if (!allowed) return <main className="experience-blocked">
    <h1>管理后台</h1><p role={user || accountError ? 'alert' : 'status'}>{accountError || (user ? '当前账号没有管理后台访问权限。' : '正在验证登录状态…')}</p>
    <Link href={projects}>返回创作台</Link>
  </main>;

  const counts = Object.fromEntries(metrics?.funnel.map(item => [item.stage, item.count]) ?? []) as Partial<Record<Stage, number>>;
  const submitted = counts.submitted ?? 0;
  const results = counts.result ?? 0;
  const pending = metrics?.pendingGeneration;
  const badges = [ ['注册账号', counts.registered], ['创建或导入项目', counts.project], ['获得生成结果', counts.result],
    ['首份结果到达率', percent(results, counts.registered ?? null)] ] as const;

  return <main className="experience-admin">
    <header className="experience-top"><Link className="experience-brand" href={projects}>SceneTurn</Link><span>管理后台</span><Link className="experience-button" href={projects}>返回创作台</Link></header>
    <div className="experience-layout">
      <aside className="experience-sidebar" aria-label="后台导航"><p>数据分析</p><a href="#experience-overview" className="experience-current">体验转化</a><a href="#experience-users">用户进度</a><small>管理员专用</small></aside>
      <section className="experience-content" id="experience-overview">
        <div className="experience-page-heading"><div><h1>体验转化</h1><p>查看注册账号走到创作的哪一步，以及哪里停下来。</p></div>
          <form className="experience-dates" onSubmit={event => { event.preventDefault(); setError(''); setCriteria(range); setPage(1); setRefresh(value => value + 1); }}>
            <label>开始日期<input type="date" required value={range.start} max={range.end || undefined} onChange={event => setRange({ ...range, start: event.target.value })} /></label>
            <label>结束日期<input type="date" required value={range.end} min={range.start || undefined} max={dateInput.format()} onChange={event => setRange({ ...range, end: event.target.value })} /></label>
            <button type="submit" className="experience-button">刷新数据</button>
          </form>
        </div>
        {error && <p role="alert" className="experience-error">{error}</p>}
        {!metrics && !error && <p role="status">正在读取体验数据…</p>}
        <div className="experience-metrics">{badges.map(([label, value]) => <div className="experience-card" key={label}><span>{label}</span><strong>{value ?? '—'}</strong></div>)}</div>
        <div className="experience-charts">
          <section className="experience-card experience-funnel" aria-labelledby="experience-funnel-title">
            <h2 id="experience-funnel-title">创作体验漏斗</h2>
            <div className="experience-funnel-captions" aria-hidden="true"><span>到达人数</span><span>较上一步</span></div>
            {metrics?.funnel.map((item, index) => <button key={item.stage} type="button" className="experience-step" aria-pressed={stage === item.stage} onClick={() => chooseStep(item.stage)}>
              <span className="experience-step-name"><small>{String(index + 1).padStart(2, '0')}</small>{stages[item.stage]}</span>
              <span className="experience-bar-area" aria-hidden="true"><span className="experience-bar" style={{ width: `${counts.registered ? item.count / counts.registered * 100 : 0}%` }} /></span>
              <strong>{item.count}</strong><span>{percent(item.count, item.previous)}</span>
            </button>)}
            {metrics?.funnel[0]?.count === 0 && <p className="experience-funnel-note">所选日期暂无符合统计范围的注册账号。</p>}
            <p className="experience-funnel-note">按账号去重。创作步骤须在同一项目内按顺序完成。</p>
          </section>
          <section className="experience-card experience-step-summary"><h2>步骤转化</h2><p>提交素材生成</p><strong>{metrics ? submitted : '—'}</strong><span> 位提交</span>
            <div className="experience-progress" aria-hidden="true"><span style={{ width: `${submitted ? results / submitted * 100 : 0}%` }} /></div>
            <dl><div><dt>已获得首份结果</dt><dd>{metrics ? results : '—'} 位</dd></div><div><dt>尚未获得结果</dt><dd>{metrics ? submitted - results : '—'} 位</dd></div></dl>
            <p className="experience-summary-note">{pending && submitted > results ? `${pending.failed} 位遇到失败，${pending.running} 位正在生成，${pending.stopped} 位已停止，${pending.unknown} 位暂无状态记录。` : '提交生成后，按结果入库时间统计。'}</p>
            <button type="button" className="experience-button experience-primary" disabled={stage !== 'submitted' && submitted === results} onClick={() => {
              chooseStep('submitted'); document.getElementById('experience-users')?.scrollIntoView({ block: 'start' });
            }}>{stage === 'submitted' ? '清除步骤筛选' : `查看这 ${submitted - results} 位用户`}</button>
          </section>
        </div>
        <section className="experience-card experience-accounts" id="experience-users"><div className="experience-page-heading">
          <div><h2>用户进度</h2><p>{stage ? `${stages[stage]} · 停留在此步` : '全部注册账号'} {metrics ? `· ${metrics.total} 位` : ''}</p></div>
          <form className="experience-search" onSubmit={event => { event.preventDefault(); setError(''); setQuery(search.trim()); setPage(1); }}>
            <input aria-label="搜索账号" value={search} onChange={event => setSearch(event.target.value)} placeholder="输入账号编号或完整邮箱" maxLength={100} />
            <button className="experience-button">搜索</button>{stage && <button type="button" className="experience-button" onClick={() => chooseStep('')}>清除筛选</button>}
          </form></div>
          <div className="experience-table-scroll"><table><thead><tr><th>账号</th><th>最近完成</th><th>当前状态</th><th>最近活动</th><th>操作</th></tr></thead>
            <tbody>{metrics?.accounts.map(account => <tr key={account.id}><th scope="row">{account.label}</th><td>{stages[account.stage]}</td>
              <td><span data-state={account.status}>{states[account.status]}</span></td><td>{timestamp(account.lastAt)}</td>
              <td><button type="button" className="experience-link" onClick={() => openAccount(account.id)}>查看轨迹<span className="sr-only"> {account.label}</span></button></td></tr>)}</tbody></table></div>
          {metrics?.accounts.length === 0 && <p className="experience-empty">当前筛选下暂无用户记录。</p>}
          {metrics && <div className="experience-pagination"><span>{metrics.total ? `${(metrics.page - 1) * metrics.pageSize + 1}–${Math.min(metrics.page * metrics.pageSize, metrics.total)} / ${metrics.total} 位` : '0 位'}</span>
            <button className="experience-button" disabled={metrics.page <= 1} onClick={() => setPage(metrics.page - 1)}>上一页</button>
            <button className="experience-button" disabled={metrics.page * metrics.pageSize >= metrics.total} onClick={() => setPage(metrics.page + 1)}>下一页</button></div>}
        </section>
        <footer className="experience-foot">{metrics && <p>观察截止 {timestamp(metrics.asOf)}（北京时间）。统计期内注册的账号默认排除管理员与已配置的测试账号。</p>}
          <p>编辑器和试玩从采集启用后开始记录。早期缺少事件的步骤显示为无记录。</p></footer>
      </section>
    </div>
    <dialog ref={detailDialog} className="experience-drawer" onClose={() => { setDetailId(null); setDetail(null); }} aria-labelledby="experience-drawer-title">
      <div className="experience-drawer-head"><h2 id="experience-drawer-title">用户轨迹</h2><button type="button" className="experience-button" onClick={() => detailDialog.current?.close()}>关闭</button></div>
      {detailError && <p role="alert" className="experience-error">{detailError}</p>}
      {!detail && !detailError && <p role="status">正在读取用户轨迹…</p>}
      {detail && <><h3>{detail.account.label}</h3><p>最近活动 {timestamp(detail.account.lastAt)} · 北京时间</p>
        <div className="experience-card experience-last"><span>最近完成</span><strong>{stages[detail.account.stage]}</strong><span data-state={detail.account.status}>{states[detail.account.status]}</span></div>
        <h4>体验时间线</h4><ol>{detail.events.map((item, index) => <li key={`${item.stage}-${index}`}><span>{item.stage === 'generation_status' ? states[item.status] : stages[item.stage]}</span><time dateTime={new Date(item.at * 1000).toISOString()}>{timestamp(item.at)}</time></li>)}</ol>
        <p>此处只显示业务事件和时间。</p></>}
    </dialog>
  </main>;
}
