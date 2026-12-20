'use client';

import { useT } from '@/lib/i18n';
import { FormEvent, useEffect, useState } from 'react';
import { ArrowRight, Cpu, Eye, EyeOff, KeyRound, Loader2, LockKeyhole, Mail } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';

type Mode = 'login' | 'register' | 'verify-email' | 'forgot-password';
type ForgotStep = 'request' | 'reset';

function safeNextPath(raw: string | null): string {
  return raw && raw.startsWith('/') && !raw.startsWith('//') ? raw : '/';
}

const fieldShell =
  'group mt-1.5 flex items-center rounded-xl border border-border-strong bg-background px-3 transition-[border-color,box-shadow,background-color] focus-within:border-primary focus-within:bg-surface focus-within:ring-4 focus-within:ring-focus-ring';
const fieldIcon = 'h-4 w-4 shrink-0 text-muted transition-colors group-focus-within:text-primary';
const fieldInput =
  'min-w-0 flex-1 bg-transparent px-3 py-2.5 text-base font-normal text-foreground outline-none placeholder:text-muted sm:text-sm';
const otpInput =
  'min-w-0 flex-1 bg-transparent px-3 py-2.5 text-center text-base font-semibold tracking-[0.4em] text-foreground outline-none placeholder:text-muted';
const linkButton =
  'inline-flex min-h-9 items-center rounded-full px-2 text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed';
const resendButton = `${linkButton} text-primary hover:underline disabled:text-muted disabled:no-underline`;
const backButton = `${linkButton} text-muted hover:text-foreground`;
const hint = 'text-[13px] leading-relaxed text-muted';

