import { redirect } from 'next/navigation';

import { getLocalizedPath } from '@/app/_utils/localePaths';
import { routing } from '@/i18n/routing';

export type LegacySettingsPageProps = {
  params?: Promise<{ locale?: string }>;
  searchParams?: Promise<{ projectId?: string | string[] }>;
};

export async function redirectModelSettings(props: LegacySettingsPageProps, provider: 'deepseek' | 'aliyun-wan') {
  const [params, searchParams] = await Promise.all([props.params, props.searchParams]);
  const query = new URLSearchParams({ provider });
  if (typeof searchParams?.projectId === 'string') query.set('projectId', searchParams.projectId);
  redirect(`${getLocalizedPath(params?.locale ?? routing.defaultLocale, '/settings/models')}?${query}`);
}
