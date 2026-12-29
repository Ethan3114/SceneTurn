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
const activities: Record<string, string> = {
  ...stages, active: '期间活跃', returning: '老用户回访', registered: '新增注册', login: '重新登录',
  ask: '问问 AI', material_chat: '素材对话', script: '剧本与分镜写作', text: '文本生成', rewrite: '提示词改写',
  save: '保存剧情项目', canvas: '保存素材画布', timeline: '编辑时间线', upload: '导入素材', published: '发布作品',
  generation_status: '图片或视频任务', agent_status: 'AI 助手任务', text_status: '文本任务',
  waiting_connection: '等待本机连接', failed: '任务失败', stopped: '任务已停止',
};
const groups = [
  ['访问与创作', 'login', 'project', 'editor', 'save', 'ask', 'material_chat'],
  ['素材制作', 'script', 'text', 'rewrite', 'canvas', 'submitted', 'result'],
  ['剪辑与交付', 'upload', 'timeline', 'play', 'delivered', 'published'],
  ['任务受阻', 'waiting_connection', 'failed', 'stopped'],
];
const states = { completed: '已完成', running: '进行中', failed: '任务失败', stopped: '任务已停止', unknown: '暂无状态记录', waiting_connection: '等待本机连接' };
const stageSchema = z.enum(['registered', 'project', 'editor', 'submitted', 'result', 'play', 'delivered']);
const scopes = { active: '期间活跃', all: '累计注册', new: '新增转化' } as const;
const scopeSchema = z.enum(['active', 'all', 'new']);
const stateSchema = z.enum(['completed', 'running', 'failed', 'stopped', 'unknown', 'waiting_connection']);
type Stage = z.infer<typeof stageSchema>;
const accountSchema = z.object({ id: z.string(), label: z.string(), stage: stageSchema, reached: z.array(stageSchema), status: stateSchema, lastAt: z.number(),
  recent: z.string(), recentStatus: stateSchema, issues: z.array(stateSchema) });
const dashboardSchema = z.object({ start: z.string(), end: z.string(), asOf: z.number(), page: z.number(), pageSize: z.number(), total: z.number(),
  scope: scopeSchema, cumulative: z.number(), activities: z.record(z.string(), z.number()), homeViews: z.number().nullable(), trackingSince: z.number(),
  funnel: z.array(z.object({ stage: stageSchema, count: z.number(), previous: z.number().nullable() })), accounts: z.array(accountSchema),
  pendingGeneration: z.object({ failed: z.number(), running: z.number(), stopped: z.number(), unknown: z.number(), waiting_connection: z.number() }) });
const detailSchema = z.object({ account: accountSchema,
  events: z.array(z.object({ stage: z.string(), status: stateSchema, at: z.number() })) });
const dateInput = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' });
const dateTime = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const timestamp = (seconds: number) => dateTime.format(seconds * 1000);
const percent = (numerator: number, denominator: number | null) => denominator ? `${(numerator / denominator * 100).toFixed(1)}%` : '—';

