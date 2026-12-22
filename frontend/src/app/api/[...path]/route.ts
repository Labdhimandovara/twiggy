import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = (
  process.env.BACKEND_INTERNAL_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://localhost:8000"
)
  .trim()
  .replace(/\/$/, "");

async function proxyRequest(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const { path } = await context.params;
  const targetUrl = `${BACKEND_URL}/api/${path.join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  const forwardHeaders = ["cookie", "authorization", "content-type", "x-csrf-token"];
  for (const h of forwardHeaders) {
    const val = request.headers.get(h);
    if (val) {
      headers.set(h, val);
    }
  }

  const method = request.method.toUpperCase();
  const body =
    method === "GET" || method === "HEAD" ? undefined : await request.arrayBuffer();

  const upstream = await fetch(targetUrl, {
    method,
    headers,
    body,
    cache: "no-store",
    redirect: "manual",
  });

  const resHeaders = new Headers();
  const contentType = upstream.headers.get("content-type");
  if (contentType) {
    resHeaders.set("content-type", contentType);
  }

  // Forward all Set-Cookie headers cleanly across same-origin Next.js proxy
  const setCookies =
    typeof upstream.headers.getSetCookie === "function"
      ? upstream.headers.getSetCookie()
      : [];
  for (const sc of setCookies) {
    resHeaders.append("set-cookie", sc);
  }
  if (setCookies.length === 0) {
    const single = upstream.headers.get("set-cookie");
    if (single) {
      resHeaders.append("set-cookie", single);
    }
  }

  if (contentType && contentType.includes("text/event-stream") && upstream.body) {
    resHeaders.set("cache-control", "no-cache, no-transform");
    resHeaders.set("connection", "keep-alive");
    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers: resHeaders,
    });
  }

  const responseBody = await upstream.arrayBuffer();
  return new NextResponse(responseBody, {
    status: upstream.status,
    headers: resHeaders,
  });
}

export const GET = proxyRequest;
export const POST = proxyRequest;
export const PUT = proxyRequest;
export const DELETE = proxyRequest;
export const PATCH = proxyRequest;
