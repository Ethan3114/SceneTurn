import { expect, test } from '@playwright/test';
import { addCanvasNode, createProjectFromList, enterManualStudio } from './manual-studio';

test('视频画布先检查提示词写作服务，再允许请求视频报价', async ({ page }) => {
  await page.goto('/zh-CN/account');
  await page.getByTestId('auth-mode-register').click();
  await page.getByTestId('auth-email').fill(`prompt-review-${crypto.randomUUID()}@example.com`);
  await page.getByTestId('auth-password').fill(crypto.randomUUID());
  await page.getByTestId('auth-submit').click();
  await expect(page).toHaveURL(/\/projects$/);
  await createProjectFromList(page, '视频提示词审阅');
  await enterManualStudio(page);
  const video = await addCanvasNode(page, 'video');
  await video.getByTestId('generation-prompt').fill('雨停后，一位乘客在候车亭合上伞。');
  await video.getByRole('button', { name: '使用文字模型撰写视频提示词 · sd25-pe' }).click();
  await expect(page.locator('.fmv-studio-error')).toContainText(/文字|凭据/);
  const projectId = new URL(page.url()).searchParams.get('id');
  const response = await page.request.get(`/api/v1/projects/${projectId}/generations`);
  expect(response.ok()).toBe(true);
  expect((await response.json()).generations).toHaveLength(0);
  await expect(page.getByTestId('generation-confirm')).toHaveCount(0);
});
