import { expect, test, type Page } from '@playwright/test';
import { expectUsable, signIn, uploadDocuments } from './steps';
import { fakeGoogle, fakeMicrophone, status } from './voice';

const editor = (page: Page) => page.getByRole('textbox', { name: 'Khung viết code' });
const interviewer = (page: Page) => page.getByTestId('interviewer');

async function join(page: Page) {
  await page.goto('/');
  await page.getByRole('button', { name: 'Live code', exact: true }).click();
  await uploadDocuments(page, false);
  await page.getByRole('button', { name: 'Đồng ý và bật micro' }).click();
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();
  await expect(interviewer(page)).toContainText('Bạn đọc đề');
}

/** Talks through the first two steps, so that the code can be written. */
async function reachTheCode(page: Page, google: Awaited<ReturnType<typeof fakeGoogle>>) {
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  google.hear('Danh sách có thể rỗng không ạ?', true);
  await expect(interviewer(page)).toContainText('Bạn định giải thế nào?');
  await expect(
    page.getByRole('listitem').filter({ hasText: /^Danh sách có thể rỗng\.$/ }),
  ).toBeVisible();
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  google.hear('Mình đi một lượt và nhớ các mã đã gặp.', true);
  await expect(interviewer(page)).toContainText('Bạn viết code đi nhé');
  await expect(status(page, 'Đang nghe, cứ nói khi viết')).toBeVisible();
}

