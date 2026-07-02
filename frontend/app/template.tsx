// Route transition: template.tsx remounts on every navigation (unlike
// layout.tsx), so this wrapper gives each page a quick fade-in. It must keep
// the body's flex column chain intact — pages size themselves with flex-1 —
// hence the flex classes. Pure CSS, so prefers-reduced-motion disables it via
// the media query in globals.css.
export default function Template({ children }: { children: React.ReactNode }) {
  return <div className="fade-in flex min-h-0 flex-1 flex-col">{children}</div>;
}