export default function LoginPage() {
  const t = useT();
  const [mode, setMode] = useState<Mode>('login');
  const [forgotStep, setForgotStep] = useState<ForgotStep>('request');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [otp, setOtp] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [nextPath, setNextPath] = useState('/');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    setNextPath(safeNextPath(query.get('next')));
  }, []);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const timer = window.setTimeout(() => setResendCooldown((prev) => Math.max(0, prev - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [resendCooldown]);

  const changeMode = (next: Mode) => {
    setMode(next);
    setForgotStep('request');
    setPassword('');
    setConfirmPassword('');
    setOtp('');
    setShowPassword(false);
    setMessage('');
    setError('');
  };

  const postJson = async (url: string, payload: Record<string, unknown>) => {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => null);
    return { response, data };
  };

  const handleLogin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const { response, data } = await postJson('/api/v1/auth/login', { email, password });
      if (!response.ok) {
        if (response.status === 403 && data?.code === 'EMAIL_NOT_VERIFIED') {
          setMode('verify-email');
          setPassword('');
          setOtp('');
          setMessage(
            t.server(
              data,
              'Tài khoản chưa được xác thực email. Vui lòng nhập mã OTP 6 số hoặc gửi lại mã mới.',
            ),
          );
          return;
        }
        setError(t.server(data, 'Đăng nhập thất bại.'));
        return;
      }
      window.location.href = nextPath;
    } catch {
      setError(t('Không thể kết nối máy chủ. Vui lòng thử lại.'));
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    setMessage('');
    if (password !== confirmPassword) {
      setError(t('Mật khẩu nhập lại chưa khớp.'));
      return;
    }
    setBusy(true);
    try {
      const { response, data } = await postJson('/api/v1/auth/register', { email, password });
      if (!response.ok) {
        setError(t.server(data, 'Đăng ký thất bại.'));
        return;
      }
      setMode('verify-email');
      setPassword('');
      setConfirmPassword('');
      setOtp('');
      setResendCooldown(60);
      setMessage(t.server(data, 'Đã gửi mã xác thực 6 số đến email của bạn.'));
    } catch {
      setError(t('Không thể kết nối máy chủ. Vui lòng thử lại.'));
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyEmail = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const { response, data } = await postJson('/api/v1/auth/verify-email', { email, otp });
      if (!response.ok) {
        setError(t.server(data, 'Xác thực OTP thất bại.'));
        return;
      }
      window.location.href = nextPath;
    } catch {
      setError(t('Không thể kết nối máy chủ. Vui lòng thử lại.'));
    } finally {
      setBusy(false);
    }
  };

  const handleResendOtp = async (purpose: 'verify_email' | 'reset_password') => {
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const { response, data } = await postJson('/api/v1/auth/resend-otp', { email, purpose });
      if (!response.ok) {
        setError(t.server(data, 'Không thể gửi lại mã OTP.'));
        return;
      }
      setResendCooldown(60);
      setMessage(t.server(data, 'Đã gửi lại mã OTP đến email của bạn.'));
    } catch {
      setError(t('Không thể kết nối máy chủ. Vui lòng thử lại.'));
    } finally {
      setBusy(false);
    }
  };

  const handleForgotRequest = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const { response, data } = await postJson('/api/v1/auth/forgot-password', { email });
      if (!response.ok) {
        setError(t.server(data, 'Không thể gửi yêu cầu đặt lại mật khẩu.'));
        return;
      }
      setForgotStep('reset');
      setOtp('');
      setPassword('');
      setConfirmPassword('');
      setResendCooldown(60);
      setMessage(
        t.server(data, 'Nếu email tồn tại trong hệ thống, mã OTP đặt lại mật khẩu đã được gửi.'),
      );
    } catch {
      setError(t('Không thể kết nối máy chủ. Vui lòng thử lại.'));
    } finally {
      setBusy(false);
    }
  };

  const handleResetPassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    setMessage('');
    if (password !== confirmPassword) {
      setError(t('Mật khẩu nhập lại chưa khớp.'));
      return;
    }
    setBusy(true);
    try {
      const { response, data } = await postJson('/api/v1/auth/reset-password', {
        email,
        otp,
        new_password: password,
      });
      if (!response.ok) {
        setError(t.server(data, 'Đặt lại mật khẩu thất bại.'));
        return;
      }
      setMode('login');
      setForgotStep('request');
      setOtp('');
      setPassword('');
      setConfirmPassword('');
      setMessage(
        t.server(data, 'Đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới.'),
      );
    } catch {
      setError(t('Không thể kết nối máy chủ. Vui lòng thử lại.'));
    } finally {
      setBusy(false);
    }
  };

  const heading =
    mode === 'login'
      ? t('Đăng nhập')
      : mode === 'register'
        ? t('Tạo tài khoản')
        : mode === 'verify-email'
          ? t('Xác thực email')
          : t('Quên mật khẩu');

  const passwordToggle = (
    <button
      type="button"
      onClick={() => setShowPassword((current) => !current)}
      aria-label={showPassword ? t('Ẩn mật khẩu') : t('Hiện mật khẩu')}
      className="-mr-2 flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-muted transition-colors hover:bg-item-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
    >
      {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
    </button>
  );

  const feedback = (
    <>
      {error && (
        <p
          role="alert"
          className="rounded-lg bg-error-bg px-3 py-2 text-[13px] leading-relaxed text-error"
        >
          {error}
        </p>
      )}
      {message && (
        <p
          role="status"
          className="rounded-lg border border-border-strong px-3 py-2 text-[13px] leading-relaxed text-primary"
        >
          {message}
        </p>
      )}
    </>
  );

  const submitButton = (label: string) => (
    <button type="submit" disabled={busy} className="ui-btn ui-btn-primary group w-full">
      {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
      <span>{label}</span>
      {!busy && (
        <ArrowRight
          className="h-4 w-4 transition-transform group-hover:translate-x-1"
          aria-hidden="true"
        />
      )}
    </button>
  );

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="login" />
      <main className="flex min-h-[calc(100vh-8rem)] items-center justify-center px-4 py-6">
        <section className="ui-card rise-in w-full max-w-sm p-5 sm:p-6">
          <div className="text-center">
            <span className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl border border-border-strong text-primary">
              <Cpu className="h-5 w-5" aria-hidden="true" />
            </span>
            <h1 className="mt-3 text-2xl font-bold tracking-tight">{heading}</h1>
            {nextPath.startsWith('/candidate') && (mode === 'login' || mode === 'register') && (
              <p className={`mt-1 ${hint}`}>
                {t('Đăng nhập để lưu kết quả luyện tập. Lựa chọn của bạn vẫn được giữ.')}
              </p>
            )}
          </div>

          {(mode === 'login' || mode === 'register') && (
            <div
              className="relative mt-4 grid grid-cols-2 rounded-full bg-secondary p-1"
              role="group"
              aria-label={t('Chọn biểu mẫu tài khoản')}
            >
              {/* Viên nền trượt theo biểu mẫu đang chọn. */}
              <span
                aria-hidden="true"
                className={`pointer-events-none absolute inset-y-1 left-1 w-[calc(50%-0.25rem)] rounded-full border border-border-strong bg-surface shadow-soft transition-transform duration-300 ease-out ${
                  mode === 'register' ? 'translate-x-full' : 'translate-x-0'
                }`}
              />
              {(['login', 'register'] as const).map((item) => (
                <button
                  key={item}
                  type="button"
                  disabled={busy}
                  onClick={() => changeMode(item)}
                  aria-pressed={mode === item}
                  className={`relative min-h-9 rounded-full px-3 py-1.5 text-[13px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed ${
                    mode === item ? 'text-primary' : 'text-muted hover:text-foreground'
                  }`}
                >
                  {item === 'login' ? t('Đăng nhập') : t('Đăng ký')}
                </button>
              ))}
            </div>
          )}

          {(mode === 'login' || mode === 'register') && (
            <form
              onSubmit={mode === 'login' ? handleLogin : handleRegister}
              className="mt-4 space-y-3"
            >
              <label className="block text-[13px] font-medium">
                Email
                <span className={fieldShell}>
                  <Mail className={fieldIcon} aria-hidden="true" />
                  <input
                    type="email"
                    name="email"
                    inputMode="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    placeholder="ban@gmail.com"
                    className={fieldInput}
                  />
                </span>
              </label>

              <label className="block text-[13px] font-medium">
                {t('Mật khẩu')}
                <span className={fieldShell}>
                  <LockKeyhole className={fieldIcon} aria-hidden="true" />
                  <input
                    type={showPassword ? 'text' : 'password'}
                    name="password"
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    required
                    minLength={mode === 'register' ? 8 : undefined}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder={mode === 'register' ? t('Ít nhất 8 ký tự') : t('Nhập mật khẩu')}
                    className={fieldInput}
                  />
                  {passwordToggle}
                </span>
              </label>

              {mode === 'register' && (
                <label className="rise-in block text-[13px] font-medium">
                  {t('Nhập lại mật khẩu')}
                  <span className={fieldShell}>
                    <LockKeyhole className={fieldIcon} aria-hidden="true" />
                    <input
                      type="password"
                      name="confirm-password"
                      autoComplete="new-password"
                      required
                      minLength={8}
                      value={confirmPassword}
                      onChange={(event) => setConfirmPassword(event.target.value)}
                      placeholder={t('Nhập lại mật khẩu')}
                      className={fieldInput}
                    />
                  </span>
                </label>
              )}

              {mode === 'login' && (
                <div className="-mx-2 flex justify-end">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => changeMode('forgot-password')}
                    className={`${linkButton} text-primary hover:underline`}
                  >
                    {t('Quên mật khẩu?')}
                  </button>
                </div>
              )}

              {feedback}

              {submitButton(mode === 'login' ? t('Đăng nhập') : t('Đăng ký'))}
            </form>
          )}

          {mode === 'verify-email' && (
            <form onSubmit={handleVerifyEmail} className="mt-4 space-y-3">
              <p className={`${hint} text-center`}>
                {t('Nhập mã OTP 6 chữ số đã được gửi tới')}{' '}
                <span className="break-all font-semibold text-foreground">{email}</span>.
              </p>

              <label className="block text-[13px] font-medium">
                {t('Mã OTP (6 chữ số)')}
                <span className={fieldShell}>
                  <KeyRound className={fieldIcon} aria-hidden="true" />
                  <input
                    type="text"
                    name="otp"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    pattern="[0-9]{6}"
                    maxLength={6}
                    required
                    value={otp}
                    onChange={(event) => setOtp(event.target.value.replace(/\D/g, '').slice(0, 6))}
                    placeholder="000000"
                    className={otpInput}
                  />
                </span>
              </label>

              {feedback}

              {submitButton(t('Xác thực và đăng nhập'))}

              <div className="-mx-2 flex items-center justify-between">
                <button
                  type="button"
                  disabled={busy || resendCooldown > 0}
                  onClick={() => handleResendOtp('verify_email')}
                  className={resendButton}
                >
                  {resendCooldown > 0
                    ? t('Gửi lại mã sau {0}s', resendCooldown)
                    : t('Gửi lại mã OTP')}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => changeMode('login')}
                  className={backButton}
                >
                  {t('Quay lại đăng nhập')}
                </button>
              </div>
            </form>
          )}

          {mode === 'forgot-password' && forgotStep === 'request' && (
            <form onSubmit={handleForgotRequest} className="mt-4 space-y-3">
              <p className={`${hint} text-center`}>
                {t(
                  'Nhập email đã đăng ký. Chúng tôi sẽ gửi mã OTP 6 chữ số (hiệu lực 10 phút) để đặt lại mật khẩu.',
                )}
              </p>

              <label className="block text-[13px] font-medium">
                Email
                <span className={fieldShell}>
                  <Mail className={fieldIcon} aria-hidden="true" />
                  <input
                    type="email"
                    name="email"
                    inputMode="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    placeholder="ban@gmail.com"
                    className={fieldInput}
                  />
                </span>
              </label>

              {feedback}

              {submitButton(t('Gửi mã OTP'))}

              <div className="-mx-2 flex justify-end">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => changeMode('login')}
                  className={backButton}
                >
                  {t('Quay lại đăng nhập')}
                </button>
              </div>
            </form>
          )}

          {mode === 'forgot-password' && forgotStep === 'reset' && (
            <form onSubmit={handleResetPassword} className="mt-4 space-y-3">
              <p className={`${hint} text-center`}>
                {t('Nhập mã OTP đã gửi tới')}{' '}
                <span className="break-all font-semibold text-foreground">{email}</span>{' '}
                {t('và mật khẩu mới.')}
              </p>

              <label className="block text-[13px] font-medium">
                {t('Mã OTP (6 chữ số)')}
                <span className={fieldShell}>
                  <KeyRound className={fieldIcon} aria-hidden="true" />
                  <input
                    type="text"
                    name="otp"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    pattern="[0-9]{6}"
                    maxLength={6}
                    required
                    value={otp}
                    onChange={(event) => setOtp(event.target.value.replace(/\D/g, '').slice(0, 6))}
                    placeholder="000000"
                    className={otpInput}
                  />
                </span>
              </label>

              <label className="block text-[13px] font-medium">
                {t('Mật khẩu mới')}
                <span className={fieldShell}>
                  <LockKeyhole className={fieldIcon} aria-hidden="true" />
                  <input
                    type={showPassword ? 'text' : 'password'}
                    name="new-password"
                    autoComplete="new-password"
                    required
                    minLength={8}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder={t('Ít nhất 8 ký tự')}
                    className={fieldInput}
                  />
                  {passwordToggle}
                </span>
              </label>

              <label className="block text-[13px] font-medium">
                {t('Nhập lại mật khẩu mới')}
                <span className={fieldShell}>
                  <LockKeyhole className={fieldIcon} aria-hidden="true" />
                  <input
                    type="password"
                    name="confirm-new-password"
                    autoComplete="new-password"
                    required
                    minLength={8}
                    value={confirmPassword}
                    onChange={(event) => setConfirmPassword(event.target.value)}
                    placeholder={t('Nhập lại mật khẩu mới')}
                    className={fieldInput}
                  />
                </span>
              </label>

              {feedback}

              {submitButton(t('Đặt lại mật khẩu'))}

              <div className="-mx-2 flex items-center justify-between">
                <button
                  type="button"
                  disabled={busy || resendCooldown > 0}
                  onClick={() => handleResendOtp('reset_password')}
                  className={resendButton}
                >
                  {resendCooldown > 0
                    ? t('Gửi lại mã sau {0}s', resendCooldown)
                    : t('Gửi lại mã OTP')}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => changeMode('login')}
                  className={backButton}
                >
                  {t('Quay lại đăng nhập')}
                </button>
              </div>
            </form>
          )}
        </section>
      </main>
    </div>
  );
}
