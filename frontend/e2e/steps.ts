import AxeBuilder from '@axe-core/playwright';
import { expect, type Page } from '@playwright/test';
import { PASSWORD } from './backend';

/** Every test uses its own account, so tests never see each other's interviews. */
export async function signIn(page: Page, prefix = 'ana') {
  const email = `${prefix}-${crypto.randomUUID()}@example.com`;
  const response = await page.request.post('/api/v1/auth/login', {
    data: { email, password: PASSWORD },
  });
  expect(response.ok()).toBe(true);
}

export async function uploadDocuments(page: Page, fromHome = true) {
  if (fromHome) await page.goto('/');
  await page.getByRole('link', { name: 'Tiếp tục', exact: true }).click();
  await page.getByRole('button', { name: 'Đồng ý và tiếp tục' }).click();
  await page.getByLabel('Chọn tệp CV').setInputFiles({
    name: 'cv.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('Backend developer'),
  });
  await page.getByRole('button', { name: 'Nhập nội dung' }).click();
  await page.locator('textarea').fill('Tuyển Backend Engineer biết REST API và SQL.');
  await page.getByRole('button', { name: 'Gửi và soạn buổi phỏng vấn' }).click();
}

export async function startInterview(page: Page) {
  await uploadDocuments(page);
  await page.getByText('Gõ chữ', { exact: true }).click();
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();
  await expect(page.getByText('Bạn phân biệt GET, POST, PUT và PATCH')).toBeVisible();
}

export async function answer(page: Page, text: string) {
  await page.getByRole('textbox', { name: 'Câu trả lời' }).fill(text);
  await page.getByRole('button', { name: 'Gửi câu trả lời' }).click();
}

/** Nothing scrolls sideways and axe finds no WCAG A/AA problem. */
export async function expectUsable(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, `${page.url()} scrolls sideways`).toBeLessThanOrEqual(0);
  const name = page.locator('header').getByText('Interview Agent', { exact: true }).first();
  if (await name.isVisible())
    expect(await name.evaluate((element) => element.scrollWidth - element.clientWidth)).toBe(0);
  // Entrance animations fade text in; wait so that axe measures the final colours.
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((animation) => animation.effect?.getComputedTiming().iterations !== Infinity)
        .map((animation) => animation.finished.catch(() => undefined)),
    ),
  );
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
  expect(violations.map((item) => `${item.id}: ${item.nodes[0].html}`)).toEqual([]);
}
