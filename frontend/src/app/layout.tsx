import type { Metadata } from 'next';
import { Be_Vietnam_Pro, Bricolage_Grotesque } from 'next/font/google';
import { ThemeToggle } from '@/components/ThemeToggle';
import { LanguageProvider } from '@/lib/i18n';
import { getMessages, getT } from '@/lib/i18n/server';
import './globals.css';

// next/font tải font lúc build và tự phục vụ, trình duyệt người dùng không gọi sang Google.
const beVietnam = Be_Vietnam_Pro({
  subsets: ['latin', 'vietnamese'],
  weight: ['400', '500', '600', '700'],
  variable: '--font-be-vietnam',
  display: 'swap',
});

const bricolage = Bricolage_Grotesque({
  subsets: ['latin', 'vietnamese'],
  variable: '--font-bricolage',
  display: 'swap',
});

export async function generateMetadata(): Promise<Metadata> {
  const t = await getT();
  return {
    title: {
      default: t('Interview Agent | Luyện phỏng vấn kỹ thuật'),
      template: '%s | Interview Agent',
    },
    description: t('Luyện phỏng vấn kỹ thuật dựa trên CV và mô tả công việc.'),
  };
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const messages = await getMessages();
  return (
    <html
      lang={messages ? 'en' : 'vi'}
      className={`${beVietnam.variable} ${bricolage.variable} h-full`}
      data-scroll-behavior="smooth"
      suppressHydrationWarning
    >
      <head>
        {/* Mặc định giao diện sáng; chỉ chuyển tối khi người dùng đã chọn. */}
        <script
          dangerouslySetInnerHTML={{
            __html:
              "try { if (localStorage.getItem('interview_agent_theme') === 'dark') document.documentElement.classList.add('dark'); } catch (_) {}",
          }}
        />
      </head>
      <body className="min-h-full flex flex-col bg-background text-foreground antialiased font-sans">
        <LanguageProvider messages={messages}>
          <div className="flex-1 flex flex-col w-full">{children}</div>
          <ThemeToggle variant="floating" />
        </LanguageProvider>
      </body>
    </html>
  );
}
