"use client";

import { useEffect, useState, type FormEvent } from "react";

import { Button, Input, Label, Skeleton, Spinner } from "@/components/ui";

type Status = { connected: boolean; handle: string | null };

/** Connects the account that publishes drafts. Uses an app password, never the account password. */
export function BlueskyForm() {
  const [status, setStatus] = useState<Status | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetch("/api/bluesky")
      .then((r) => r.json())
      .then((s: Status) => active && setStatus(s))
      .catch(() => active && setStatus({ connected: false, handle: null }));
    return () => {
      active = false;
    };
  }, []);

  async function connect(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    setPending(true);
    setError(null);
    try {
      const res = await fetch("/api/bluesky", {
        method: "PUT",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ identifier: data.get("identifier"), appPassword: data.get("appPassword") }),
      });
      const json = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(json.error ?? "Could not connect. Please try again.");
      setStatus({ connected: true, handle: json.handle });
      form.reset();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setPending(false);
    }
  }

  async function disconnect() {
    setPending(true);
    setError(null);
    try {
      const res = await fetch("/api/bluesky", { method: "DELETE" });
      if (!res.ok) throw new Error("Could not disconnect. Please try again.");
      setStatus({ connected: false, handle: null });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setPending(false);
    }
  }

  if (status === null) return <Skeleton className="h-24" />;

  if (status.connected) {
    return (
      <div className="space-y-4">
        <p className="text-sm">
          Connected as <strong className="font-medium">@{status.handle}</strong>.
        </p>
        <div className="flex items-center gap-3">
          <Button type="button" variant="secondary" onClick={disconnect} disabled={pending}>
            {pending && <Spinner />} Disconnect
          </Button>
          {error && <span role="alert" className="text-sm text-danger">{error}</span>}
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={connect} className="space-y-4">
      <fieldset disabled={pending} className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="bsky-identifier">Bluesky handle</Label>
          <Input id="bsky-identifier" name="identifier" placeholder="you.bsky.social" autoComplete="username" required maxLength={253} />
          <p className="text-xs leading-relaxed text-subtle">
            Your handle as shown on your Bluesky profile, for example <span className="font-mono">you.bsky.social</span>.
            Do not include the <span className="font-mono">@</span>.
          </p>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="bsky-app-password">App password</Label>
          <Input id="bsky-app-password" name="appPassword" type="password" autoComplete="off" required maxLength={64} />
          <p className="text-xs leading-relaxed text-subtle">
            This is not your Bluesky login password. In Bluesky, go to Settings, then Privacy and security, then App
            passwords, and create one. It looks like <span className="font-mono">abcd-efgh-ijkl-mnop</span>. Copy the whole
            code, including the dashes.
          </p>
        </div>
      </fieldset>
      <p className="text-xs leading-relaxed text-subtle">
        Never enter your main Bluesky password here. The app password is stored encrypted and is used only to publish
        posts you confirm.
      </p>
      <div className="flex items-center gap-3">
        <Button type="submit" variant="secondary" disabled={pending}>
          {pending && <Spinner />} Connect Bluesky
        </Button>
        {error && <span role="alert" className="text-sm text-danger">{error}</span>}
      </div>
    </form>
  );
}
