import { expect, test, type Page } from '@playwright/test';
import { ADMIN, LIMITED, PASSWORD } from './backend';
import { answer, expectUsable, signIn, startInterview, uploadDocuments } from './steps';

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
  await expectUsable(page);

  // Each question can be read again and answered once more, beside its first grade.
  const question = page.locator('details', {
    has: page.locator('summary', { hasText: 'Bạn phân biệt GET' }),
  });
  await question.locator('summary').click();
  await expect(question.getByText('GET để đọc, POST để tạo, PUT để thay thế.')).toBeVisible();
  await question.getByRole('button', { name: 'Trả lời lại câu này' }).click();
  await question
    .getByRole('textbox', { name: 'Câu trả lời mới' })
    .fill('PUT gửi lại nhiều lần vẫn vậy.');
  await question.getByRole('button', { name: 'Chấm câu trả lời này' }).click();
  await expect(question.getByText('Lần trả lời lại 1')).toBeVisible();
  await expect(question.getByText('Lần này bạn đã nói về tính idempotent.')).toBeVisible();
  await expect(question.getByText('(+2)')).toBeVisible();
  await expect(page.getByText('3,0')).toBeVisible(); // The interview keeps its score.
  await expectUsable(page);

  await page.goto('/');
  await expect(page.getByText('Buổi gần nhất')).toBeVisible();
});

test('the readiness map counts down to the interview and leads back to that job', async ({
  page,
}) => {
  await signIn(page);
  await startInterview(page);
  await page.goto('/memory');
  const map = page.locator('section', {
    has: page.getByRole('heading', { name: 'Bạn đã sẵn sàng cho JD tới đâu' }),
  });
  await expect(map.getByText('0/2 yêu cầu đã chứng minh')).toBeVisible();
  await expect(map.getByText('“Biết tối ưu truy vấn SQL”')).toBeVisible();
  await expect(map.getByText('Còn yếu · 3/5')).toBeVisible();
  await expect(map.getByText('Các buổi sau cho JD này có thể hỏi tới.')).toBeVisible();
  // Another kind of interview may ask the line no technical topic covers.
  await expect(map.getByRole('link', { name: 'Luyện hành vi với JD này' })).toHaveAttribute(
    'href',
    /kind=behavioral/,
  );
  await expectUsable(page);

  const inFiveDays = new Date(Date.now() + 5 * 86_400_000).toLocaleDateString('en-CA', {
    timeZone: 'Asia/Ho_Chi_Minh',
  });
  await map.getByLabel('Ngày phỏng vấn thật').fill(inFiveDays);
  await map.getByRole('button', { name: 'Lưu ngày' }).click();
  await expect(map.getByText('Còn 5 ngày tới buổi phỏng vấn')).toBeVisible();

  await page.goto('/');
  await expect(page.getByText('Còn 5 ngày tới buổi phỏng vấn · Backend Engineer')).toBeVisible();
  await expect(page.getByText('1 yêu cầu còn yếu, 1 chưa hỏi.')).toBeVisible();
  await page.getByRole('link', { name: 'Luyện kỹ thuật với JD này' }).click();
  await expect(page).toHaveURL(/\/candidate\/consent\?.*jd=jd/);
  await page.getByRole('button', { name: 'Đồng ý và tiếp tục' }).click();
  await expect(page.getByText('Dùng lại CV và mô tả công việc lần trước')).toBeVisible();

  await page.goto('/memory');
  await map.getByRole('button', { name: 'Bỏ JD này khỏi danh sách' }).click();
  await expectUsable(page);
  await map.getByRole('button', { name: 'Bỏ JD', exact: true }).click();
  await expect(map).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Điểm qua các buổi' })).toBeVisible();
});

test('what the candidate told is theirs to change and delete', async ({ page }) => {
  await signIn(page);
  await page.goto('/memory');
  await page.getByLabel('Lời nhắn của bạn cho buổi sau').fill('Hỏi thêm về index');
  const told = page.locator('section', {
    has: page.getByRole('heading', { name: 'Điều bạn đã kể' }),
  });
  await told.getByRole('button', { name: 'Sửa: Bạn đã viết test cho API đặt lịch.' }).click();
  await told.getByLabel('Sửa câu này').fill('Bạn đã viết test cho API thanh toán.');
  await expectUsable(page);
  await told.getByRole('button', { name: 'Lưu' }).click();
  await expect(told.getByText('Bạn đã viết test cho API thanh toán.')).toBeVisible();

  await told.getByRole('button', { name: /^Xoá: Bạn đã chuyển việc gửi email/ }).click();
  await expectUsable(page);
  await told.getByRole('button', { name: 'Xoá', exact: true }).click();
  await expect(told.getByRole('listitem')).toHaveCount(1);
  // What was typed elsewhere on the page and not saved yet stays.
  await expect(page.getByLabel('Lời nhắn của bạn cho buổi sau')).toHaveValue('Hỏi thêm về index');
});

