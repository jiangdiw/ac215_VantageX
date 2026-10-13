import {
  ChevronRight,
  CircleCheck,
  CreditCard,
  FileText,
  Image as ImageIcon,
  MoreHorizontal,
  Mic,
  Paperclip,
  Plus,
  Send,
  Settings,
  User,
  Zap,
} from "lucide-react";
import type { Metadata } from "next";

import { AgentMark, Badge, Button, ButtonLink, Card, Chip, Metric, PageHeader } from "@/components/ui";

import { PostTabs } from "./post-tabs";

export const metadata: Metadata = { title: "Published posts" };

// Illustrative content from the MS1 design. Real posts arrive once publishing is linked (MS3+).
const POST = {
  author: "Demo researcher",
  handle: "vantagex_demo",
  date: "Sep 27",
  text: "We removed two steps from onboarding. Activation went from 42% to 57% in our latest cohort. The lesson: get people to their first useful result sooner. Here's the before and after.",
  metrics: { Views: "8,420", Likes: "126", Replies: "18", Reposts: "24" },
};

function Steps({ icons, dark }: { icons: React.ComponentType<{ className?: string }>[]; dark?: boolean }) {
  return (
    <div className="flex items-center justify-center gap-1.5">
      {icons.map((Icon, i) => (
        <div key={i} className="flex items-center gap-1.5">
          {i > 0 && <span className="text-zinc-400">→</span>}
          <span
            className={
              dark
                ? "flex size-9 items-center justify-center rounded-md bg-zinc-900 text-white"
                : "flex size-9 items-center justify-center rounded-md bg-zinc-200 text-zinc-600"
            }
          >
            <Icon className="size-4" />
          </span>
        </div>
      ))}
    </div>
  );
}

function PostImage() {
  return (
    <div className="rounded-xl bg-zinc-100 px-6 py-8 text-zinc-900">
      <p className="text-center text-2xl font-semibold tracking-tight">Less setup. More doing.</p>
      <div className="mt-6 grid gap-6 sm:grid-cols-2 sm:divide-x sm:divide-zinc-300">
        <div className="text-center">
          <p className="mb-3 font-medium text-zinc-500">5 steps</p>
          <Steps icons={[User, FileText, Settings, CreditCard, CircleCheck]} />
        </div>
        <div className="text-center">
          <p className="mb-3 font-medium">3 steps</p>
          <Steps icons={[User, Zap, CircleCheck]} dark />
        </div>
      </div>
    </div>
  );
}

function ReviewPanel() {
  return (
    <Card className="flex flex-col p-5 xl:sticky xl:top-8 xl:max-h-[calc(100vh-4rem)]">
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-2.5">
          <AgentMark size={26} />
          <div>
            <p className="font-semibold">VantageX</p>
            <p className="text-xs text-subtle">Review this post</p>
          </div>
        </div>
        <MoreHorizontal className="size-4 text-subtle" />
      </div>
      <div className="mt-4">
        <Chip icon={<ImageIcon className="size-3.5" />}>Onboarding post · 24h</Chip>
      </div>
      <div className="mt-5 flex-1 space-y-5 overflow-y-auto text-sm leading-relaxed">
        <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-surface-3 px-3.5 py-2.5">
          What worked here, and what should I post next?
        </p>
        <div className="flex gap-2.5">
          <AgentMark size={18} />
          <div className="space-y-3">
            <p>
              The post received 18 replies. The before-and-after image makes the change easy to scan. One post is not
              enough to establish a pattern.
            </p>
            <p>A useful next test: show exactly which step you removed, using your original screenshot and notes.</p>
          </div>
        </div>
        <div>
          <p className="mb-2 text-[11px] font-medium tracking-wider text-subtle uppercase">Evidence</p>
          <div className="divide-y divide-line rounded-lg border border-line">
            {[
              { icon: FileText, label: "Published post · 24h snapshot" },
              { icon: Paperclip, label: "2 personal sources" },
            ].map(({ icon: Icon, label }) => (
              <div key={label} className="flex items-center gap-2.5 px-3 py-2.5 text-[13px] text-muted">
                <Icon className="size-4" />
                {label}
                <ChevronRight className="ml-auto size-4" />
              </div>
            ))}
          </div>
        </div>
        <p className="border-t border-line pt-4">Did the traffic source or cohort size change?</p>
      </div>
      <div className="mt-4 rounded-xl border border-line bg-surface-2 p-3">
        <p className="text-sm text-subtle">Add context or ask a follow-up…</p>
        <div className="mt-3 flex items-center gap-2 text-subtle">
          <Paperclip className="size-4" />
          <Mic className="ml-auto size-4" />
          <Button size="sm" variant="primary" disabled aria-label="Send">
            <Send className="size-3.5" />
          </Button>
        </div>
        <p className="mt-2 text-[11px] text-subtle">Agent chat arrives in MS3. This conversation is illustrative.</p>
      </div>
    </Card>
  );
}

export default function PublishedPage() {
  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
      <div className="min-w-0 space-y-5">
        <PageHeader
          title="Published posts"
          subtitle="See what resonated. Decide what to try next."
          badge={<Badge>Demo workspace</Badge>}
          action={
            <ButtonLink href="/ideas" variant="primary">
              <Plus className="size-4" /> New idea
            </ButtonLink>
          }
        />
        <PostTabs />
        <Card className="p-5">
          <div className="flex items-start gap-3">
            <span className="flex size-10 items-center justify-center rounded-full bg-surface-3 font-medium">D</span>
            <div className="min-w-0 flex-1">
              <p className="font-semibold">{POST.author}</p>
              <p className="text-sm text-subtle">
                @{POST.handle} · Published · {POST.date}
              </p>
            </div>
            <MoreHorizontal className="size-4 text-subtle" />
          </div>
          <p className="mt-4 text-[15px] leading-relaxed">{POST.text}</p>
          <div className="mt-4">
            <PostImage />
          </div>
          <div className="mt-5 grid grid-cols-2 gap-4 border-t border-line pt-4 sm:grid-cols-4">
            {Object.entries(POST.metrics).map(([label, value]) => (
              <Metric key={label} label={label} value={value} />
            ))}
          </div>
          <div className="mt-3 flex justify-between text-xs text-subtle">
            <span>Snapshot · 24 hours after publishing</span>
            <span>Illustrative post and metrics</span>
          </div>
        </Card>
        <Card className="flex flex-wrap items-center gap-3 px-5 py-3.5">
          <span className="text-sm font-medium">Based on your material</span>
          <Chip icon={<FileText className="size-3.5" />}>Onboarding screenshot</Chip>
          <Chip icon={<Mic className="size-3.5" />}>Your voice note</Chip>
        </Card>
        <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
          <div>
            <p className="text-[11px] font-medium tracking-wider text-subtle uppercase">Next experiment</p>
            <p className="mt-1 font-semibold">Explain the step you removed</p>
            <p className="mt-1 text-sm text-muted">Hypothesis: a concrete walkthrough may invite more useful replies.</p>
          </div>
          <Button variant="primary" disabled title="Arrives with drafting in MS3">
            Create follow-up
          </Button>
        </Card>
      </div>
      <ReviewPanel />
    </div>
  );
}
