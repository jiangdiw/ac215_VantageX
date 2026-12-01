/**
 * Test helper: render a server component tree (async components and Suspense included) to static HTML with
 * React's prerender, and mount it in the jsdom document so Testing Library queries work on it.
 *
 * React may stream a resolved Suspense boundary as a hidden segment (<div hidden id="S:n">) plus an inline script
 * that swaps it in for the fallback (<template id="B:n">fallback<!--/$-->). jsdom does not run those scripts here,
 * so `reveal` performs the same swap, giving the HTML a browser would show once everything has loaded.
 */
import type { ReactNode } from "react";
import { prerender } from "react-dom/static";

/** Replaces each Suspense fallback with its completed hidden segment, like React's $RC script does. */
function reveal(root: HTMLElement): void {
  for (;;) {
    const segment = root.querySelector<HTMLElement>("div[hidden][id^='S:']");
    if (!segment) break;
    const marker = root.querySelector(`template[id='B:${segment.id.slice(2)}']`);
    if (!marker) {
      segment.remove();
      continue;
    }
    const parent = marker.parentNode!;
    let node: ChildNode | null = marker;
    let depth = 0;
    // Remove the template and fallback up to the boundary's closing <!--/$--> comment (skipping nested boundaries).
    while (node) {
      if (node.nodeType === Node.COMMENT_NODE) {
        const data = (node as Comment).data;
        if (data === "/$" || data === "/&") {
          if (depth === 0) break;
          depth--;
        } else if (["$", "$?", "$~", "$!", "&"].includes(data)) depth++;
      }
      const next: ChildNode | null = node.nextSibling;
      parent.removeChild(node);
      node = next;
    }
    while (segment.firstChild) parent.insertBefore(segment.firstChild, node);
    segment.remove();
  }
}

/** Prerenders `node`, mounts the fully revealed HTML in a new container in document.body, and returns it. */
export async function renderServer(node: ReactNode): Promise<HTMLElement> {
  const { prelude } = await prerender(node);
  const container = document.createElement("div");
  container.innerHTML = await new Response(prelude).text();
  container.querySelectorAll("script").forEach((s) => s.remove());
  reveal(container);
  document.body.appendChild(container);
  return container;
}