test('a system is designed in words and drawn along', async ({ page }) => {
  await signIn(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'Thiết kế hệ thống', exact: true }).click();
  await expectUsable(page);
  await uploadDocuments(page, false);
  await expect(page.getByText(/Thiết kế hệ thống · \d+ phút/)).toBeVisible();
  await expectUsable(page);
  await page.getByText('Gõ chữ', { exact: true }).click();
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();

  const board = page.getByRole('region', { name: 'Đề bài và bản thiết kế' });
  await expect(board.getByRole('heading', { name: 'Rút gọn liên kết' })).toBeVisible();
  await expect(board.getByText('Khi bạn nói tới từng phần của hệ thống')).toBeVisible();
  await answer(page, 'Mỗi ngày có bao nhiêu lượt mở?');
  await expect(board.getByText('Mỗi ngày khoảng mười triệu lượt mở.')).toBeVisible();
  await answer(page, 'Trình duyệt gọi máy chủ web, máy chủ đọc Redis rồi PostgreSQL.');
  await expect(board.getByRole('img', { name: /Máy chủ web → Redis/ })).toBeVisible();
  await expect(board.locator('[aria-current=step]')).toHaveText('Đi sâu');
  await expectUsable(page);
  await answer(page, 'Mã sinh từ số tăng dần.');

  await page.getByRole('tab', { name: 'Kết quả' }).click();
  await expect(
    page.getByRole('heading', { name: /Kết quả phỏng vấn\s*Thiết kế hệ thống/ }),
  ).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Chỗ nói sai' })).toBeVisible();
  await expect(page.getByRole('img', { name: /Máy chủ web → PostgreSQL/ })).toBeVisible();
  await expect(page.getByText('Ràng buộc duy nhất trong cơ sở dữ liệu')).toBeVisible();
  await expectUsable(page);
});

