import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = (
  process.env.BACKEND_INTERNAL_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://localhost:8000"
)
  .trim()
  .replace(/\/$/, "");

export async function GET(request: NextRequest) {
  const upstream = await fetch(`${BACKEND_URL}/health`, {
    cache: "no-store",
    headers: {
      cookie: request.headers.get("cookie") || "",
    },
  });
  const body = await upstream.text();
  return new NextResponse(body, {
    status: upstream.status,
    headers: {
      "content-type": upstream.headers.get("content-type") || "application/json",
    },
  });
}
