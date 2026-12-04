import { redirectModelSettings, type LegacySettingsPageProps } from '@/app/_utils/redirectModelSettings';

export default function Page(props: LegacySettingsPageProps) {
  return redirectModelSettings(props, 'aliyun-wan');
}