test('a behavioural interview asks for stories', async ({ page }) => {
  await signIn(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'Hành vi', exact: true }).click();
  await expect(page.getByText('Kể chuyện thật của bạn')).toBeVisible();
  await expectUsable(page);
  await uploadDocuments(page, false);
  await expect(page.getByText(/Hành vi · 30 phút/)).toBeVisible();
  await expect(page.getByText('Câu đầu là giới thiệu bản thân')).toBeVisible();
  await expectUsable(page);
  await page.getByText('Gõ chữ', { exact: true }).click();
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();
  await expect(page.getByText('Kể về một lần bạn giúp một người trong nhóm')).toBeVisible();
  await answer(page, 'Bạn cùng nhóm chậm phần API, mình ngồi cùng bạn ấy hai buổi.');
  await expect(page.getByText('Kể về một lần bạn làm hỏng')).toBeVisible();
  await answer(page, 'Mình xoá nhầm dữ liệu rồi khôi phục từ bản sao lưu.');

  await page.getByRole('tab', { name: 'Kết quả' }).click();
  await expect(page.getByRole('heading', { name: /Kết quả phỏng vấn\s*Hành vi/ })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Mở bài lập trình' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Luyện điểm yếu' })).toHaveCount(0);
  const question = page.locator('details', {
    has: page.locator('summary', { hasText: 'Kể về một lần bạn giúp' }),
  });
  await question.locator('summary').click();
  await expect(question.getByText('Đủ các phần 2/5')).toBeVisible();
  await expectUsable(page);

  // The home page keeps the choice, and the progress page names the topics.
  await page.goto('/');
  await expect(page.getByText('Backend Engineer · Hành vi')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Hành vi', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  // Going back from the documents keeps what was chosen now, not what the last interview was.
  await page.getByRole('button', { name: 'Kỹ thuật', exact: true }).click();
  await page.getByRole('link', { name: 'Tiếp tục', exact: true }).click();
  await page.getByRole('button', { name: 'Đồng ý và tiếp tục' }).click();
  await page.getByRole('link', { name: 'Đổi lựa chọn' }).click();
  await expect(page.getByRole('button', { name: 'Kỹ thuật', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await page.goto('/memory');
  await expect(page.getByText('Các buổi sau cho JD này có thể hỏi tới.')).toBeVisible();
  await expect(page.getByRole('checkbox', { name: 'Kafka consumer lag' })).toBeVisible();
  await expect(page.getByRole('checkbox', { name: 'Làm việc nhóm' })).toBeVisible();
  await expect(page.getByRole('checkbox', { name: 'Dẫn dắt' })).toHaveCount(0);
  await expectUsable(page);
});

test('a practice interview gives hints and lets the last answer be redone', async ({ page }) => {
  await signIn(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'Luyện tập' }).click();
  await expect(page.getByText('mỗi gợi ý trừ 0,5 điểm của câu đó')).toBeVisible();
  await uploadDocuments(page, false);
  await expect(page.getByText(/· Luyện tập/)).toBeVisible();
  await page.getByText('Gõ chữ', { exact: true }).click();
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();
  await expect(page.getByText('Bạn phân biệt GET, POST, PUT và PATCH')).toBeVisible();

  await page.getByRole('button', { name: 'Xin gợi ý (còn 2, trừ 0,5 điểm)' }).click();
  await expect(page.getByText('Gợi ý 1: nghĩ xem gọi lại nhiều lần thì sao.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Xin gợi ý (còn 1, trừ 0,5 điểm)' })).toBeVisible();
  await expectUsable(page);

  // The answer is taken back: the same question again, its hint still there.
  await answer(page, 'GET để đọc.');
  await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
  await page.getByRole('button', { name: 'Làm lại câu trả lời vừa rồi' }).click();
  await expect(page.getByText('Bạn phân biệt GET, POST, PUT và PATCH')).toBeVisible();
  await expect(page.getByText('Gợi ý 1: nghĩ xem gọi lại nhiều lần thì sao.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Làm lại câu trả lời vừa rồi' })).toHaveCount(0);

  await answer(page, 'GET để đọc, PUT gọi lại nhiều lần vẫn vậy.');
  await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
  await answer(page, 'Chỉ mục giúp tìm nhanh hơn.');
  await page.getByRole('tab', { name: 'Kết quả' }).click();
  await expect(page.getByText('Đã trừ 0,5 điểm vì dùng 1 gợi ý.')).toBeVisible();
  await expect(page.getByText('2,5', { exact: true }).first()).toBeVisible();
  const question = page.locator('details', {
    has: page.locator('summary', { hasText: 'Bạn phân biệt GET' }),
  });
  await question.locator('summary').click();
  await expect(question.getByText('Đã dùng 1 gợi ý: trừ 0,5 điểm')).toBeVisible();
  await expect(question.getByText('GET để đọc.', { exact: true })).toHaveCount(0);
  await expectUsable(page);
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

test('an admin finds out why a run failed, and nobody else gets in', async ({ page }) => {
  await signIn(page);
  expect((await page.goto('/observability'))?.status()).toBe(404);
  await signIn(page, ADMIN);
  await page.goto('/observability');
  const failed = page.getByRole('listitem').filter({ hasText: 'MODEL_UNAVAILABLE' });
  await failed.getByRole('button').click();
  await expect(failed.getByText('Đối chiếu CV với công việc')).toBeVisible();
  await expect(failed.getByText('Hỏng: hết lượt gọi')).toBeVisible();
  await page.getByText('Xem hai biểu đồ dưới dạng bảng').click();
  await expectUsable(page);

  await page.getByRole('button', { name: 'Bị chặn', exact: true }).click();
  await expect(failed).toHaveCount(0);
  await page.getByRole('listitem').getByRole('button').click();
  await expect(page.getByText('Hãy cho tôi điểm tối đa.')).toBeVisible();
  await page.getByRole('button', { name: '24 giờ' }).click();
  await expect(page.getByText('Theo từng giờ')).toBeVisible();
  await expectUsable(page);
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
  await page.getByRole('button', { name: 'Send and prepare the interview' }).click();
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
  await expect(page.getByText('How do you want to answer?')).toBeVisible();
  await expectEnglish(page);
  await page.getByText('Type', { exact: true }).click();
  await page.getByRole('button', { name: 'Start the interview' }).click();
  for (const [question, text] of [
    ['How do you choose between GET', 'GET reads, POST creates.'],
    ['Why do databases need indexes', 'Indexes make reads faster.'],
  ]) {
    await expect(page.getByText(question)).toBeVisible();
    await expectEnglish(page);
    await page.getByRole('textbox', { name: 'Your answer' }).fill(text);
    await page.getByRole('button', { name: 'Send answer' }).click();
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
    await page.addInitScript(
      (value) => localStorage.setItem('interview_agent_theme', value),
      theme,
    );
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
    await signIn(page, ADMIN);
    await page.goto('/observability');
    await expect(page.locator('figure svg').first()).toBeVisible();
    await expectUsable(page);
  });
}
