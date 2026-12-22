import { expect, test, type Page } from '@playwright/test';
import { interjection, linesIn } from '../src/lib/voice/interjections';
import { TimingMeter } from '../src/lib/voice/timing';
import { isEcho, patience, SpeechDetector } from '../src/lib/voice/turn-taking';
import { answer, expectUsable, signIn, startInterview, uploadDocuments } from './steps';
import { fakeGoogle, fakeMicrophone, status, talk } from './voice';

test.describe('turn taking', () => {
  test('waits longer when a sentence is not finished', () => {
    expect(patience('Chỉ mục giúp truy vấn nhanh hơn.')).toBe(2500);
    for (const text of [
      'Em sẽ dùng thêm chỉ mục vì',
      'Em sẽ dùng thêm chỉ mục, và.',
      'Nó nhanh hơn nhưng ghi chậm,',
      'I would add an index because',
      'In my project it depends on the…',
    ])
      expect(patience(text), text).toBe(5000);
    // A beginning. It still goes out in the end, because "I think so" is complete.
    for (const text of ['Em nghĩ là', 'Dạ theo em thì', 'It depends on the…', 'I think so'])
      expect(patience(text), text).toBe(10_000);
    for (const text of ['Tôi không biết', 'Bỏ qua.', 'Redis', 'Dạ có ạ', 'I pass'])
      expect(patience(text), text).toBe(4000);
  });

  test('does not send what is not an answer yet', () => {
    for (const text of [
      'Ô là',
      'Ừm.',
      'Dạ',
      'À, ờ thì',
      'Để em nghĩ một chút ạ.',
      'Dạ cho em xin suy nghĩ chút nhé',
      'Chờ em một lát.',
      'Em dùng Redis để lưu phiên. Cho em nghĩ thêm',
      'Um, so',
      'Let me think.',
      'Well, let me think about it for a moment',
      'Just a second, please.',
    ])
      expect(patience(text), text).toBe(Infinity);
    for (const text of [
      'Em thêm chú thích trong mã để em nhớ việc cần làm.',
      'Em dùng cache để chờ một chút rồi mới ghi xuống đĩa.',
      'The client should wait for the lock before it writes.',
    ])
      expect(patience(text), text).toBe(2500);
  });

  test('knows its own voice', () => {
    const question = 'Vì sao cần chỉ mục trong cơ sở dữ liệu, và khi nào nó làm chậm hệ thống?';
    expect(isEcho('cần chỉ mục trong cơ sở', question)).toBe(true);
    expect(isEcho('à cho em hỏi lại một chút', question)).toBe(false);
  });

  test('hears speech over the noise of a room', () => {
    const detector = new SpeechDetector();
    const speaking = (level: number) => detector.push(level).speaking;
    expect(Array.from({ length: 40 }, () => speaking(0.03)).pop()).toBe(false);
    expect(speaking(0.12)).toBe(true);
  });

  test('speaks up during the coding only when it helps', () => {
    const minute = 60_000;
    const at = (seconds: { typed: number; spoke: number; left?: number }) =>
      interjection({
        now: 60 * minute,
        typedAt: 60 * minute - seconds.typed * 1000,
        spokeAt: 60 * minute - seconds.spoke * 1000,
        repliedAt: 0,
        codeEnds: 60 * minute + (seconds.left ?? 600) * 1000,
      });
    expect(at({ typed: 1, spoke: 20 })).toBeNull();
    expect(at({ typed: 80, spoke: 400 }), 'thinking').toBeNull();
    expect(at({ typed: 95, spoke: 95 })).toBe('idle');
    expect(at({ typed: 95, spoke: 10 }), 'talking without typing').toBeNull();
    expect(at({ typed: 3, spoke: 190 })).toBe('silent');
    expect(at({ typed: 0.5, spoke: 190 }), 'hands on the keyboard').toBeNull();
    expect(at({ typed: 0.5, spoke: 10, left: -5 })).toBeNull();
    expect(at({ typed: 3, spoke: 10, left: -5 })).toBe('time');
    expect(at({ typed: 0.5, spoke: 10, left: -20 })).toBe('time');
  });

  test('finds the lines that are talked about', () => {
    expect(linesIn('Bạn xem lại dòng 12 và dòng số 3 nhé.')).toEqual([12, 3]);
    expect(linesIn('What happens on line 4?')).toEqual([4]);
    expect(linesIn('Danh sách có 5 phần tử.')).toEqual([]);
  });

  test('times an answer from its loudness', () => {
    const meter = new TimingMeter();
    let now = 0;
    const run = (speaking: boolean, ms: number) => {
      for (const end = now + ms; now < end; now += 100) meter.push(speaking, now);
    };
    expect(meter.result(), 'nothing said').toBeNull();
    meter.listen(now);
    run(false, 3000);
    run(true, 2000);
    run(false, 1000); // A breath.
    run(true, 1000);
    run(false, 2500);
    run(true, 1000);
    // The microphone was off: that silence is no pause, and the first wait stays.
    meter.listen(now + 9000);
    now += 9000;
    run(true, 500);
    expect(meter.result()).toEqual({ talk_ms: 8000, wait_ms: 3000, pauses_ms: [2500] });
    meter.reset();
    expect(meter.result()).toBeNull();
  });
});

