import type { Metadata } from 'next';
import { Be_Vietnam_Pro, Bricolage_Grotesque } from 'next/font/google';
import { ThemeToggle } from '@/components/ThemeToggle';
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

export const metadata: Metadata = {
  title: {
    default: 'Interview Agent | Luyện phỏng vấn kỹ thuật',
    template: '%s | Interview Agent',
  },
  description: 'Luyện phỏng vấn kỹ thuật dựa trên CV và mô tả công việc.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="vi"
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
        <div className="flex-1 flex flex-col w-full">{children}</div>
        <ThemeToggle variant="floating" />
      </body>
    </html>
  );
}
