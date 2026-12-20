import type { ReactNode } from 'react';
import { getT } from '@/lib/i18n/server';

export const generateMetadata = async () => ({ title: (await getT())('Chuẩn bị phỏng vấn') });

export default function Layout({ children }: { children: ReactNode }) {
  return children;
}