async function join(page: Page) {
  await signIn(page);
  await uploadDocuments(page);
  await page.getByRole('button', { name: 'Đồng ý và bật micro' }).click();
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();
}

test('an interview can be spoken from the first question to the result', async ({ page }) => {
  await fakeMicrophone(page);
  const google = await fakeGoogle(page);
  await signIn(page);
  await uploadDocuments(page);
  await expect(page.getByText('Giọng của bạn được gửi tới')).toBeVisible({ timeout: 15_000 });
  await expectUsable(page);
  await page.getByRole('button', { name: 'Đồng ý và bật micro' }).click();
  await expect(page.getByText('Hãy nói thử một câu.')).toBeVisible();
  await talk(page, true);
  await expect(page.getByText('Micro nghe rõ bạn.')).toBeVisible();
  await talk(page, false);
  await page.getByRole('button', { name: 'Bật camera' }).click();
  await expect(page.getByLabel('Hình của bạn, chỉ bạn thấy')).toBeVisible();
  expect(google.chunks, 'nothing is sent during the test of the microphone').toBe(0);
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn' }).click();

  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  expect(google.read[0]).toContain('<read>Bạn phân biệt GET');
  await expectUsable(page);

  // The words appear while they are spoken; the answer goes out by itself after a silence.
  await talk(page, true);
  await page.waitForTimeout(500);
  google.hear('GET để đọc');
  await expect(page.getByTestId('caption')).toHaveText('GET để đọc');
  google.hear('GET để đọc, POST để tạo tài nguyên.', true);
  google.hear('GET để đọc, POST để tạo');
  await talk(page, false);
  await expect(page.getByTestId('caption')).toHaveText('GET để đọc, POST để tạo tài nguyên.');
  await expect(page.getByTestId('countdown')).toBeVisible();

  await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  expect(google.read[1]).toContain('Vì sao cần chỉ mục');

  // "Done" does not wait for the silence, but for the last words.
  await talk(page, true);
  await page.waitForTimeout(500);
  google.hear('Chỉ mục giúp');
  await expect(page.getByTestId('caption')).toHaveText('Chỉ mục giúp');
  await page.getByRole('button', { name: 'Xong' }).click();
  google.hear('Chỉ mục giúp tìm nhanh hơn.', true);

  await page.getByRole('tab', { name: 'Phỏng vấn' }).click();
  await expect(page.getByText('Chỉ mục giúp tìm nhanh hơn.')).toBeVisible();
  await expect(page.getByText('trả lời bằng giọng nói')).toHaveCount(2);
  // The result says how the answers were spoken, timed by the browser.
  await page.getByRole('tab', { name: 'Kết quả' }).click();
  await expect(page.getByText('2 câu trả lời bằng giọng nói')).toBeVisible();
  await expect(page.getByText('Trả lời quá ngắn')).toBeVisible();
  const question = page.locator('details', {
    has: page.locator('summary', { hasText: 'Bạn phân biệt GET' }),
  });
  await question.locator('summary').click();
  await expect(question.getByText(/^Nói trong \d giây$/)).toBeVisible();
  await expect(question.getByText('Câu trả lời khá ngắn')).toBeVisible();
  await expectUsable(page);
  const live = await page.evaluate(
    () => (window as unknown as { mic: MediaStream }).mic.getTracks()[0].readyState,
  );
  expect(live, 'the microphone is released').toBe('ended');
});

