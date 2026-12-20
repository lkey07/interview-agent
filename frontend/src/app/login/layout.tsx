import type { ReactNode } from 'react';
import { getT } from '@/lib/i18n/server';

export const generateMetadata = async () => ({ title: (await getT())('Đăng nhập') });

export default function Layout({ children }: { children: ReactNode }) {
  return children;
}