export default function AdminExperiencePage() {
  const { user, error: accountError } = useWorkspaceUser();
  const locale = useLocale();
  const projects = getLocalizedPath(locale, '/projects');
  const [range, setRange] = useState(() => ({ start: dateInput.format(Date.now() - 29 * 86400000), end: dateInput.format() }));
  const [activity, setActivity] = useState('');
  const [includeAdmin, setIncludeAdmin] = useState(false);
  const [includeTests, setIncludeTests] = useState(false);
  const [criteria, setCriteria] = useState(range);
  const [stage, setStage] = useState<Stage | ''>('');
  const [scope, setScope] = useState<keyof typeof scopes>('active');
  const [pendingOnly, setPendingOnly] = useState(false);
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
  const queryDates = new URLSearchParams({ ...criteria, include_admin: String(includeAdmin), include_tests: String(includeTests) }).toString();

  useEffect(() => {
    if (!allowed) return;
    const request = new AbortController();
    const params = new URLSearchParams(queryDates);
    params.set('scope', scope);
    if (pendingOnly) params.set('pending_only', 'true');
    if (stage) params.set('stage', stage);
    if (activity) params.set('activity', activity);
    if (query) params.set('q', query);
    params.set('page', String(page));
    void api(`/admin/experience?${params}`, { signal: request.signal }).then(payload => {
      if (!request.signal.aborted) setMetrics(dashboardSchema.parse(payload));
    }).catch((problem: unknown) => { if (!request.signal.aborted) setError(errorText(problem)); });
    return () => request.abort();
  }, [allowed, queryDates, stage, activity, query, page, refresh, scope, pendingOnly]);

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
    setPendingOnly(false);
    setActivity('');
    setQuery('');
    setSearch('');
    setStage(step === stage ? '' : step);
    setPage(1);
  }

  function chooseActivity(key: string) {
    chooseStep('');
    setActivity(activity === key ? '' : key);
    document.getElementById('experience-users')?.scrollIntoView({ block: 'start' });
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
  const strict = metrics?.scope === 'new';
  const badges = ['', 'active', 'registered', 'returning'];

  return <main className="experience-admin">
    <header className="experience-top"><Link className="experience-brand" href={projects}>SceneTurn</Link><span>管理后台</span><Link className="experience-button" href={projects}>返回创作台</Link></header>
    <div className="experience-layout">
      <aside className="experience-sidebar" aria-label="后台导航"><p>数据分析</p><a href="#experience-overview" className="experience-current">体验转化</a><a href="#experience-users">用户进度</a><small>管理员专用</small></aside>
      <section className="experience-content" id="experience-overview">
        <div className="experience-page-heading"><div><h1>体验转化</h1><p>按北京时间统计，日期范围最长 90 天。</p></div>
          <form className="experience-dates" onSubmit={event => { event.preventDefault(); setError(''); setCriteria(range); setPage(1); setRefresh(value => value + 1); }}>
            <label>开始日期<input type="date" required value={range.start} max={range.end || undefined} onChange={event => setRange({ ...range, start: event.target.value })} /></label>
            <label>结束日期<input type="date" required value={range.end} min={range.start || undefined} max={dateInput.format()} onChange={event => setRange({ ...range, end: event.target.value })} /></label>
            <button type="submit" className="experience-button">刷新数据</button>
          </form>
        </div>
        <div className="experience-options">
          {[7, 30, 90].map(days => <button className="experience-button" type="button" key={days} onClick={() => {
            const next = { start: dateInput.format(Date.now() - (days - 1) * 86400000), end: dateInput.format() };
            setRange(next); setCriteria(next); chooseStep(''); setRefresh(value => value + 1);
          }}>近 {days} 天</button>)}
          <label><input type="checkbox" checked={includeAdmin} onChange={event => { setIncludeAdmin(event.target.checked); chooseStep(''); }} />包含管理员</label>
          <label><input type="checkbox" checked={includeTests} onChange={event => { setIncludeTests(event.target.checked); chooseStep(''); }} />包含测试账号</label>
        </div>
        {error && <p role="alert" className="experience-error">{error}</p>}
        {!metrics && !error && <p role="status">正在读取体验数据…</p>}
        <div className="experience-metrics">{badges.map(key => <button type="button" className="experience-card" key={key}
          aria-pressed={!stage && !pendingOnly && activity === key} onClick={() => chooseActivity(key)}>
          <span>{key ? activities[key] : '累计注册'}</span><strong>{(key ? metrics?.activities[key] : metrics?.cumulative) ?? '—'}</strong></button>)}</div>
        <section className="experience-card experience-actions">
          <div className="experience-page-heading"><h2>期间行为人数</h2><p>未登录首页浏览 <b>{metrics?.homeViews ?? '—'}</b> 次</p></div>
          <p>每项单独按账号去重。点击人数查看名单。活跃包括注册、登录或实际创作操作，回访指期间活跃的老账号。</p>
          {groups.map(([label, ...keys]) => <div key={label} className="experience-action-row"><h3>{label}</h3>
            {keys.map(key => <button key={key} type="button" aria-pressed={activity === key} onClick={() => chooseActivity(key)}>
              <span>{activities[key]}</span><strong>{metrics && (metrics.homeViews !== null || !['upload', 'login'].includes(key)) ? metrics.activities[key] : '—'}</strong>
            </button>)}</div>)}
          {metrics && <p>自 {timestamp(metrics.trackingSince)} 起记录首页浏览、重新登录、素材上传和手动编写剧本、剪辑。任务受阻按期间内任务的最近状态统计。</p>}
        </section>
        <div className="experience-charts">
          <section className="experience-card experience-funnel" aria-labelledby="experience-funnel-title">
            <div className="experience-page-heading"><h2 id="experience-funnel-title">{strict ? '新增账号转化漏斗' : '创作体验进度'}</h2>
              <div className="experience-scopes" role="group" aria-label="进度统计范围">
                {scopeSchema.options.map(key => <button key={key} type="button" aria-pressed={scope === key}
                  onClick={() => { setScope(key); chooseStep(''); }}>{scopes[key]}</button>)}
              </div>
            </div>
            <div className="experience-funnel-captions" aria-hidden="true"><span>到达人数</span><span>{strict ? '较上一步' : '账号占比'}</span></div>
            {metrics?.funnel.map((item, index) => <button key={item.stage} type="button" className="experience-step" aria-pressed={stage === item.stage} onClick={() => {
              chooseStep(item.stage); document.getElementById('experience-users')?.scrollIntoView({ block: 'start' });
            }}>
              <span className="experience-step-name"><small>{String(index + 1).padStart(2, '0')}</small>{stages[item.stage]}</span>
              <span className="experience-bar-area" aria-hidden="true"><span className="experience-bar" style={{ width: `${counts.registered ? item.count / counts.registered * 100 : 0}%` }} /></span>
              <strong>{item.count}</strong><span>{percent(item.count, strict ? item.previous : counts.registered ?? 0)}</span>
            </button>)}
            {metrics?.funnel[0]?.count === 0 && <p className="experience-funnel-note">当前范围暂无符合条件的账号。</p>}
            <p className="experience-funnel-note">{strict ? '统计期间注册、在同一项目中依次完成步骤的账号。' :
              `统计${metrics?.scope === 'all' ? '截至结束日期注册的全部账号' : '期间活跃的新老账号'}。按截至结束日期的实际记录逐项去重，允许跨项目和跳步，百分比以本组账号数为准。`}点击步骤查看到达名单。</p>
          </section>
          <section className="experience-card experience-step-summary"><h2>{metrics && scopes[metrics.scope]} · 生成结果</h2><p>提交素材生成</p><strong>{metrics ? submitted : '—'}</strong><span> 位提交</span>
            <div className="experience-progress" aria-hidden="true"><span style={{ width: `${submitted ? results / submitted * 100 : 0}%` }} /></div>
            <dl><div><dt>已获得首份结果</dt><dd>{metrics ? results : '—'} 位</dd></div><div><dt>尚未获得结果</dt><dd>{metrics ? submitted - results : '—'} 位</dd></div></dl>
            <p className="experience-summary-note">{pending && submitted > results ? `${pending.failed} 位遇到失败，${pending.running} 位正在生成，${pending.waiting_connection} 位等待连接，${pending.stopped} 位已停止，${pending.unknown} 位暂无状态记录。` : '提交生成后，按结果入库时间统计。'}</p>
            <button type="button" className="experience-button experience-primary" disabled={!pendingOnly && submitted === results} onClick={() => {
              chooseStep(''); setPendingOnly(!pendingOnly); document.getElementById('experience-users')?.scrollIntoView({ block: 'start' });
            }}>{pendingOnly ? '清除步骤筛选' : `查看这 ${submitted - results} 位用户`}</button>
          </section>
        </div>
        <section className="experience-card experience-accounts" id="experience-users"><div className="experience-page-heading">
          <div><h2>用户进度</h2><p>{stage || pendingOnly ? `${scopes[scope]} · ${stage ? stages[stage] : '尚未获得结果'}` : activity ? activities[activity] : '累计注册'} {metrics ? `· ${metrics.total} 位` : ''}</p></div>
          <form className="experience-search" onSubmit={event => { event.preventDefault(); setError(''); setQuery(search.trim()); setPage(1); }}>
            <input aria-label="搜索账号" value={search} onChange={event => setSearch(event.target.value)} placeholder="输入账号编号或完整邮箱" maxLength={100} />
            <button className="experience-button">搜索</button>{(stage || activity || query || pendingOnly) && <button type="button" className="experience-button" onClick={() => chooseStep('')}>清除筛选</button>}
          </form></div>
          <div className="experience-table-scroll"><table><thead><tr><th>账号</th><th>实际进度</th><th>最近行为</th><th>期间受阻</th><th>最近活动</th><th>操作</th></tr></thead>
            <tbody>{metrics?.accounts.map(account => <tr key={account.id}><th scope="row">{account.label}</th><td>{stages[account.stage]}</td><td>{activities[account.recent]}</td>
              <td>{account.issues.length ? account.issues.map(code => <div key={code} data-state={code}>{states[code]}</div>) : '—'}</td><td>{timestamp(account.lastAt)}</td>
              <td><button type="button" className="experience-link" onClick={() => openAccount(account.id)}>查看轨迹<span className="sr-only"> {account.label}</span></button></td></tr>)}</tbody></table></div>
          {metrics?.accounts.length === 0 && <p className="experience-empty">当前筛选下暂无用户记录。</p>}
          {metrics && <div className="experience-pagination"><span>{metrics.total ? `${(metrics.page - 1) * metrics.pageSize + 1}–${Math.min(metrics.page * metrics.pageSize, metrics.total)} / ${metrics.total} 位` : '0 位'}</span>
            <button className="experience-button" disabled={metrics.page <= 1} onClick={() => setPage(metrics.page - 1)}>上一页</button>
            <button className="experience-button" disabled={metrics.page * metrics.pageSize >= metrics.total} onClick={() => setPage(metrics.page + 1)}>下一页</button></div>}
        </section>
        <footer className="experience-foot">{metrics && <p>观察截止 {timestamp(metrics.asOf)}（北京时间）。累计注册、最近行为和个人轨迹涵盖截至该时间的历史记录。测试账号按保留测试域名及指定账号识别。</p>}
          <p>编辑器和试玩从采集启用后开始记录。早期缺少事件的步骤显示为无记录。</p></footer>
      </section>
    </div>
    <dialog ref={detailDialog} className="experience-drawer" onClose={() => { setDetailId(null); setDetail(null); }} aria-labelledby="experience-drawer-title">
      <div className="experience-drawer-head"><h2 id="experience-drawer-title">用户轨迹</h2><button type="button" className="experience-button" onClick={() => detailDialog.current?.close()}>关闭</button></div>
      {detailError && <p role="alert" className="experience-error">{detailError}</p>}
      {!detail && !detailError && <p role="status">正在读取用户轨迹…</p>}
      {detail && <><h3>{detail.account.label}</h3><p>最近活动 {timestamp(detail.account.lastAt)} · 北京时间</p>
        <div className="experience-card experience-last"><span>最近行为</span><strong>{activities[detail.account.recent]}</strong><span data-state={detail.account.recentStatus}>{states[detail.account.recentStatus]}</span></div>
        <h4>实际进度 · {detail.account.reached.length} / {stageSchema.options.length}</h4>
        <ul className="experience-reached">{stageSchema.options.map(key => <li key={key}><span>{stages[key]}</span>
          {detail.account.reached.includes(key) ? <span data-state="completed">已达到</span> : <span>暂无记录</span>}</li>)}</ul>
        <h4>体验时间线</h4><ol>{detail.events.map((item, index) => <li key={`${item.stage}-${index}`}><span data-state={item.status}>{activities[item.stage]}{item.stage.endsWith('_status') && ` · ${states[item.status]}`}</span><time dateTime={new Date(item.at * 1000).toISOString()}>{timestamp(item.at)}</time></li>)}</ol>
        <p>此处只显示业务事件和时间。</p></>}
    </dialog>
  </main>;
}