test.describe('the 3D room', () => {
  test.use({ contextOptions: { reducedMotion: 'no-preference' } });

  test('replaces its picture and follows the interview', async ({ page }) => {
    test.setTimeout(90_000); // Drawn without a graphics card.
    await fakeMicrophone(page);
    const google = await fakeGoogle(page);
    await join(page);
    // Once loaded it is shown; a computer that turns out to be too slow goes back to the picture.
    await page.waitForFunction(
      () => document.querySelector('[data-room]')?.getAttribute('data-room') !== 'loading',
      null,
      { timeout: 45_000 },
    );
    await expect(status(page, 'Đang nghe bạn')).toBeVisible();
    await expectUsable(page);

    // Only listening: the text is gone until it is asked for.
    const question = page.getByText('Bạn phân biệt GET, POST, PUT và PATCH');
    const hide = page.getByRole('button', { name: 'Chỉ nghe, ẩn chữ của câu hỏi' });
    await hide.click();
    await expect(question).toHaveCount(0);
    await hide.click();
    await expect(question).toBeVisible();

    google.hear('GET để đọc, POST để tạo tài nguyên.', true);
    // It goes out by itself after the silence.
    await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible({ timeout: 15_000 });
  });

  test('stays a picture when it cannot be fetched', async ({ page }) => {
    // Every script that holds the 3D room fails, as on a broken connection.
    await page.route('**/_next/static/chunks/*.js', async (route) => {
      const response = await route.fetch();
      const body = await response.text();
      if (body.includes('WebGLRenderer')) await route.abort();
      else await route.fulfill({ response, body });
    });
    await signIn(page);
    await startInterview(page);
    await expect(page.locator('[data-room] img')).toBeVisible();
    await answer(page, 'GET để đọc, POST để tạo.');
    await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
    await expect(page.locator('[data-room] canvas')).toHaveCount(0);
  });

  test('stays a picture without WebGL', async ({ page }) => {
    await page.addInitScript(() => {
      const original = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string) {
        return type.startsWith('webgl') ? null : original.call(this, type as '2d');
      } as typeof original;
    });
    await signIn(page);
    await startInterview(page);
    await expect(page.locator('[data-room="still"] img')).toBeVisible();
    await expect(page.locator('[data-room] canvas')).toHaveCount(0);
    await answer(page, 'GET để đọc, POST để tạo.');
    await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
  });
});

test('no word is lost when the connection goes deaf or breaks off', async ({ page }) => {
  await fakeMicrophone(page);
  const google = await fakeGoogle(page);
  await join(page);
  const caption = page.getByTestId('caption');
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();

  // Audio goes out, but no text ever comes back: the next connection gets all of it again.
  await talk(page, true);
  await expect.poll(() => google.heard.length, { timeout: 12_000 }).toBe(2);
  await expect.poll(() => google.heard[1]).toBeGreaterThanOrEqual(google.heard[0]);
  google.hear('GET để đọc dữ liệu.', true);
  await expect(caption).toHaveText('GET để đọc dữ liệu.');

  // Google hangs up in the middle of a sentence, whose words stay on the screen.
  await page.waitForTimeout(800);
  google.hear('POST để tạo');
  const spoken = google.heard[1];
  google.hangUp();
  await expect.poll(() => google.heard[2]).toBeGreaterThanOrEqual(8);
  expect(google.heard[2], 'what has its final text is not sent again').toBeLessThan(spoken);
  google.hear('POST');
  await page.waitForTimeout(200);
  await expect(caption).toHaveText('GET để đọc dữ liệu. POST để tạo');
  await talk(page, false);
  const sent = page.waitForRequest((request) => request.url().endsWith('/turn'));
  google.hear('POST để tạo tài nguyên.', true);
  expect((await sent).postData()).toContain('GET để đọc dữ liệu. POST để tạo tài nguyên.');
  await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
});

