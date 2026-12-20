// "Built by" credit for the footers of the public pages: the author's name with
// GitHub and LinkedIn buttons beside it.
import { AUTHOR } from "@/lib/site";
import { IconGitHub, IconLinkedIn } from "@/components/icons";

const BUTTON =
  "inline-flex items-center gap-1.5 rounded-full border border-(--hairline) px-3 py-1 text-xs text-(--primary-2) " +
  "transition-colors hover:border-(--primary-3) hover:text-foreground focus-visible:outline-none " +
  "focus-visible:ring-2 focus-visible:ring-(--primary-3) focus-visible:ring-offset-2 focus-visible:ring-offset-background";

export function AuthorCredit({ className = "" }: { className?: string }) {
  return (
    <div className={`flex flex-wrap items-center gap-x-3 gap-y-2 text-sm ${className}`}>
      <span className="text-(--primary-3)">
        Built by <span className="font-medium text-foreground">{AUTHOR.name}</span>
      </span>
      <span className="flex items-center gap-2">
        <a href={AUTHOR.github} target="_blank" rel="noopener noreferrer" className={BUTTON}>
          <IconGitHub size={14} />GitHub
        </a>
        <a href={AUTHOR.linkedin} target="_blank" rel="noopener noreferrer" className={BUTTON}>
          <IconLinkedIn size={14} />LinkedIn
        </a>
      </span>
    </div>
  );
}
