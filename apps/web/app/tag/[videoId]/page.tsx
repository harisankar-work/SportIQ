import { Suspense } from "react";
import { TagView } from "@/components/tagging/TagView";

export default function TagVideoPage({ params }: PageProps<"/tag/[videoId]">) {
  return (
    <Suspense fallback={<p className="mx-auto max-w-3xl px-4 py-10 text-muted">Loading tagger…</p>}>
      <TagView params={params} />
    </Suspense>
  );
}