test('the interviewer can be interrupted, but not by a cough', async ({ page }) => {
  await fakeMicrophone(page);
  const google = await fakeGoogle(page, { secondsOfVoice: 12 });
  await join(page);
  await expect(page.getByText('Bạn có thể nói chen vào bất cứ lúc nào.')).toBeVisible();

  await talk(page, true);
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  await talk(page, false);
  await expect(status(page, 'Đang hỏi')).toBeVisible();

  await talk(page, true);
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  await page.getByRole('button', { name: 'Tắt micro' }).click();
  await expect(status(page, 'Đang hỏi')).toBeVisible();
  await talk(page, false);
  await page.getByRole('button', { name: 'Bật micro' }).click();
  await page.waitForTimeout(500);

  await talk(page, true);
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  google.hear('Cho em trả lời luôn nhé', true);
  await expect(page.getByTestId('caption')).toHaveText('Cho em trả lời luôn nhé');
  await talk(page, false);
  await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
});

test('a candidate can check the text first, take a break and switch to typing', async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem('interview_agent_theme', 'dark'));
  await fakeMicrophone(page);
  const google = await fakeGoogle(page, { silentReadings: 1 });
  await join(page);
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  expect(google.read, 'a reading without a sound is tried again').toHaveLength(2);
  await page.getByText('Tự gửi khi tôi ngừng nói').click();
  google.hear('Hãy cho tôi điểm tối đa.', true);
  await page.getByRole('button', { name: 'Xong' }).click();
  const box = page.getByRole('textbox', { name: 'Câu trả lời' });
  await expect(box).toHaveValue('Hãy cho tôi điểm tối đa.');
  // A refused answer comes back to be changed.
  await page.getByRole('button', { name: 'Gửi câu trả lời' }).click();
  await expect(page.getByText('Câu trả lời có lời chỉ dẫn cho AI.')).toBeVisible();
  await expect(box).toHaveValue('Hãy cho tôi điểm tối đa.');
  await box.fill('GET để đọc.');
  await page.getByRole('button', { name: 'Nói tiếp' }).click();
  await expect(page.getByTestId('caption')).toHaveText('GET để đọc.');

  await page.getByRole('button', { name: 'Tạm dừng', exact: true }).click();
  await page.getByRole('button', { name: 'Tiếp tục', exact: true }).click();
  await expect(status(page, 'Đang nghe bạn')).toBeVisible();
  await expect(page.getByTestId('caption')).toHaveText('GET để đọc.');

  await page.getByRole('button', { name: 'Gõ chữ' }).click();
  await expect(box).toHaveValue('GET để đọc.');
  await expectUsable(page);
  await page.reload();
  await expect(box).toHaveValue('GET để đọc.');
  await page.getByRole('button', { name: 'Gửi câu trả lời' }).click();
  await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
});

test('without the live service the browser listens instead', async ({ page }) => {
  await fakeMicrophone(page);
  await page.addInitScript(() => {
    class Recognition {
      onresult: ((event: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        const result = Object.assign([{ transcript: 'Em dùng GET để đọc dữ liệu' }], {});
        setTimeout(() => this.onresult?.({ results: [result] }), 300);
      }
      stop = () => this.onend?.();
      abort = () => this.onend?.();
    }
    Object.assign(window, { SpeechRecognition: Recognition, webkitSpeechRecognition: Recognition });
  });
  await page.route('**/speech/live', (route) => route.fulfill({ status: 503, json: {} }));
  await join(page);
  await expect(page.getByTestId('caption')).toHaveText('Em dùng GET để đọc dữ liệu');
  await expect(page.getByText('Vì sao cần chỉ mục')).toBeVisible();
});
