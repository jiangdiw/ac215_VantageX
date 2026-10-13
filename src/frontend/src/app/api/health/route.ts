import { NextResponse } from "next/server";

/** Liveness probe for Cloud Run / Kubernetes. */
export function GET() {
  return NextResponse.json({ status: "ok" });
}
