import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

export function middleware(request: NextRequest) {
  const response = NextResponse.next();
  response.headers.delete('server');
  response.headers.delete('x-powered-by');
  return response;
}