test('live coding goes from the problem to the result by voice and code', async ({
  page,
  isMobile,
}) => {
  test.slow(); // The silences after which something is sent are real.
  await fakeMicrophone(page);
  const google = await fakeGoogle(page);
  await signIn(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'Live code', exact: true }).click();
  await expect(page.getByText('Giải một bài toán bằng Python')).toBeVisible();
  await expect(page.getByRole('button', { name: '45 phút' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expectUsable(page);
  await uploadDocuments(page, false);
  await expect(page.getByText('Đề cố ý thiếu vài thông tin')).toBeVisible();
  await expect(page.getByText('Gõ chữ', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Bắt đầu phỏng vấn' })).toHaveCount(0);
  await expectUsable(page);
  await page.getByRole('button', { name: 'Đồng ý và bật micro' }).click();
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();

  await expect(page.getByRole('heading', { name: 'Khách trả tiền nhiều lần' })).toBeVisible();
  await expect.poll(() => google.read[0]).toContain('Bạn đọc đề');
  await expect(page.getByRole('textbox', { name: 'Câu trả lời' })).toHaveCount(0);
  await reachTheCode(page, google);
  await expectUsable(page);

  await editor(page).click();
  await page.keyboard.press('Control+a');
  // An on-screen keyboard sends text instead of keys, and the editor indents only after a key.
  if (isMobile) await page.keyboard.insertText('def repeated(ids):\n    return [4]');
  else await page.keyboard.type('def repeated(ids):\nreturn [4]');
  await expect(editor(page)).toContainText('    return [4]');

  // Thoughts are kept without an answer; words that follow are a new thought.
  const spoken = google.read.length;
  const thought = page.waitForRequest((request) => request.url().endsWith('/live'));
  google.hear('Chỗ này mình trả về luôn.', true);
  expect((await thought).postDataJSON()).toMatchObject({
    event: 'say',
    text: 'Chỗ này mình trả về luôn.',
    asked: false,
    code: 'def repeated(ids):\n    return [4]',
  });
  await expect(page.getByTestId('caption')).toContainText('Bạn vừa viết vừa nói');
  const second = page.waitForRequest((request) => request.url().endsWith('/live'));
  google.hear('Rồi mình thử với ví dụ.', true);
  expect((await second).postDataJSON().text).toBe('Rồi mình thử với ví dụ.');
  await expect(status(page, 'Đang nghe, cứ nói khi viết')).toBeVisible();
  expect(google.read, 'the interviewer stays silent').toHaveLength(spoken);

  // A question is answered, and the line it is about is marked.
  await page.getByRole('button', { name: 'Hỏi AI' }).click();
  google.hear('Trả về như vậy được không ạ?', true);
  await expect(interviewer(page)).toContainText('Bạn xem lại dòng 2 nhé.');
  await expect(page.locator('.cm-mentioned')).toHaveText('    return [4]');
  await expect(status(page, 'Đang nghe, cứ nói khi viết')).toBeVisible();

  await editor(page).click();
  await page.keyboard.press('Control+Enter');
  await expect(page.getByRole('heading', { name: 'Kết quả chạy' })).toBeVisible();
  await expect(page.locator('pre', { hasText: /^\[4\]\s*$/ })).toBeVisible();
  await expect(editor(page), 'the shortcut adds no line').toHaveText(/return \[4\]$/);
  await expectUsable(page);

  await page.getByRole('button', { name: 'Viết xong' }).click();
  await expect(interviewer(page)).toContainText('Bạn sẽ thử những đầu vào nào?');
  await expect(page.getByRole('button', { name: 'Hỏi AI' })).toHaveCount(0);
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  google.hear('Danh sách rỗng và một mã lặp ba lần.', true);

  await page.getByRole('tab', { name: 'Kết quả' }).click();
  await expect(page.getByRole('heading', { name: /Kết quả phỏng vấn\s*Live code/ })).toBeVisible();
  await expect(page.getByText('Qua 9/12 test ẩn.')).toBeVisible();
  await expect(page.getByText('chưa tự nêu trường hợp nào')).toBeVisible();
  await expect(page.getByText('Mỗi mã chỉ trả về một lần.')).toBeVisible();
  await expect(page.getByText('Hiểu đề 2 phút · Viết code 15 phút')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Luyện điểm yếu' })).toHaveCount(0);
  await expectUsable(page);

  await page.goto('/');
  await expect(page.getByText('Backend Engineer · Live code')).toBeVisible();
  await page.goto('/memory');
  await expect(page.getByText('Hiểu đề và cách giải')).toBeVisible();
  await expectUsable(page);
});

test('the clock stops without a call, and the code survives', async ({ page }) => {
  test.slow();
  await fakeMicrophone(page);
  const google = await fakeGoogle(page);
  await signIn(page);
  await join(page);
  await reachTheCode(page, google);
  await editor(page).click();
  await page.keyboard.press('Control+End');
  await page.keyboard.type('# của mình');

  // The microphone is pulled out: the clock stops by itself, and going on joins the call again.
  const saved = page.waitForRequest((request) => request.url().endsWith('/live'));
  await page.evaluate(() => {
    const [track] = (window as unknown as { mic: MediaStream }).mic.getTracks();
    track.stop();
    track.dispatchEvent(new Event('ended'));
  });
  await expect(page.getByRole('heading', { name: 'Đang tạm dừng' })).toBeVisible({ timeout: 8000 });
  await expect(page.getByRole('dialog').getByText('Micro vừa bị ngắt.')).toBeVisible();
  expect((await saved).postDataJSON()).toMatchObject({ event: 'save' });
  expect((await saved).postDataJSON().code).toContain('# của mình');
  await page.getByRole('button', { name: 'Tiếp tục', exact: true }).click();
  await expect(status(page, 'Đang nghe, cứ nói khi viết')).toBeVisible();
  await expect(editor(page)).toContainText('# của mình');

  // A reload has no call either, until the candidate goes on with a click.
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Đang tạm dừng' })).toBeVisible({
    timeout: 10_000,
  });
  await page.getByRole('button', { name: 'Tiếp tục', exact: true }).click();
  await expect(editor(page)).toContainText('# của mình');
  await expect(status(page, 'Đang nghe, cứ nói khi viết')).toBeVisible();

  await page.getByRole('button', { name: 'Kết thúc sớm' }).click();
  await expect(page.getByText('Code và những gì bạn đã nói')).toBeVisible();
  await page.getByRole('button', { name: 'Kết thúc và chấm điểm' }).click();
  await expect(page.getByText('Bốn mặt được chấm')).toBeVisible({ timeout: 20_000 });
});
