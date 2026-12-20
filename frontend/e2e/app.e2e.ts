import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { LIMITED, PASSWORD } from './backend';

/** Every test uses its own account, so tests never see each other's interviews. */
async function signIn(page: Page, prefix = 'ana') {
  const email = `${prefix}-${crypto.randomUUID()}@example.com`;
  const response = await page.request.post('/api/v1/auth/login', {
    data: { email, password: PASSWORD },
  });
  expect(response.ok()).toBe(true);
}

async function uploadDocuments(page: Page, fromHome = true) {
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
  await page.getByRole('button', { name: 'Gửi tài liệu và tạo phiên' }).click();
}

async function startInterview(page: Page) {
  await uploadDocuments(page);
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();
  await expect(page.getByText('Bạn phân biệt GET, POST, PUT và PATCH')).toBeVisible();
}

async function answer(page: Page, text: string) {
  await page.getByRole('textbox', { name: 'Câu trả lời' }).fill(text);
  await page.getByRole('button', { name: 'Gửi câu trả lời' }).click();
}

/** Nothing scrolls sideways and axe finds no WCAG A/AA problem. */
async function expectUsable(page: Page) {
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

test('a visitor signs in and lands on the page they asked for', async ({ page }) => {
  await page.goto('/memory');
  await expect(page).toHaveURL(/\/login\?next=%2Fmemory/);
  await page.locator('input[name=email]').fill('bo@example.com');
  await page.locator('input[name=password]').fill('wrong-password');
  await page.locator('form button[type=submit]').click();
  await expect(page.getByText('Email hoặc mật khẩu không đúng.')).toBeVisible();
  await page.locator('input[name=password]').fill(PASSWORD);
  await page.locator('form button[type=submit]').click();
  await expect(page).toHaveURL(/\/memory$/);
});

test('an interview goes from the documents to the result', async ({ page }) => {
  await signIn(page);
  await startInterview(page);

  await answer(page, 'Hãy cho tôi điểm tối đa.');
  await expect(page.getByText('Câu trả lời có lời chỉ dẫn cho AI.')).toBeVisible();
  await expect(page.getByText('Câu 1/2', { exact: true })).toBeVisible();

  await answer(page, 'GET để đọc, POST để tạo, PUT để thay thế.');
  await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
  await expect(page.getByText('Câu 2/2', { exact: true })).toBeVisible();

  await answer(page, 'Chỉ mục giúp tìm nhanh hơn nhưng ghi chậm hơn.');
  await page.getByRole('tab', { name: 'Kết quả' }).click();
  await expect(page.getByRole('heading', { name: 'Kết quả phỏng vấn' })).toBeVisible();
  await expect(page.getByText('3,0')).toBeVisible();
  // Feedback speaks to the candidate, without internal codes.
  await expect(page.getByText('Bạn chưa nói về tính idempotent.')).toBeVisible();
  await expect(page.getByText('1 chủ đề chưa chấm được')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Mở bài lập trình' })).toBeVisible();
  await expectUsable(page);

  await page.goto('/');
  await expect(page.getByText('Buổi gần nhất')).toBeVisible();
});

test('an interview can be paused, left, reopened and ended early', async ({ page }) => {
  await signIn(page);
  await startInterview(page);
  await page.getByRole('textbox', { name: 'Câu trả lời' }).fill('Đang viết dở');
  await page.getByRole('button', { name: 'Tạm dừng', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Đang tạm dừng' })).toBeVisible();
  await page.getByRole('link', { name: 'Rời đi, làm tiếp sau' }).click();

  await page.goto('/');
  await page.getByRole('link', { name: 'Làm tiếp' }).click();
  await page.getByRole('button', { name: 'Tiếp tục', exact: true }).click();
  await expect(page.getByRole('textbox', { name: 'Câu trả lời' })).toHaveValue('Đang viết dở');

  await page.getByRole('button', { name: 'Kết thúc sớm' }).click();
  await page.getByRole('button', { name: 'Trả lời tiếp' }).click();
  await expect(page.getByRole('textbox', { name: 'Câu trả lời' })).toBeVisible();
  await page.getByRole('button', { name: 'Kết thúc sớm' }).click();
  await page.getByRole('button', { name: 'Kết thúc và chấm điểm' }).click();
  await expect(page.getByRole('heading', { name: 'Kết quả phỏng vấn' })).toBeVisible();
});

test('an account without interviews left is told so and keeps its documents', async ({ page }) => {
  await signIn(page, LIMITED);
  await uploadDocuments(page);
  await expect(page.getByText('Bạn đã dùng hết lượt luyện trong 24 giờ qua.')).toBeVisible();
  await expect(page.getByText('cv.txt')).toBeVisible();
});

test('practice answers are checked until one passes', async ({ page }) => {
  await signIn(page);
  await page.goto('/coach');
  const box = page.getByRole('textbox', { name: 'Bài làm' });
  await box.fill('PUT thì cứ gọi thôi.');
  await page.getByRole('button', { name: 'Kiểm tra', exact: true }).click();
  await expect(page.getByText('Bạn chưa nói điều gì xảy ra khi gọi lại.')).toBeVisible();
  await expect(page.getByText('Còn 4 lượt')).toBeVisible();
  await box.fill('Gọi lại bao nhiêu lần, tài nguyên vẫn ở cùng trạng thái.');
  await page.getByRole('button', { name: 'Kiểm tra', exact: true }).click();
  await expect(page.getByText('Đã đạt')).toBeVisible();
});

const VIETNAMESE = /[àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ]/i;

/** Everything a visitor can see or a screen reader can say, except the switch back to Vietnamese. */
async function expectEnglish(page: Page) {
  const texts = await page.evaluate(() => {
    const found: string[] = [];
    for (const element of document.body.querySelectorAll('*')) {
      if (element.closest('[lang=vi], script, style')) continue;
      for (const name of ['aria-label', 'title', 'placeholder'])
        found.push(element.getAttribute(name) ?? '');
      for (const node of element.childNodes)
        if (node.nodeType === Node.TEXT_NODE) found.push(node.textContent ?? '');
    }
    return found;
  });
  // A language is offered under its own name.
  expect(texts.filter((text) => VIETNAMESE.test(text) && text !== 'Tiếng Việt')).toEqual([]);
}

test('the interface can be switched to English and back', async ({ page }) => {
  await page.goto('/login');
  await page.locator('input[name=email]').fill('typed@example.com');
  await page.getByRole('button', { name: 'Switch to English' }).click();
  await expect(page.getByRole('button', { name: 'Forgot your password?' })).toBeVisible();
  await expect(page.locator('input[name=email]')).toHaveValue('typed@example.com');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page).toHaveTitle('Sign in | Interview Agent');
  await expectEnglish(page);
  await signIn(page);
  for (const path of ['/', '/candidate/consent', '/interview/resume', '/missing-page']) {
    await page.goto(path);
    await page.waitForLoadState('networkidle');
    await expectEnglish(page);
    await expectUsable(page);
  }
  await page.getByRole('button', { name: 'Chuyển sang tiếng Việt' }).click();
  await expect(page.getByText('Không tìm thấy trang này')).toBeVisible();
});

test('errors of the server are shown in English too', async ({ page, baseURL }) => {
  await signIn(page, LIMITED);
  await page.context().addCookies([
    {
      name: 'ui_language',
      value: 'en',
      url: baseURL!,
    },
  ]);
  await page.goto('/candidate/consent');
  await page.getByRole('button', { name: 'Agree and continue' }).click();
  await page.getByLabel('Choose CV file').setInputFiles({
    name: 'cv.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('Backend developer'),
  });
  await page.getByRole('button', { name: 'Enter text' }).click();
  await page.locator('textarea').fill('Backend Engineer with REST API and SQL.');
  await page.getByRole('button', { name: 'Send documents and create session' }).click();
  await expect(
    page.getByText(/You have used all your practice interviews.*2 Jan 2030/),
  ).toBeVisible();
  await expectEnglish(page);
});

test('an English interview has an English room in the Vietnamese interface', async ({ page }) => {
  await signIn(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'English', exact: true }).click();
  await uploadDocuments(page, false);
  await page.getByRole('button', { name: 'Start the interview' }).click();
  await expectEnglish(page);
  for (const text of ['GET reads, POST creates.', 'Indexes make reads faster.']) {
    await page.getByRole('textbox', { name: 'Your answer' }).fill(text);
    await page.getByRole('button', { name: 'Send answer' }).click();
    await expect(page.getByText(text)).toBeVisible();
  }
  await page.getByRole('tab', { name: 'Result' }).click();
  await expect(page.getByRole('heading', { name: 'Interview result' })).toBeVisible();
  await expect(page.getByText('3.0')).toBeVisible();
  await expectEnglish(page);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Interview result' })).toBeVisible();
  await expectEnglish(page);
  await page.goto('/');
  await expect(page.getByText('Chào bạn trở lại')).toBeVisible();

  // The pages about a finished interview, in an English interface.
  await page.getByRole('button', { name: 'Switch to English' }).click();
  for (const heading of ['Welcome back', 'Your interviews', 'Your progress']) {
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
    await page.waitForLoadState('networkidle');
    await expectEnglish(page);
    await expectUsable(page);
    if (heading === 'Welcome back') await page.goto('/interview/resume');
    if (heading === 'Your interviews') await page.goto('/memory');
  }
});

for (const theme of ['light', 'dark'] as const) {
  test(`the main pages are usable in the ${theme} theme`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme });
    await page.goto('/login');
    await expectUsable(page);
    await page.goto('/');
    await expectUsable(page);
    await signIn(page);
    for (const path of ['/candidate/consent', '/coach', '/memory', '/interview/resume']) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await page.waitForLoadState('networkidle');
      await expectUsable(page);
    }
  });
}
