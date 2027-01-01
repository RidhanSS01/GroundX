import { Pill } from "@/components/ui/pill";
import { formatReviewDate } from "@/lib/kb";

export default function ReviewBadge({ reviewed, lastReviewed }: { reviewed: boolean; lastReviewed: string | null }) {
  if (!reviewed) return <Pill tone="warn">unreviewed</Pill>;
  const date = formatReviewDate(lastReviewed);
  return <Pill tone="ok">{date ? `reviewed ${date}` : "reviewed"}</Pill>;
}
