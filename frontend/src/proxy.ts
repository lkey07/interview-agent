import { NextRequest, NextResponse } from 'next/server';

export function proxy(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    const nextPath = `${request.nextUrl.pathname}${request.nextUrl.search}`;
    const loginUrl = new URL('/login', request.url);
    loginUrl.searchParams.set('next', nextPath);
    return NextResponse.redirect(loginUrl);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ['/candidate/:path*', '/interview/:path*', '/memory/:path*', '/coach/:path*'],
};
